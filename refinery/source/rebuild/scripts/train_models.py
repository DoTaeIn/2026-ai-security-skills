"""Train time-indexed DataSense models against the frozen internal split."""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from importlib.metadata import version
import json
import os
from pathlib import Path
import platform
import shutil
import tempfile

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from scripts.audit_team_csv import ATTACK_TYPES, DEFAULT_CSV
from scripts.build_splits import (
    DEFAULT_OUTPUT as DEFAULT_SPLITS,
    EXTENDED_OUTPUT as EXTENDED_SPLITS,
    EXTENDED_WINDOWS,
    EXCLUDED,
    PARTITIONS,
    read_split_summary,
    sha256,
    verify_frozen_assignments,
)


DEFAULT_OUTPUT = Path("results/models")
EXTENDED_OUTPUT = Path("results/voting/models")
STATISTICS = ("avg", "min", "max", "std_deviation")
DIRECTIONS = ("all", "dst", "src")
LABEL_COLUMNS = ("label1", "label2")
DEPENDENCIES = ("numpy", "pandas", "scipy", "scikit-learn", "joblib", "threadpoolctl")

PACKET_COUNTS = tuple(f"network_packets_{direction}_count" for direction in DIRECTIONS)
PACKET_SIZE = tuple(f"network_packet-size_{stat}" for stat in STATISTICS)
TCP_FLAGS = tuple(f"network_tcp-flags-{flag}_count" for flag in ("ack", "fin", "psh", "rst", "syn", "urg"))
TIME_DELTAS = tuple(f"network_time-delta_{stat}" for stat in STATISTICS)
IP_LENGTHS = tuple(f"network_ip-length_{stat}" for stat in STATISTICS)
PAYLOAD_LENGTHS = tuple(f"network_payload-length_{stat}" for stat in STATISTICS)
PORT_COUNTS = tuple(f"network_ports_{direction}_count" for direction in DIRECTIONS)
PROTOCOL_COUNTS = tuple(f"network_protocols_{direction}_count" for direction in DIRECTIONS)
LENGTHS = IP_LENGTHS + PAYLOAD_LENGTHS
DISTINCT_COUNTS = PORT_COUNTS + PROTOCOL_COUNTS

CORE_FEATURES = PACKET_COUNTS + PACKET_SIZE + TCP_FLAGS + TIME_DELTAS
FEATURES = CORE_FEATURES + LENGTHS + DISTINCT_COUNTS
FEATURE_PROFILES = {"packet_core": CORE_FEATURES, "packet_plus": FEATURES}
FEATURE_FAMILIES = {
    "packet_count": PACKET_COUNTS,
    "packet_size": PACKET_SIZE,
    "tcp_flags": TCP_FLAGS,
    "time_delta": TIME_DELTAS,
    "ip_length": IP_LENGTHS,
    "payload_length": PAYLOAD_LENGTHS,
    "distinct_ports": PORT_COUNTS,
    "distinct_protocols": PROTOCOL_COUNTS,
}
FEATURE_UNITS = {
    **dict.fromkeys(PACKET_COUNTS + TCP_FLAGS + DISTINCT_COUNTS, "count"),
    **dict.fromkeys(PACKET_SIZE + LENGTHS, "bytes"),
    **dict.fromkeys(TIME_DELTAS, "source_time_unit"),
}
MODEL_JOBS = {**{f"B{second}": second for second in range(1, 6)},
              **{f"M{second}": second for second in range(2, 6)}}
EXTENDED_MODEL_JOBS = {f"{prefix}{second}": second for prefix in ("B", "M") for second in EXTENDED_WINDOWS}


def load_data(source: Path, split_dir: Path, *, include_replay_keys: bool = False):
    summary_path = split_dir / "summary.json"
    summary = read_split_summary(split_dir)
    source_identity = summary["source"]
    if source.stat().st_size != source_identity["bytes"] or sha256(source) != source_identity["sha256"]:
        raise ValueError("Source CSV does not match the frozen split")
    widths = tuple(summary.get("window_seconds", range(1, 6)))
    if widths not in (tuple(range(1, 6)), EXTENDED_WINDOWS):
        raise ValueError("Invalid set of window lengths in the split")

    assignments = pd.read_csv(
        split_dir / "assignments.csv.gz",
        dtype={"csv_record": "int32", "window_seconds": "int8", "group_id": "str", "partition": "str"},
    )
    records = assignments["csv_record"]
    if (len(assignments) != summary[f"source_rows_1_to_{max(widths)}_seconds"]
            or not records.is_monotonic_increasing or not records.is_unique or records.min() < 2):
        raise ValueError("Split record references must be ordered, unique and complete")
    if (set(assignments["window_seconds"]) != set(widths)
            or not assignments["partition"].isin((*PARTITIONS, EXCLUDED)).all()
            or assignments["group_id"].isna().any()):
        raise ValueError("Invalid window length, group ID or partition in the split")

    feature_types = dict.fromkeys(FEATURES, np.float32)
    replay_columns = ("device_mac", "timestamp_start") if include_replay_keys else ()
    raw = pd.read_csv(
        source,
        usecols=[*FEATURES, *LABEL_COLUMNS, *replay_columns],
        dtype={**feature_types, **dict.fromkeys((*LABEL_COLUMNS, *replay_columns), "str")},
    )
    if records.max() > len(raw) + 1:
        raise ValueError("Split record reference falls outside the source CSV")
    features = raw.iloc[records.to_numpy() - 2].reset_index(drop=True)
    del raw
    features.loc[:, list(FEATURES)] = features.loc[:, list(FEATURES)].replace(
        [np.inf, -np.inf], np.nan,
    )
    data = pd.concat([assignments, features], axis=1)
    verify_partition_counts(data, summary)
    return data, {
        "source": source_identity,
        "scope": summary["scope"],
        "split_summary_sha256": sha256(summary_path),
        "split_manifest_sha256": summary["manifest_sha256"],
    }


def verify_partition_counts(data: pd.DataFrame, summary: dict):
    benign = data["label1"].eq("benign") & data["label2"].eq("benign")
    attack = data["label1"].eq("attack") & data["label2"].isin(ATTACK_TYPES)
    if not (benign | attack).all():
        raise ValueError("Binary and attack-type labels do not agree")
    observed = data.groupby(["partition", "window_seconds", "label2"]).size().to_dict()
    expected = {
        (partition, int(seconds), label): count
        for partition, values in summary["partitions"].items()
        for seconds, counts in values["rows_by_window_seconds"].items()
        for label, count in counts.items() if count
    }
    if observed != expected:
        raise ValueError("Joined data counts differ from the frozen split summary")


def reuse_frozen_models(split_dir, frozen_split_dir, frozen_models, partitions_by_time, sandbox):
    import joblib

    from scripts.datasense_models import score_frozen_model

    frozen_split = read_split_summary(frozen_split_dir)
    extended_split = read_split_summary(split_dir)
    frozen_split_evidence = {
        "summary_sha256": sha256(frozen_split_dir / "summary.json"),
        "manifest_sha256": frozen_split["manifest_sha256"],
        "unchanged_assignments": verify_frozen_assignments(
            split_dir / "assignments.csv.gz", frozen_split_dir, frozen_split,
        ),
    }
    if extended_split.get("frozen_split") != frozen_split_evidence or extended_split["source"] != frozen_split["source"]:
        raise ValueError("Extended split lineage differs from the frozen split")
    manifest_path = frozen_models / "model_manifest.json"
    report_path = frozen_models / "evaluation.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    report = json.loads(report_path.read_text(encoding="utf-8"))
    expected_lineage = {
        "scope": frozen_split["scope"],
        "source": frozen_split["source"],
        "split_summary_sha256": frozen_split_evidence["summary_sha256"],
        "split_manifest_sha256": frozen_split_evidence["manifest_sha256"],
    }
    if (
        any(manifest[key] != value for key, value in expected_lineage.items())
        or report["scope"] != expected_lineage["scope"]
        or report["source_sha256"] != frozen_split["source"]["sha256"]
        or report["split_summary_sha256"] != expected_lineage["split_summary_sha256"]
        or set(manifest["models"]) != set(MODEL_JOBS)
        or set(report["models"]) != set(MODEL_JOBS)
    ):
        raise ValueError("Expected nine frozen models and their evaluation for the original split")
    for name, seconds in MODEL_JOBS.items():
        spec = manifest["models"][name]
        filename = f"{name}.joblib"
        if (
            spec["id"] != name or spec["seconds"] != seconds or spec["filename"] != filename
            or not set(spec["features"]).issubset(FEATURES) or report["models"][name]["id"] != name
        ):
            raise ValueError(f"Invalid frozen model specification: {name}")
        copy = sandbox / filename
        shutil.copyfile(frozen_models / filename, copy)
        if sha256(copy) != spec["sha256"]:
            raise ValueError(f"Frozen model checksum mismatch: {name}")
        observed = score_frozen_model(joblib.load(copy), spec, partitions_by_time[seconds])
        if any(report["models"][name][key] != value for key, value in observed.items()):
            raise ValueError(f"Frozen model scores differ on the extended split: {name}")
        print(f"{name}: reused, checksum verified and original scores reproduced", flush=True)
    return manifest["models"], report["models"], {
        "manifest_sha256": sha256(manifest_path),
        "evaluation_sha256": sha256(report_path),
        "split_summary_sha256": expected_lineage["split_summary_sha256"],
        "model_ids": list(MODEL_JOBS),
    }


def train_all(
    source: Path, split_dir: Path, output: Path, jobs: int, *, extended: bool = False,
    frozen_split_dir: Path = DEFAULT_SPLITS, frozen_models: Path = DEFAULT_OUTPUT,
):
    from scripts.datasense_models import fit_time_model

    if extended and output.resolve() in {DEFAULT_OUTPUT.resolve(), frozen_models.resolve()}:
        raise ValueError("The extended model output must differ from the frozen model directory")
    print("Checking source and split fingerprints, then loading network features...", flush=True)
    data, lineage = load_data(source, split_dir)
    all_jobs = EXTENDED_MODEL_JOBS if extended else MODEL_JOBS
    fit_jobs = {name: seconds for name, seconds in all_jobs.items() if not extended or name not in MODEL_JOBS}
    if set(data["window_seconds"]) != set(all_jobs.values()):
        raise ValueError("Split window lengths do not match the requested models")
    columns = [*FEATURES, *LABEL_COLUMNS, "group_id", "csv_record"]
    partitions_by_time = {
        int(seconds): {name: part.loc[:, columns] for name, part in group.groupby("partition")
                       if name in PARTITIONS}
        for seconds, group in data.groupby("window_seconds")
    }
    del data

    output.parent.mkdir(parents=True, exist_ok=True)
    specs, evaluations = {}, {}
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        sandbox = Path(tmp)
        reuse_evidence = None
        if extended:
            specs, evaluations, reuse_evidence = reuse_frozen_models(
                split_dir, frozen_split_dir, frozen_models, partitions_by_time, sandbox,
            )
        with threadpool_limits(limits=1), ThreadPoolExecutor(max_workers=jobs) as pool:
            print(f"Fitting {len(fit_jobs)} models with {jobs} concurrent CPU workers...", flush=True)
            futures = {
                pool.submit(
                    fit_time_model, name, seconds, partitions_by_time[seconds], FEATURE_PROFILES, sandbox,
                    extended=extended,
                ): name
                for name, seconds in fit_jobs.items()
            }
            for fit in as_completed(futures):
                name = futures[fit]
                specs[name], evaluations[name] = fit.result()
                print(f"{name}: fitted, evaluated and reloaded successfully", flush=True)

        environment = {
            "python": platform.python_version(),
            "architecture": platform.machine(),
            "processor": "CPU",
            "workers": jobs,
            "packages": {name: version(name) for name in DEPENDENCIES},
        }
        manifest = {
            **lineage,
            "environment": environment,
            "input_contract": {
                "feature_source": "team_csv_preaggregated_device_windows",
                "numeric_type": "float32",
                "nonfinite_input": "convert to missing before model inference",
                "missing_input": "replace with per-model training medians",
                "zero_input": "retain observed values",
                "raw_feature_parity": "unverified",
                "units": FEATURE_UNITS,
            },
            "feature_profiles": FEATURE_PROFILES,
            "models": {name: specs[name] for name in all_jobs},
        }
        report = {
            "scope": lineage["scope"],
            "source_sha256": lineage["source"]["sha256"],
            "split_summary_sha256": lineage["split_summary_sha256"],
            "models": {name: evaluations[name] for name in all_jobs},
        }
        if extended:
            manifest.update({
                "window_seconds": list(EXTENDED_WINDOWS),
                "reused_models": reuse_evidence,
                "newly_trained_model_ids": list(fit_jobs),
            })
            report.update({
                "evaluation_unit": "individual_device_window",
                "reused_model_ids": list(MODEL_JOBS),
                "newly_trained_model_ids": list(fit_jobs),
            })
        for filename, content in (("model_manifest.json", manifest), ("evaluation.json", report)):
            (sandbox / filename).write_text(
                json.dumps(content, indent=2, allow_nan=False) + "\n", encoding="utf-8",
            )
        output.mkdir(exist_ok=True)
        for spec in specs.values():
            filename = spec["filename"]
            (sandbox / filename).replace(output / filename)
        (sandbox / "evaluation.json").replace(output / "evaluation.json")
        (sandbox / "model_manifest.json").replace(output / "model_manifest.json")
    print(f"Saved {len(specs)} models and the internal evaluation to {output}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV)
    parser.add_argument("--split-dir", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--extended", action="store_true", help="reuse nine models and train eleven using the 1–10s split")
    parser.add_argument("--frozen-split-dir", type=Path, default=DEFAULT_SPLITS)
    parser.add_argument("--frozen-model-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--jobs", default=min(os.cpu_count() or 1, 4), type=int)
    args = parser.parse_args()
    max_jobs = len(EXTENDED_MODEL_JOBS) - len(MODEL_JOBS) if args.extended else len(MODEL_JOBS)
    if not 1 <= args.jobs <= max_jobs:
        parser.error(f"--jobs must be between 1 and {max_jobs}")
    split_dir = args.split_dir or (EXTENDED_SPLITS if args.extended else DEFAULT_SPLITS)
    output = args.output or (EXTENDED_OUTPUT if args.extended else DEFAULT_OUTPUT)
    train_all(
        args.csv, split_dir, output, args.jobs, extended=args.extended,
        frozen_split_dir=args.frozen_split_dir, frozen_models=args.frozen_model_dir,
    )


if __name__ == "__main__":
    main()
