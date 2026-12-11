"""Train DataSense aggregate classifiers on disjoint temporal capture partitions."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import file_digest
from importlib.metadata import version
from itertools import product
import json
from pathlib import Path
import platform
import time

import joblib
import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.metrics import f1_score
from sklearn.pipeline import make_pipeline
from sklearn.tree import DecisionTreeClassifier
from threadpoolctl import threadpool_limits

WIDTHS = tuple(range(1, 11))
LABELS = ("benign", "bruteforce", "ddos", "dos", "malware", "mitm", "recon", "web")
PARTITIONS = ("train", "validation", "test")
SEED = 42
BLOCK_SECONDS = 720
GUARD_SECONDS = 10
SOURCE_SHA256 = "4db33c7b73a6e715d1b4484f4d4c77747a5e9355abf70c394c043cd27579a9f9"
SOURCE_URL = "https://www.unb.ca/cic/datasets/iiot-dataset-2025.html"
STATS = ("avg", "min", "max", "std_deviation")
DIRECTIONS = ("all", "dst", "src")
FEATURES = (
    *(f"network_packets_{d}_count" for d in DIRECTIONS),
    *(f"network_packet-size_{s}" for s in STATS),
    *(f"network_tcp-flags-{f}_count" for f in ("ack", "fin", "psh", "rst", "syn", "urg")),
    *(f"network_time-delta_{s}" for s in STATS),
    *(f"network_{f}-length_{s}" for f in ("ip", "payload") for s in STATS),
    *(f"network_{f}_{d}_count" for f in ("ports", "protocols") for d in DIRECTIONS),
)
TAGS = ("device_name", "device_mac", "label_full", "label1", "label2", "timestamp_start", "timestamp_end")
PACKAGE_NAMES = ("numpy", "pandas", "scipy", "scikit-learn", "joblib", "threadpoolctl")


def save_json(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")


def sha256(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def split_points(n):
    if n < 3:
        raise ValueError("Need at least three groups per class")
    train_end = min((n * 3 + 2) // 5, n - 2)
    validation_end = min(max((n * 4 + 2) // 5, train_end + 1), n - 1)
    return train_end, validation_end


def group_data(data):
    attack = data.label2.ne("benign")
    positive = data.loc[attack]
    envelopes = (positive.groupby("label_full")
                 .agg(truth=("label2", "first"), types=("label2", "nunique"),
                      start=("start", "min"), end=("end", "max"))
                 .reset_index().sort_values(["start", "end", "label_full"]))
    if not envelopes.types.eq(1).all():
        raise ValueError("An attack capture label spans multiple categories")
    groups, membership = [], {}
    guard = pd.Timedelta(seconds=GUARD_SECONDS)
    for row in envelopes.itertuples(index=False):
        if not groups or row.start > groups[-1]["end"] + guard:
            groups.append(dict(group=f"attack-{len(groups) + 1:04d}", truth=row.truth,
                               start=row.start, end=row.end, source_labels=0))
        current = groups[-1]
        if current["truth"] != row.truth:
            raise ValueError("Nearby attack labels have contradictory categories")
        current["end"] = max(current["end"], row.end)
        current["source_labels"] += 1
        membership[row.label_full] = current["group"]
    attack_groups = pd.DataFrame(groups)
    for _, subset in attack_groups.groupby("truth"):
        first, second = split_points(len(subset))
        for label, batch in zip(PARTITIONS, (subset.iloc[:first], subset.iloc[first:second], subset.iloc[second:])):
            attack_groups.loc[batch.index, "partition"] = label

    benign = data.loc[~attack]
    start, end = benign.start.min(), benign.end.max()
    if (attack_groups.start.lt(end) & attack_groups.end.gt(start)).any():
        raise ValueError("Normal recording overlaps an attack envelope")
    edges = list(pd.date_range(start, end, freq=f"{BLOCK_SECONDS}s"))
    if edges[-1] != end:
        edges.append(end)
    clean_groups = pd.DataFrame(dict(
        group=[f"normal-{i + 1:02d}" for i in range(len(edges) - 1)],
        start=edges[:-1], end=edges[1:], truth="benign", source_labels=0,
    ))
    first, second = split_points(len(clean_groups))
    clean_groups["partition"] = np.repeat(PARTITIONS, (first, second - first, len(clean_groups) - second))
    across_devices = pd.cut(benign.start, bins=edges, labels=clean_groups.group, right=False)
    data.loc[~attack, "group"] = across_devices.astype("str")
    data.loc[attack, "group"] = positive.label_full.map(membership)
    groups = pd.concat([attack_groups, clean_groups], ignore_index=True).set_index("group")
    data["partition"] = data.group.map(groups.partition)
    if not data.group.map(groups.truth).eq(data.label2).all():
        raise ValueError("Capture split did not map all rows to their source truth")
    left, right = data.group.map(groups.start), data.group.map(groups.end)
    crossed = data.start.lt(left) | data.end.gt(right)
    if crossed[attack].any():
        raise ValueError("An attack window crosses its inferred capture boundary")
    around_partitions = pd.Series(False, index=data.index)
    for boundary in (edges[first], edges[second]):
        around_partitions |= ~attack & data.start.lt(boundary + guard) & data.end.gt(boundary - guard)
    excluded = data.loc[crossed | around_partitions, ["csv_record", "group", "partition", "k", "start", "end"]].copy()
    excluded["reason"] = np.where(crossed[crossed | around_partitions], "crosses_normal_block",
                                  "normal_partition_guard")
    retained = data.loc[~(crossed | around_partitions)].copy()
    if retained.duplicated(["device_mac", "start", "end"]).any():
        raise ValueError("Duplicate device/timestamp windows")
    if not retained.groupby(["device_mac", "start"]).partition.nunique().eq(1).all():
        raise ValueError("Cross-width starts span partitions")
    if not retained.groupby(["partition", "k"]).label2.nunique().eq(len(LABELS)).all():
        raise ValueError("A partition and width lacks one or more required classes")
    group_lookup = retained[["group", "partition"]].drop_duplicates()
    if not group_lookup.group.is_unique or len(group_lookup) != len(groups):
        raise ValueError("Capture partition overlap or missing capture")
    return retained, groups, excluded


def prepare(source, destination):
    digest = sha256(source)
    if digest != SOURCE_SHA256:
        raise ValueError(f"Expected the team's combined_dataset.csv SHA-256, received {digest}")
    raw = pd.read_csv(source, usecols=[*TAGS, *FEATURES], dtype=dict.fromkeys(FEATURES, "float32"))
    raw["csv_record"] = np.arange(2, len(raw) + 2)
    raw["start"] = pd.to_datetime(raw.pop("timestamp_start"), format="ISO8601", utc=True)
    raw["end"] = pd.to_datetime(raw.pop("timestamp_end"), format="ISO8601", utc=True)
    k = (raw.end - raw.start).dt.total_seconds()
    if len(raw) != 685671 or not k.isin(WIDTHS).all() or raw[list(TAGS[:5])].isna().any().any():
        raise ValueError("Invalid source shape or timestamp metadata")
    if set(raw.label2) != set(LABELS) or not raw.label1.eq(np.where(raw.label2.eq("benign"), "benign", "attack")).all():
        raise ValueError("Bad source label mapping")
    raw["k"] = k.astype("int8")
    features = raw[list(FEATURES)]
    missing = int((~np.isfinite(features)).to_numpy().sum())
    all_zero = int(features.eq(0).all(axis=1).sum())
    raw[list(FEATURES)] = features.replace([np.inf, -np.inf], np.nan)
    retained, groups, excluded = group_data(raw)
    device_ids = {name: f"Device {i:02d}" for i, name in enumerate(sorted(retained.device_mac.unique()), 1)}
    retained["device_id"] = retained.device_mac.map(device_ids)
    retained = retained.drop(columns=["device_mac", "device_name", "label_full"])
    groups.assign(rows=retained.groupby("group").size()).to_csv(destination / "captures.csv")
    excluded.to_csv(destination / "excluded_windows.csv", index=False)
    retained.groupby(["partition", "k", "label2"]).size().rename("rows").to_csv(destination / "coverage.csv")
    audit = {
        "dataset": "DataSense team combined_dataset.csv",
        "source_url": SOURCE_URL, "source_sha256": digest, "source_bytes": source.stat().st_size,
        "source_rows": len(raw), "retained_rows": len(retained), "excluded_windows": len(excluded),
        "excluded_by_reason": {str(k): int(v) for k, v in excluded.reason.value_counts().items()},
        "feature_columns": list(FEATURES), "nonfinite_feature_values": missing, "all_zero_feature_rows": all_zero,
        "normal_recordings": 1, "normal_block_seconds": BLOCK_SECONDS, "separation_seconds": GUARD_SECONDS,
        "captures_by_truth_partition": {
            label: {part: int(((groups.truth == label) & (groups.partition == part)).sum()) for part in PARTITIONS}
            for label in LABELS
        },
        "rows_by_partition": {k: int(v) for k, v in retained.partition.value_counts().items()},
        "python": platform.python_version(),
        "packages": {package: version(package) for package in PACKAGE_NAMES},
    }
    save_json(destination / "source_audit.json", audit)
    print(f"Prepared {len(retained):,} rows in {len(groups)} groups: {audit['rows_by_partition']}", flush=True)
    return retained, audit


def train_width(k, data, destination):
    train = data.loc[data.partition.eq("train")]
    valid = data.loc[data.partition.eq("validation")]
    held = data.loc[data.partition.ne("train")]
    feature_names = list(FEATURES)
    x, v, h = (rows[feature_names] for rows in (train, valid, held))
    if x.isna().all().any():
        raise ValueError("All training values missing for an input feature")
    scores = held[["csv_record", "device_id", "label2",
                   "start", "end", "group", "partition", "k"]].copy()
    model_details = {}
    for family, target in (("B", "label1"), ("M", "label2")):
        candidates = []
        best_rank = None
        for depth, weight in product((6, 10, 14), (None, "balanced")):
            model = make_pipeline(
                SimpleImputer(strategy="median"),
                DecisionTreeClassifier(max_depth=depth, min_samples_leaf=5, class_weight=weight, random_state=SEED),
            )
            model.fit(x, train[target])
            row = dict(max_depth=depth, class_weight=weight,
                       macro_f1=float(f1_score(valid[target], model.predict(v), average="macro", zero_division=0)))
            candidates.append(row)
            rank = -row["macro_f1"], depth, weight is not None
            if best_rank is None or rank < best_rank:
                best_rank, best, selected = rank, model, row
        path = destination / f"{family}{k}.joblib"
        joblib.dump(best, path, compress=3)
        probabilities = joblib.load(path).predict_proba(h)
        if not np.array_equal(probabilities, best.predict_proba(h)):
            raise ValueError("Serialized model prediction differs from fitted model")
        names = {name: i for i, name in enumerate(best.classes_)}
        target_classes = ("benign", "attack") if family == "B" else LABELS
        if set(names) != set(target_classes) or not np.allclose(probabilities.sum(axis=1), 1):
            raise ValueError("Model classes or probabilities are invalid")
        if family == "B":
            scores["p_attack"] = probabilities[:, names["attack"]]
        else:
            for name in LABELS:
                scores[f"p_{name}"] = probabilities[:, names[name]]
        model_details[f"{family}{k}"] = dict(
            selection=selected, candidates=candidates, classes=list(best.classes_),
            train_rows=len(train), validation_rows=len(valid), test_rows=int(held.partition.eq("test").sum()),
            feature_importance={
                name: float(weight)
                for name, weight in zip(FEATURES, best.named_steps["decisiontreeclassifier"].feature_importances_)
            },
            sha256=sha256(path),
        )
    print(f"Fitted B{k}/M{k} ({len(train):,} train, {len(valid):,} validation, "
          f"{model_details[f'B{k}']['test_rows']:,} test)", flush=True)
    return scores, model_details


def run(source, destination, jobs):
    start = time.monotonic()
    destination.mkdir(parents=True, exist_ok=False)
    models = destination / "models"
    models.mkdir()
    data, audit = prepare(source, destination)
    with threadpool_limits(limits=1), ThreadPoolExecutor(max_workers=jobs) as pool:
        futures = [pool.submit(train_width, k, data.loc[data.k.eq(k)], models) for k in WIDTHS]
        results = [future.result() for future in futures]
    scores = pd.concat([table for table, _ in results]).sort_values("csv_record")
    detail = {key: entry for _, found in results for key, entry in found.items()}
    save_json(destination / "model_manifest.json", detail)
    pd.DataFrame([
        dict(model=model, k=int(model[1:]), feature=feature, mean_decrease_impurity=value)
        for model, entry in detail.items()
        for feature, value in entry["feature_importance"].items()
    ]).sort_values(["model", "mean_decrease_impurity"], ascending=[True, False]).to_csv(
        destination / "feature_importance.csv", index=False
    )
    for label in ("validation", "test"):
        sub = scores.loc[scores.partition.eq(label)].drop(columns="partition")
        sub.to_csv(destination / f"{label}_scores.csv.gz", index=False,
                   compression={"method": "gzip", "compresslevel": 4, "mtime": 0})
    audit["train_and_score_seconds"] = round(time.monotonic() - start, 3)
    save_json(destination / "source_audit.json", audit)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()
    run(args.source, args.output, args.jobs)
