"""Replay frozen DataSense models on aggregate rows and select a validation policy."""

import argparse
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from datetime import datetime
from itertools import product
import json
from pathlib import Path
from statistics import mean, median
from tempfile import TemporaryDirectory

import joblib
import numpy as np
import pandas as pd

from scripts.audit_team_csv import ATTACK_TYPES, DEFAULT_CSV
from scripts.build_splits import DEFAULT_OUTPUT as DEFAULT_SPLITS, sha256
from scripts.replay_aggregates import (
    DEFAULT_RESULT as SCRIPTED_REPLAY, Replay, SECONDS, SourceKey, Step, TypeCandidate,
)
from scripts.train_models import DEFAULT_OUTPUT as DEFAULT_MODELS, FEATURES, MODEL_JOBS, load_data


ATTACK_RUNS = (2, 3)
TYPE_SCORES = (0.70, 0.85, 0.95)
TYPE_PRECISION_TARGET = 0.90
MIN_TYPE_ATTACK_GROUPS = 3
DEFAULT_OUTPUT = Path("results")


@dataclass(frozen=True)
class Policy:
    attack_run_threshold: int
    type_score_threshold: float | None
    require_type_repeat: bool = False


INITIAL_POLICY = Policy(2, 0.85)


@dataclass(frozen=True)
class Scenario:
    name: str
    key: SourceKey
    group_id: str
    truth: str
    records: dict[int, int]
    rows: dict[int, dict[str, float]]


@dataclass(frozen=True)
class Outcome:
    steps: list[Step]
    calls: dict[str, int]


class SavedModels:
    def __init__(self, directory: Path, lineage: dict, expected_jobs=None):
        jobs = MODEL_JOBS if expected_jobs is None else expected_jobs
        manifest_path = directory / "model_manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        for name in ("source", "split_summary_sha256", "split_manifest_sha256"):
            if manifest[name] != lineage[name]:
                raise ValueError(f"Model manifest lineage mismatch: {name}")
        if manifest["scope"] != lineage["scope"] or set(manifest["models"]) != set(jobs):
            raise ValueError("Unexpected model set for this DataSense replay")
        self.manifest_sha256 = sha256(manifest_path)
        self.specs = manifest["models"]
        self.models = {}
        for name, spec in self.specs.items():
            required_classes = ATTACK_TYPES if name.startswith("M") else {"attack", "benign"}
            filename = f"{name}.joblib"
            features = spec["features"]
            if (spec["filename"] != filename or spec["seconds"] != jobs[name]
                    or set(spec["classes"]) != required_classes or not features
                    or len(features) != len(set(features)) or not set(features).issubset(FEATURES)):
                raise ValueError(f"Invalid model input specification: {name}")
            path = directory / filename
            if sha256(path) != spec["sha256"]:
                raise ValueError(f"Model checksum mismatch: {name}")
            model = joblib.load(path)
            if list(model.feature_names_in_) != features or list(model.classes_) != spec["classes"]:
                raise ValueError(f"Model disagrees with its input specification: {name}")
            self.models[name] = model

    def inputs(self, name, rows):
        columns = self.specs[name]["features"]
        values = np.asarray([[row[column] for column in columns] for row in rows],
                            dtype=np.float32).reshape(len(rows), len(columns))
        values[np.isinf(values)] = np.nan
        return pd.DataFrame(values, columns=columns)

    def binary_predictions(self, second, rows):
        name = f"B{second}"
        return self.models[name].predict(self.inputs(name, rows))

    def type_predictions(self, second, rows):
        name = f"M{second}"
        probabilities = self.models[name].predict_proba(self.inputs(name, rows))
        classes = self.specs[name]["classes"]
        return [TypeCandidate(classes[index], float(scores[index]))
                for scores, index in zip(probabilities, np.argmax(probabilities, axis=1), strict=True)]


def make_scenario(name, frame):
    if len(frame) != 5 or set(frame["window_seconds"]) != set(SECONDS):
        raise ValueError(f"Expected one row of each window length: {name}")
    for column in ("device_mac", "timestamp_start", "group_id", "label2"):
        if frame[column].nunique() != 1:
            raise ValueError(f"Inconsistent replay source {column}: {name}")
    frame = frame.set_index("window_seconds").sort_index()
    key = SourceKey(frame["device_mac"].iloc[0], frame["timestamp_start"].iloc[0].to_pydatetime())
    return Scenario(name, key, frame["group_id"].iloc[0], frame["label2"].iloc[0],
                    frame["csv_record"].to_dict(), frame.loc[:, list(FEATURES)].to_dict("index"))


def normalize_replay_keys(frame):
    return frame.assign(
        device_mac=frame["device_mac"].str.strip().str.lower(),
        timestamp_start=pd.to_datetime(frame["timestamp_start"], format="ISO8601", utc=True),
    )


def complete_scenarios(data, partition, prefix):
    scoped = normalize_replay_keys(data.loc[data["partition"].eq(partition)])
    widths = scoped.groupby(["device_mac", "timestamp_start"])["window_seconds"]
    complete = scoped.loc[widths.transform("size").eq(5) & widths.transform("nunique").eq(5)]
    return [
        make_scenario(f"{prefix}-{index:04}", frame)
        for index, (_, frame) in enumerate(complete.groupby(["device_mac", "timestamp_start"], sort=True), 1)
    ]


def prepare_scenarios(data, scripted):
    train = normalize_replay_keys(data.loc[data["partition"].eq("train")])
    by_record = train.set_index("csv_record", drop=False)
    demo = []
    for name, device in scripted["devices"].items():
        records = [row["row_number"] for row in device["source"]["windows"].values()]
        frame = by_record.loc[records]
        if set(frame["partition"]) != {"train"}:
            raise ValueError("The demo must use the original training examples")
        case = make_scenario(name, frame)
        if (case.truth != device["evaluation_labels"]["label2"]
                or case.key.start != datetime.fromisoformat(device["source"]["timestamp_start_utc"])):
            raise ValueError("Demo records do not match the scripted replay source")
        demo.append(case)
    if len(demo) != 2 or demo[0].key.mac == demo[1].key.mac:
        raise ValueError("Expected two distinct demo devices")

    cohort = complete_scenarios(data, "validation", "val")
    if {case.truth for case in cohort} != {"benign", *ATTACK_TYPES}:
        raise ValueError("Validation replay requires normal and all seven attack types")
    if {case.group_id for case in demo} & {case.group_id for case in cohort}:
        raise ValueError("Training demo and validation replay overlap")
    return demo, cohort


def run_replay(scenarios, policy, binary_predict, type_predict, *, horizon=5, before_tick=None):
    if horizon not in SECONDS:
        raise ValueError("Replay horizon must be between 1 and 5")
    calls = {case.key: Counter({"binary": 0, "type": 0}) for case in scenarios}
    if len(calls) != len(scenarios) or len({case.name for case in scenarios}) != len(scenarios):
        raise ValueError("Replay scenarios require unique observation keys and names")

    def binary(key, second, row):
        calls[key]["binary"] += 1
        return binary_predict(key, second, row)

    def attack_type(key, second, row):
        calls[key]["type"] += 1
        return type_predict(key, second, row)

    engine = Replay(binary, attack_type, **asdict(policy))
    for second in range(1, horizon + 1):
        for case in scenarios:
            row = case.rows.get(second)
            if before_tick is not None and row is not None:
                before_tick(case.key, second, row)
            engine.on_tick(case.key, second, row, observation_ended=(second == horizon))
    return {case.name: Outcome(list(engine.states[case.key].steps.values()), dict(calls[case.key]))
            for case in scenarios}


def demo_run(models, scenarios, policy):
    def binary(_key, second, row):
        return str(models.binary_predictions(second, [row])[0])

    def attack_type(_key, second, row):
        return models.type_predictions(second, [row])[0]

    together = run_replay(scenarios, policy, binary, attack_type)
    separately = {case.name: run_replay([case], policy, binary, attack_type)[case.name] for case in scenarios}
    if together != separately:
        raise RuntimeError("Actual model histories differ in shared and standalone replay")
    return {
        "policy": asdict(policy),
        "standalone_matches_shared": True,
        "devices": {
            case.name: {
                "evaluation_label": case.truth,
                "timestamp_start_utc": case.key.start.isoformat(),
                "source_records": case.records,
                "packet_counts": {second: int(row["network_packets_all_count"]) for second, row in case.rows.items()},
                **asdict(together[case.name]),
            }
            for case in scenarios
        },
    }


def cached_predictions(models, scenarios):
    binaries, types = {}, {}
    for second in SECONDS:
        keys = [(case.key, second) for case in scenarios]
        rows = [case.rows[second] for case in scenarios]
        binaries.update(zip(keys, map(str, models.binary_predictions(second, rows)), strict=True))
        if second >= 2:
            types.update(zip(keys, models.type_predictions(second, rows), strict=True))
    return binaries, types


def ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def metrics(scenarios, outcomes):
    attacks = [case for case in scenarios if case.truth != "benign"]
    normal = [case for case in scenarios if case.truth == "benign"]
    final = {name: playback.steps[-1] for name, playback in outcomes.items()}
    suspected = sum(final[case.name].first_suspect_second is not None for case in attacks)
    normal_suspected = sum(final[case.name].first_suspect_second is not None for case in normal)
    confirm_times = [final[case.name].first_confirm_second for case in attacks
                     if final[case.name].first_confirm_second is not None]
    normal_confirmed = sum(final[case.name].first_confirm_second is not None for case in normal)
    typed = [(case, final[case.name].confirmed_type) for case in scenarios
             if final[case.name].confirmed_type is not None]
    group_correctness = defaultdict(list)
    by_prediction = defaultdict(list)
    for case, label in typed:
        group_correctness[case.group_id].append(label == case.truth)
        by_prediction[label].append(case)
    correctly_typed = sum(label == case.truth for case, label in typed)
    typed_attack = sum(case.truth != "benign" for case, _ in typed)
    by_truth = defaultdict(list)
    for case in attacks:
        by_truth[case.truth].append(final[case.name])
    return {
        "attack_windows": len(attacks),
        "normal_windows": len(normal),
        "attack_suspected": suspected,
        "attack_confirmed": len(confirm_times),
        "attack_confirmation_recall": ratio(len(confirm_times), len(attacks)),
        "attack_confirmation_median_relative_second": median(confirm_times) if confirm_times else None,
        "normal_suspected": normal_suspected,
        "normal_attack_confirmed": normal_confirmed,
        "normal_attack_confirmation_fpr": ratio(normal_confirmed, len(normal)),
        "normal_early_closed": sum(final[case.name].status == "BENIGN" for case in normal),
        "attack_early_closed_as_normal": sum(final[case.name].status == "BENIGN" for case in attacks),
        "type_predictions": len(typed),
        "type_correct": correctly_typed,
        "type_precision": ratio(correctly_typed, len(typed)),
        "type_group_balanced_precision": mean(map(mean, group_correctness.values())) if typed else None,
        "type_coverage_on_attacks": ratio(typed_attack, len(attacks)),
        "correct_type_coverage_on_attacks": ratio(correctly_typed, len(attacks)),
        "confirmed_attack_without_type": len(confirm_times) - typed_attack,
        "type_metrics_by_predicted_label": {
            label: {
                "predictions": len(cases),
                "correct": sum(case.truth == label for case in cases),
                "precision": mean(case.truth == label for case in cases),
                "attack_groups": len({case.group_id for case in cases if case.truth != "benign"}),
            } for label, cases in sorted(by_prediction.items())
        },
        "coverage_by_true_attack_type": {
            label: {
                "windows": len(steps),
                "attack_confirmed": sum(step.first_confirm_second is not None for step in steps),
                "type_confirmed": sum(step.confirmed_type is not None for step in steps),
                "correct_type": sum(step.confirmed_type == label for step in steps),
            } for label, steps in sorted(by_truth.items())
        },
        "logical_calls": {
            kind: sum(playback.calls[kind] for playback in outcomes.values()) for kind in ("binary", "type")
        },
    }


def type_gate(result):
    reports = result["type_metrics_by_predicted_label"]
    return (
        bool(reports) and result["type_precision"] >= TYPE_PRECISION_TARGET
        and result["type_group_balanced_precision"] >= TYPE_PRECISION_TARGET
        and all(values["precision"] >= TYPE_PRECISION_TARGET and values["attack_groups"] >= MIN_TYPE_ATTACK_GROUPS
                for values in reports.values())
    )


def validate_policies(models, scenarios):
    binaries, types = cached_predictions(models, scenarios)

    def evaluate(policy):
        outcomes = run_replay(scenarios, policy, lambda key, second, _: binaries[key, second],
                              lambda key, second, _: types[key, second])
        return {"policy": asdict(policy), **metrics(scenarios, outcomes)}

    confirmation = [evaluate(Policy(run, None)) for run in ATTACK_RUNS]
    for candidate in confirmation:
        candidate["balanced_accuracy"] = (
            candidate["attack_confirmation_recall"] + 1 - candidate["normal_attack_confirmation_fpr"]
        ) / 2
    base = max(confirmation, key=lambda row: (row["balanced_accuracy"], -row["policy"]["attack_run_threshold"]))
    run = base["policy"]["attack_run_threshold"]
    candidates = [evaluate(Policy(*parameters)) for parameters in product(ATTACK_RUNS, TYPE_SCORES, (False, True))]
    for result in candidates:
        result["passes_type_gate"] = type_gate(result)
    eligible = [result for result in candidates
                if result["policy"]["attack_run_threshold"] == run and result["passes_type_gate"]]
    chosen = max(eligible, key=lambda row: (row["type_correct"], row["type_group_balanced_precision"],
                                           row["type_precision"], -int(row["policy"]["require_type_repeat"]),
                                           row["policy"]["type_score_threshold"])) if eligible else base
    return {
        "confirmation_candidates": confirmation,
        "type_candidates": candidates,
        "type_gate": {"precision_floor": TYPE_PRECISION_TARGET, "minimum_attack_groups_per_predicted_type": MIN_TYPE_ATTACK_GROUPS},
        "selected": chosen,
        "selection_reason": "passed_type_gate" if eligible else "no_candidate_passed_type_gate",
    }


def write_report(path, report):
    with TemporaryDirectory(dir=path.parent) as directory:
        temporary = Path(directory) / path.name
        temporary.write_text(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
                             encoding="utf-8")
        temporary.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV)
    parser.add_argument("--split-dir", type=Path, default=DEFAULT_SPLITS)
    parser.add_argument("--models", type=Path, default=DEFAULT_MODELS)
    parser.add_argument("--scripted-demo", type=Path, default=SCRIPTED_REPLAY)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()

    print("Checking frozen data and models...", flush=True)
    data, lineage = load_data(args.csv, args.split_dir, include_replay_keys=True)
    models = SavedModels(args.models, lineage)
    demo, validation = prepare_scenarios(data, json.loads(args.scripted_demo.read_text(encoding="utf-8")))
    initial = demo_run(models, demo, INITIAL_POLICY)
    print(f"Two-device replay verified. Comparing policies on {len(validation)} validation windows...", flush=True)
    report = validate_policies(models, validation)
    selected = Policy(**report["selected"]["policy"])
    meta = {"model_manifest_sha256": models.manifest_sha256, **lineage}
    args.output_dir.mkdir(parents=True, exist_ok=True)
    write_report(args.output_dir / "model_replay.json", {
        **meta, "mode": "preaggregated_trained_models_shared_relative_clock", "partition": "train",
        "initial_policy_run": initial, "selected_policy_run": demo_run(models, demo, selected),
    })
    write_report(args.output_dir / "replay_policy_validation.json", {
        **meta, "mode": "internal_preaggregated_validation_replay", "partition": "validation",
        "attack_capture_groups": len({case.group_id for case in validation if case.truth != "benign"}),
        "normal_time_blocks": len({case.group_id for case in validation if case.truth == "benign"}),
        "scenario_counts_by_truth": dict(sorted(Counter(case.truth for case in validation).items())),
        **report,
    })
    print(f"Selected policy: {asdict(selected)}; {report['selection_reason']}")


if __name__ == "__main__":
    main()
