"""Retrain and compare the two ten-second schedules across five grouped folds."""

import argparse
import json
from pathlib import Path
import shutil
from statistics import mean, stdev
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd
from sklearn.model_selection import StratifiedKFold

from scripts import continuous_inputs as inputs, continuous_models as models, continuous_replay as replay
from scripts.build_splits import sha256
from scripts.check_continuous_comparison import calculate as check_votes


N_FOLDS = 5
SPLIT_SEED = 20261210
METHODS = ("disjoint", "rolling")
DEFAULT_OUTPUT = Path("results/continuous_cv5")


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")


def base_folds(directory):
    """Group attack recordings by capture and align normal blocks across all devices."""
    roster = pd.read_csv(directory / "stream_roster.csv")
    ticks = pd.read_csv(directory / "source_ticks.csv.gz", parse_dates=list(inputs.TIMES))
    metadata, values = inputs._read_bins(directory)
    if not ticks[["stream_id", "tick"]].equals(metadata[["stream_id", "tick"]].astype(np.int64)):
        raise ValueError("Frozen bins and source provenance cover different device ticks")
    if not ticks["csv_record"].is_unique:
        raise ValueError("Duplicate original one-second input")
    rows = ticks.merge(roster[["stream_id", *inputs.IDENTITY_COLUMNS]],
                       on="stream_id", validate="many_to_one", sort=False)
    if not rows["csv_record"].equals(ticks["csv_record"]):
        raise ValueError("Reattaching the source roster changed the order of the bins")
    rows = pd.concat([rows, pd.DataFrame(values, columns=inputs.BIN_FEATURES)], axis=1)

    attack = roster[roster.label1.eq("attack")]
    groups = attack[["group_id", "label2"]].drop_duplicates().sort_values("group_id")
    if not groups.group_id.is_unique or groups.label2.value_counts().min() < N_FOLDS:
        raise ValueError("Five stratified folds require distinct captures with five or more per class")
    splitter = StratifiedKFold(n_splits=N_FOLDS, shuffle=True, random_state=SPLIT_SEED)
    captures = {}
    for fold, (_, held_out) in enumerate(splitter.split(groups.group_id, groups.label2)):
        captures.update(dict.fromkeys(groups.group_id.iloc[held_out], fold))

    normal = rows.label1.eq("benign")
    start = rows.loc[normal, "start_utc"].min()
    end = rows.loc[normal, "end_utc"].max()
    seconds, remainder = divmod(end - start, pd.Timedelta(seconds=N_FOLDS))
    if seconds < replay.HORIZON or remainder != pd.Timedelta(0):
        raise ValueError("Normal recording cannot be divided evenly into five time blocks")
    step = pd.Timedelta(seconds=seconds)
    normal_fold = (rows.loc[normal, "start_utc"] - start) // step
    if not rows.loc[normal, "end_utc"].le(start + (normal_fold + 1) * step).all():
        raise ValueError("A normal bin crosses a fold boundary")
    normal_lengths = rows.loc[normal].groupby([normal_fold, "device_mac"]).size()
    if len(normal_lengths) != N_FOLDS * rows.loc[normal, "device_mac"].nunique() or not normal_lengths.eq(seconds).all():
        raise ValueError("The normal blocks do not cover the same seconds on every device")

    rows.loc[normal, "group_id"] = "normal-block-" + (normal_fold + 1).astype(str)
    rows["partition"] = rows["group_id"].map(captures | {f"normal-block-{i + 1}": i for i in range(N_FOLDS)})
    if rows.partition.isna().any():
        raise ValueError("There are unassigned source bins")
    rows, roster, _ = inputs._stream_layout(rows)
    if len(rows) != len(ticks) or not rows.csv_record.is_unique:
        raise ValueError("A source bin was dropped or duplicated during folding")
    if not roster.groupby("partition").label2.nunique().eq(groups.label2.nunique() + 1).all():
        raise ValueError("A fold does not contain all binary and attack classes")
    return rows.rename(columns={"partition": "fold"}), roster.rename(columns={"partition": "fold"})


def make_input(directory, rows, roster, test_fold, lineage):
    partitions = dict.fromkeys(range(N_FOLDS), "train")
    partitions[test_fold] = "test"
    partitions[(test_fold + 1) % N_FOLDS] = "validation"
    tagged_rows = rows.assign(partition=rows.fold.map(partitions))
    tagged_roster = roster.assign(partition=roster.fold.map(partitions))
    coverage = tagged_rows.groupby(["partition", "label2"]).agg(
        one_second_bins=("tick", "size"), runs=("stream_id", "nunique"), groups=("group_id", "nunique"),
    ).reset_index()
    directory.mkdir()
    inputs._write_inputs(directory, tagged_rows, tagged_roster.drop(columns="fold"))
    write_json(directory / "audit.json", {
        "source": lineage["source"],
        "base_input_audit_sha256": lineage["input_audit_sha256"],
        "seed": SPLIT_SEED,
        "test_fold": test_fold + 1,
        "partitions": {fold + 1: part for fold, part in partitions.items()},
        "coverage": coverage.to_dict("records"),
        "artifacts_sha256": {name: sha256(directory / name) for name in inputs.INPUT_FILES},
    })


def fold_metrics(test, fold):
    results = []
    for method in METHODS:
        result = test[method]
        counts = result["stream"]
        exposure = result["exposure"]
        normal = result["lanes"]["by_truth"]["benign"]
        attack = result["lanes"]["by_truth"]["attack"]
        detected_latency = result["first_attack_decision"]["attack"]
        tp, fp = counts["attack_detected"], counts["false_alerts"]
        fn = counts["attack_missed_by_end"]
        results.append({
            "fold": fold, "method": method,
            "attack_runs": counts["attack_observations"], "detected_attack_runs": tp,
            "normal_runs": counts["benign_observations"], "alerted_normal_runs": fp,
            "attack_run_recall": counts["attack_detection_rate"],
            "attack_capture_recall": result["capture"]["attack_detection_rate"],
            "normal_run_false_alert_rate": counts["false_alert_rate"],
            "attack_run_f1": replay.ratio(2 * tp, 2 * tp + fp + fn),
            "attack_window_recall": replay.ratio(attack["attack"], attack["completed"]),
            "normal_window_false_alert_rate": replay.ratio(normal["attack"], normal["completed"]),
            "normal_false_verdicts_per_1000_device_seconds": exposure["benign_attack_verdicts_per_1000_device_seconds"],
            "first_final_median_seconds": detected_latency["event_median_seconds"],
            "first_final_p95_seconds": detected_latency["event_p95_seconds"],
            "first_suspect_median_seconds": result["first_suspect"]["attack"]["event_median_seconds"],
            "total_model_calls": exposure["total_calls"],
            "calls_per_device_second": replay.ratio(exposure["total_calls"], exposure["observed_device_seconds"]),
            "confirmed_type_count": result["confirmed_attack_types"]["count"],
            "type_candidate_precision": result["final_attack_type_candidates"]["precision_against_capture_label"],
        })
    return results


def stats(values):
    values = list(values)
    return {"mean": float(mean(values)), "sample_std": float(stdev(values)),
            "min": float(min(values)), "max": float(max(values))}


def summarize(scores, paired, model_scores, lineage):
    table = scores.pivot(index="fold", columns="method")
    metrics = {}
    for name in list(scores.columns)[2:]:
        left, right = (table[name][method] for method in METHODS)
        metrics[name] = {
            "disjoint": stats(left), "rolling": stats(right),
            "rolling_minus_disjoint": stats(right - left),
        }
    model_table = model_scores.pivot(index="fold", columns="model", values="test_macro_f1")
    call_counts = table["total_model_calls"]
    return {
        "split": {"folds": N_FOLDS, "seed": SPLIT_SEED, "train_validation_test": [3, 1, 1],
                  "normal_source_recordings": 1, "unit": "attack capture or aligned normal time block"},
        "lineage": lineage,
        "test_metrics": metrics,
        "per_fold_paired": paired,
        "pooled_paired_counts": {
            key: sum(row[key] for row in paired)
            for key in ("shared_attack_detections", "earlier_attack_detections",
                        "additional_attack_runs_detected", "additional_normal_runs_alerted")
        },
        "rolling_to_disjoint_call_ratio": stats(call_counts["rolling"] / call_counts["disjoint"]),
        "model_test_macro_f1": {model: stats(model_table[model]) for model in model_table},
    }


def verify_test_votes(fold_dir, test):
    independent, per_stream = check_votes(fold_dir)
    for method, checked in independent["methods"].items():
        main = test[method]
        expected = {
            "complete": main["lanes"]["completed"], "ties": main["lanes"]["tie"],
            "eligible_streams": main["stream"]["observations"],
            "detected_attack_streams": main["stream"]["attack_detected"],
            "false_positive_normal_streams": main["stream"]["false_alerts"],
            "binary_calls": main["exposure"]["binary_calls"],
        }
        if any(checked[key] != value for key, value in expected.items()):
            raise ValueError(f"Independent vote counts differ for {fold_dir.name} {method}")
    if per_stream.groupby("method").size().nunique() != 1:
        raise ValueError("The two methods were not evaluated on equal device-stream coverage")
    main_pair = test["paired_stream_attack_verdicts"]
    latency_pair = test["paired_stream_latency"]["first_attack_decision"]["attack"]
    expected_pair = {
        "common_detections": main_pair["attack"]["both"],
        "earlier": latency_pair["earlier_with_rolling"],
        "additional_attack_streams": main_pair["attack"]["rolling_only"],
        "additional_normal_streams_alerted": main_pair["benign"]["rolling_only"],
    }
    if any(independent["paired"][key] != value for key, value in expected_pair.items()):
        raise ValueError(f"Independent paired counts differ for {fold_dir.name}")
    write_json(fold_dir / "paired_check.json", independent)
    return {
        "fold": int(fold_dir.name.rsplit("-", 1)[1]),
        "shared_attack_detections": expected_pair["common_detections"],
        "earlier_attack_detections": expected_pair["earlier"],
        "additional_attack_runs_detected": expected_pair["additional_attack_streams"],
        "additional_normal_runs_alerted": expected_pair["additional_normal_streams_alerted"],
        "median_seconds_saved_among_earlier": latency_pair["earlier_only_median_seconds_saved"],
        "max_seconds_saved_among_earlier": latency_pair["earlier_only_max_seconds_saved"],
    }


def run(source, output, jobs):
    if output.exists():
        raise FileExistsError(f"Choose a new output directory to preserve {output}")
    lineage = models.checked_input_lineage(source)
    rows, roster = base_folds(source)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".continuous-cv-", dir=output.parent) as temporary:
        workspace = Path(temporary)
        staged = workspace / "results"
        staged.mkdir()
        groups = roster.groupby(["fold", "group_id", "label1", "label2"]).agg(
            start_utc=("start_utc", "min"), end_utc=("end_utc", "max"),
            runs=("stream_id", "size"), device_seconds=("length_seconds", "sum"),
        ).reset_index()
        groups["fold"] += 1
        groups.to_csv(staged / "capture_folds.csv", index=False)

        score_rows, pairs, model_rows = [], [], []
        for test_fold in range(N_FOLDS):
            fold = test_fold + 1
            fold_dir = staged / f"fold-{fold:02}"
            input_dir = workspace / f"input-{fold:02}"
            print(f"Fold {fold}/{N_FOLDS}: test block {fold}, validation block {fold % N_FOLDS + 1}", flush=True)
            make_input(input_dir, rows, roster, test_fold, lineage)
            models.train_all(input_dir, fold_dir, jobs)
            roster_path = input_dir / "stream_roster.csv"
            report = replay.run_experiment(fold_dir / "predictions", roster_path,
                                           fold_dir / "models/model_manifest.json", fold_dir / "replay")
            pairs.append(verify_test_votes(fold_dir, report["evaluation"]["test"]))
            score_rows.extend(fold_metrics(report["evaluation"]["test"], fold))
            evaluation = json.loads((fold_dir / "models/evaluation.json").read_text())
            model_rows.extend({"fold": fold, "model": name, "validation_macro_f1": score["validation"]["macro_f1"],
                               "test_macro_f1": score["test"]["macro_f1"]}
                              for name, score in evaluation["models"].items())
            shutil.copyfile(roster_path, fold_dir / "stream_roster.csv")
            shutil.copyfile(input_dir / "audit.json", fold_dir / "input_audit.json")
            print(f"Fold {fold}/{N_FOLDS}: replay and independent vote counts agree", flush=True)

        if models.checked_input_lineage(source) != lineage:
            raise ValueError("Frozen source changed during experiment")
        scores = pd.DataFrame(score_rows)
        model_scores = pd.DataFrame(model_rows)
        scores.to_csv(staged / "fold_metrics.csv", index=False)
        model_scores.to_csv(staged / "model_metrics.csv", index=False)
        write_json(staged / "summary.json", summarize(scores, pairs, model_scores, lineage))
        staged.rename(output)
    print(f"Saved five held-out comparisons and 100 trained models to {output}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=inputs.DEFAULT_OUTPUT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--jobs", type=int, choices=range(1, 5), default=4)
    args = parser.parse_args()
    run(args.input, args.output, args.jobs)


if __name__ == "__main__":
    main()
