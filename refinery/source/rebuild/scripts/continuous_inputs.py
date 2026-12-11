"""Prepare contiguous DataSense inputs from frozen 1-second CSV records."""

from __future__ import annotations

import argparse
from collections import Counter
import csv
from datetime import timedelta
import gzip
import io
import json
from operator import index
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd

from scripts.audit_team_csv import ATTACK_TYPES, DEFAULT_CSV
from scripts.build_splits import (
    DEFAULT_OUTPUT as FROZEN_SPLITS,
    EXTENDED_OUTPUT as VOTING_SPLITS,
    EXTENDED_WINDOWS as WIDTHS,
    EXCLUDED,
    PARTITIONS,
    read_split_summary,
    sha256,
    utc,
    verify_frozen_assignments,
)
from scripts.train_models import PACKET_COUNTS, TCP_FLAGS


DEFAULT_OUTPUT = Path("results/continuous/input")
BIN_COUNTS = PACKET_COUNTS + TCP_FLAGS
BIN_STATISTICS = (
    "network_packet-size_min",
    "network_packet-size_max",
    "network_packet-size_avg",
    "network_payload-length_avg",
    "network_time-delta_avg",
)
BIN_FEATURES = BIN_COUNTS + BIN_STATISTICS
FEATURES = tuple(f"sum_{field}" for field in BIN_COUNTS) + (
    "nonempty_bin_count",
    "max_one_second_packet_count",
    "min_nonempty_bin_packet_size_min",
    "max_nonempty_bin_packet_size_max",
    "mean_nonempty_bin_packet_size_avg",
    "mean_nonempty_bin_payload_length_avg",
    "mean_nonempty_bin_time_delta_avg",
)
SOURCE_FIELDS = ("device_mac", "device_name", "label_full", "label1", "label2", "timestamp_start", "timestamp_end")
META_COLUMNS = ("stream_id", "tick", "partition", "group_id", "label1", "label2")
STREAM_TAGS = META_COLUMNS[2:]
IDENTITY_COLUMNS = ("device_mac", "device_name", "label_full", *STREAM_TAGS)
TIMES = ("start_utc", "end_utc")
ONE_SECOND = timedelta(seconds=1)
INPUT_FILES = ("bins.npz", "stream_roster.csv", "source_ticks.csv.gz")


def _feature_matrix(windows: np.ndarray) -> np.ndarray:
    """Reduce a matrix of complete windows, each shaped (width, bin_features)."""
    # Keep batch and latest-window floating-point reductions in the same order.
    windows = np.ascontiguousarray(windows)
    counts = windows[:, :, :len(BIN_COUNTS)]
    statistics = windows[:, :, len(BIN_COUNTS):]
    nonempty = counts[:, :, 0] > 0
    valid = np.isfinite(statistics) & nonempty[:, :, None]
    low = np.min(np.where(valid[:, :, 0], statistics[:, :, 0], np.inf), axis=1)
    high = np.max(np.where(valid[:, :, 1], statistics[:, :, 1], -np.inf), axis=1)
    low[~valid[:, :, 0].any(axis=1)] = np.nan
    high[~valid[:, :, 1].any(axis=1)] = np.nan

    mean_valid = valid[:, :, 2:]
    observations = mean_valid.sum(axis=1)
    sums = np.where(mean_valid, statistics[:, :, 2:], 0).sum(axis=1)
    means = np.divide(sums, observations, out=np.full(sums.shape, np.nan), where=observations > 0)
    return np.column_stack((counts.sum(axis=1), nonempty.sum(axis=1), counts[:, :, 0].max(axis=1), low, high, means))


def _read_bins(directory: Path) -> tuple[pd.DataFrame, np.ndarray]:
    with np.load(Path(directory) / INPUT_FILES[0], allow_pickle=False) as storage:
        stream_lengths = storage["length_seconds"]
        values = storage["values"]
        stream_indexes = np.repeat(np.arange(len(stream_lengths), dtype=np.int32), stream_lengths)
        stream_first_positions = np.cumsum(stream_lengths) - stream_lengths
        ticks = np.arange(len(values), dtype=np.int32) - stream_first_positions[stream_indexes] + 1
        metadata = pd.DataFrame({
            "stream_id": stream_indexes + 1,
            "tick": ticks,
            **{column: storage[column][stream_indexes] for column in STREAM_TAGS},
        })
    return metadata, values


def load_bins(directory: Path = DEFAULT_OUTPUT) -> pd.DataFrame:
    """Read every retained raw 1-second bin, including zero-packet bins."""
    metadata, values = _read_bins(directory)
    return pd.concat([metadata, pd.DataFrame(values, columns=BIN_FEATURES)], axis=1)


def load_width(h: int, directory: Path = DEFAULT_OUTPUT) -> pd.DataFrame:
    """Return the causal width-h window ending at each eligible stream tick."""
    h = index(h)
    if h not in WIDTHS:
        raise ValueError(f"Window width must be in {WIDTHS}: {h}")
    metadata, values = _read_bins(directory)
    endpoints = np.flatnonzero(metadata["tick"].to_numpy() >= h)
    offsets = np.arange(1 - h, 1)
    features = np.empty((len(endpoints), len(FEATURES)))
    for begin in range(0, len(endpoints), 12_000):
        stop = min(begin + 12_000, len(endpoints))
        windows = values[endpoints[begin:stop, None] + offsets]
        features[begin:stop] = _feature_matrix(windows)
    return pd.concat([
        metadata.iloc[endpoints].reset_index(drop=True),
        pd.DataFrame(features, columns=FEATURES),
    ], axis=1)


def latest_features(bins: pd.DataFrame) -> pd.DataFrame:
    """Return all complete 1..N trailing widths for ordered, contiguous bins of one stream."""
    values = bins.loc[:, list(BIN_FEATURES)].to_numpy(dtype=np.float64)
    widths = pd.RangeIndex(1, len(values) + 1, name="width")
    if not 1 <= len(values) <= max(WIDTHS):
        raise ValueError("Provide between one and ten consecutive bins of one stream")
    if "stream_id" in bins and bins["stream_id"].nunique() != 1:
        raise ValueError("Bins must come from one stream")
    if "tick" in bins and not np.all(np.diff(bins["tick"].to_numpy()) == 1):
        raise ValueError("Bins must have consecutive ticks in chronological order")
    features = np.concatenate([_feature_matrix(values[None, -h:]) for h in widths])
    return pd.DataFrame(features, index=widths, columns=FEATURES)


def _split_lineage(source: Path, split_dir: Path, frozen_dir: Path) -> tuple[dict, dict]:
    extended = read_split_summary(split_dir)
    frozen = read_split_summary(frozen_dir)
    if tuple(extended["window_seconds"]) != WIDTHS or extended["source"] != frozen["source"]:
        raise ValueError("Expected the voting split with the original source identity")
    frozen_lineage = {
        "summary_sha256": sha256(frozen_dir / "summary.json"),
        "manifest_sha256": frozen["manifest_sha256"],
        "unchanged_assignments": verify_frozen_assignments(split_dir / "assignments.csv.gz", frozen_dir, frozen),
    }
    if extended["frozen_split"] != frozen_lineage:
        raise ValueError("Voting split does not match the frozen split lineage")
    if _read_groups(split_dir) != _read_groups(frozen_dir):
        raise ValueError("Voting capture/block labels, partitions or UTC bounds differ from the frozen split")
    if source.stat().st_size != extended["source"]["bytes"] or sha256(source) != extended["source"]["sha256"]:
        raise ValueError("Source CSV does not match the frozen source")
    return extended, frozen_lineage


def _read_groups(directory: Path) -> dict:
    with (directory / "groups.csv").open(encoding="utf-8", newline="") as stream:
        groups = {}
        for row in csv.DictReader(stream):
            if row["group_id"] in groups:
                raise ValueError(f"Duplicate group ID {row['group_id']}")
            groups[row["group_id"]] = (row["partition"], row["label2"], utc(row["start_utc"]), utc(row["end_utc"]))
    return groups


def _read_source(source: Path, split_dir: Path, summary: dict) -> tuple[pd.DataFrame, dict]:
    groups = _read_groups(split_dir)
    rows, wide = [], {}
    counts = Counter()
    original_stat = source.stat()
    csv.field_size_limit(32 * 1024 * 1024)
    with (
        source.open(encoding="utf-8-sig", newline="") as file,
        gzip.open(split_dir / "assignments.csv.gz", "rt", encoding="utf-8", newline="") as manifest,
    ):
        content = csv.reader(file)
        header = next(content)
        indexes = [header.index(column) for column in SOURCE_FIELDS]
        feature_indexes = [header.index(column) for column in BIN_FEATURES]
        record = 1
        for record, (row, assignment) in enumerate(zip(content, csv.DictReader(manifest), strict=True), 2):
            if len(row) != len(header) or int(assignment["csv_record"]) != record:
                raise ValueError(f"Source and manifest are misaligned at CSV record {record}")
            mac, name, capture, label1, label2, start, end = (row[i] for i in indexes)
            mac = mac.strip().lower()
            begin, finish = utc(start), utc(end)
            width = int(assignment["window_seconds"])
            group_id, partition = assignment["group_id"], assignment["partition"]
            group_part, group_label, left, right = groups[group_id]
            retained = partition != EXCLUDED
            valid_label = (label1, label2) == ("benign", "benign") or (label1 == "attack" and label2 in ATTACK_TYPES)
            valid_assignment = partition == group_part and finish <= right if retained else finish > right
            if (
                not mac or not name or not capture or width not in WIDTHS or finish - begin != width * ONE_SECOND
                or not valid_label or label2 != group_label or not left <= begin < right or not valid_assignment
            ):
                raise ValueError(f"Invalid labels, width or group boundary at CSV record {record}")
            counts[partition, width, label2] += 1
            if not retained:
                continue
            if width == 1:
                features = tuple(float(row[i]) if row[i] else np.nan for i in feature_indexes)
                count_values = features[:len(BIN_COUNTS)]
                if any(not np.isfinite(value) or value < 0 or not value.is_integer() for value in count_values):
                    raise ValueError(f"Invalid nonnegative packet/flag count at CSV record {record}")
                rows.append((mac, name, capture, partition, group_id, label1, label2, begin, finish, record, *features))
            elif width == 10:
                key = mac, name, capture, partition, group_id, label1, label2, begin, finish
                if key in wide:
                    raise ValueError(f"Duplicate preaggregated 10-second input at CSV record {record}")
                wide[key] = float(row[feature_indexes[0]])
    expected = {
        (partition, int(width), label): count
        for partition, values in summary["partitions"].items()
        for width, labels in values["rows_by_window_seconds"].items()
        for label, count in labels.items() if count
    }
    if counts != expected or record - 1 != summary["source_rows_1_to_10_seconds"]:
        raise ValueError("Joined CSV record counts do not match the split summary")
    final_stat = source.stat()
    if (original_stat.st_size, original_stat.st_mtime_ns) != (final_stat.st_size, final_stat.st_mtime_ns):
        raise ValueError("The source CSV changed while being read")
    return pd.DataFrame(rows, columns=(*IDENTITY_COLUMNS, *TIMES, "csv_record", *BIN_FEATURES)), wide


def _stream_layout(rows: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Break on capture, identity and partition changes or any discontinuity."""
    rows = rows.sort_values(["device_mac", *TIMES, "csv_record"], ignore_index=True)
    same_device = rows["device_mac"].eq(rows["device_mac"].shift())
    same_identity = rows.loc[:, list(IDENTITY_COLUMNS)].eq(rows.loc[:, list(IDENTITY_COLUMNS)].shift()).all(axis=1)
    previous_end = rows["end_utc"].shift()
    if (same_device & rows["start_utc"].lt(previous_end)).any():
        raise ValueError("More than one 1-second row covers the same device time")
    consecutive = rows["start_utc"].eq(previous_end)
    begins = ~(same_identity & consecutive)
    rows["stream_id"] = begins.cumsum().astype(np.int32)
    positions = np.arange(len(rows), dtype=np.int32)
    rows["tick"] = positions - np.maximum.accumulate(np.where(begins, positions, 0)) + 1

    roster = rows.loc[begins, ["stream_id", *IDENTITY_COLUMNS, "start_utc"]].set_index("stream_id")
    endpoints = rows.loc[begins.shift(-1, fill_value=True), ["stream_id", "end_utc", "tick"]].set_index("stream_id")
    roster = roster.join(endpoints.rename(columns={"tick": "length_seconds"})).reset_index()
    if not (roster["end_utc"] - roster["start_utc"] == pd.to_timedelta(roster["length_seconds"], unit="s")).all():
        raise ValueError("Stream length and UTC coverage disagree")
    if rows.groupby("group_id")["partition"].nunique().gt(1).any():
        raise ValueError("A capture or benign block crosses evaluation partitions")
    attack_partitions = rows.loc[rows["label1"].eq("attack")].groupby("label_full")["partition"].nunique()
    if attack_partitions.gt(1).any():
        raise ValueError("An attack capture label crosses evaluation partitions")
    breaks = {
        "first_stream_for_device": int((~same_device).sum()),
        "capture_identity_group_partition_change": int((same_device & ~same_identity).sum()),
        "gap_within_same_identity_group_partition": int((same_identity & ~consecutive).sum()),
    }
    return rows, roster, breaks


def _coverage(roster: pd.DataFrame) -> dict:
    coverage = {}
    for width in WIDTHS:
        eligible = roster.loc[roster["length_seconds"].ge(width)].copy()
        eligible["rows"] = eligible["length_seconds"] - width + 1
        coverage[str(width)] = {
            "total_rows": int(eligible["rows"].sum()),
            "partitions": {
                partition: {
                    "rows": int(part["rows"].sum()),
                    "streams": len(part),
                    "groups": int(part["group_id"].nunique()),
                    "rows_by_label2": part.groupby("label2")["rows"].sum().astype(int).to_dict(),
                    "groups_by_label2": part.groupby("label2")["group_id"].nunique().astype(int).to_dict(),
                }
                for partition in PARTITIONS for part in [eligible.loc[eligible["partition"].eq(partition)]]
            },
        }
    return coverage


def _compare_preaggregated(rows: pd.DataFrame, wide: dict, coverage: dict) -> dict:
    width = max(WIDTHS)
    eligible = np.flatnonzero(rows["tick"].to_numpy() >= width)
    counts = rows[BIN_COUNTS[0]].to_numpy()
    totals = counts[eligible[:, None] + np.arange(1 - width, 1)].sum(axis=1)
    matches = Counter()
    left = rows["start_utc"].iloc[eligible - width + 1]
    identity = rows.iloc[eligible].loc[:, list(IDENTITY_COLUMNS)].itertuples(index=False, name=None)
    for details, start, end, total in zip(identity, left, rows["end_utc"].iloc[eligible], totals, strict=True):
        source_count = wide.get((*details, start, end))
        if source_count is not None:
            matches["matching_identity_and_interval"] += 1
            matches["matching_interval_packet_count_disagreements"] += source_count != total
    sliding_count = coverage[str(width)]["total_rows"]
    matched = matches["matching_identity_and_interval"]
    return {
        "source_10s_rows": len(wide),
        "causal_10s_rows": sliding_count,
        "matching_identity_and_interval": matched,
        "causal_10s_rows_without_exact_original_10s_row": sliding_count - matched,
        "original_10s_rows_without_complete_one_second_chain": len(wide) - matched,
        "matching_interval_packet_count_disagreements": int(matches["matching_interval_packet_count_disagreements"]),
    }


def _write_inputs(directory: Path, rows: pd.DataFrame, roster: pd.DataFrame) -> None:
    np.savez_compressed(
        directory / INPUT_FILES[0],
        values=rows.loc[:, list(BIN_FEATURES)].to_numpy(),
        length_seconds=roster["length_seconds"].to_numpy(dtype=np.int32),
        **{column: roster[column].to_numpy(dtype=str) for column in STREAM_TAGS},
    )
    roster.to_csv(directory / INPUT_FILES[1], index=False, date_format="%Y-%m-%dT%H:%M:%S.%fZ")
    with (
        (directory / INPUT_FILES[2]).open("wb") as raw,
        gzip.GzipFile(fileobj=raw, filename="", mode="wb", mtime=0, compresslevel=6) as compressed,
        io.TextIOWrapper(compressed, encoding="utf-8", newline="") as stream,
    ):
        rows.loc[:, ["stream_id", "tick", "csv_record", *TIMES]].to_csv(
            stream, index=False, date_format="%Y-%m-%dT%H:%M:%S.%fZ",
        )


def prepare(source: Path, split_dir: Path, frozen_dir: Path, output: Path) -> dict:
    if output.resolve() in {split_dir.resolve(), frozen_dir.resolve()}:
        raise ValueError("Use a dedicated output directory for continuous input artifacts")
    print("Verifying source SHA-256, voting split and original split assignments", flush=True)
    summary, frozen_lineage = _split_lineage(source, split_dir, frozen_dir)
    print("Joining original CSV record numbers and retaining one-second bins", flush=True)
    bins, wide = _read_source(source, split_dir, summary)
    rows, roster, breaks = _stream_layout(bins)
    coverage = _coverage(roster)
    all_labels = {"benign", *ATTACK_TYPES}
    if any(set(part["rows_by_label2"]) != all_labels for width in coverage.values() for part in width["partitions"].values()):
        raise ValueError("A causal width and partition lacks class coverage")
    source_counts = rows[BIN_COUNTS[0]]
    zero_by_label = rows.loc[source_counts.eq(0)].groupby(["partition", "label2"]).size()
    audit = {
        "scope": summary["scope"],
        "source": summary["source"],
        "split_summary_sha256": sha256(split_dir / "summary.json"),
        "split_manifest_sha256": summary["manifest_sha256"],
        "frozen_split": frozen_lineage,
        "one_second_bins": len(rows),
        "one_second_rows_excluded_at_split_boundaries": sum(
            summary["partitions"][EXCLUDED]["rows_by_window_seconds"]["1"].values(),
        ),
        "devices": int(roster["device_mac"].nunique()),
        "streams": len(roster),
        "groups": int(roster["group_id"].nunique()),
        "utc_start": roster["start_utc"].min().isoformat(),
        "utc_end": roster["end_utc"].max().isoformat(),
        "stream_start_reasons": breaks,
        "zero_packet_bins_by_partition_and_label2": {
            partition: {label: int(zero_by_label.get((partition, label), 0)) for label in sorted(all_labels)}
            for partition in PARTITIONS
        },
        "nonfinite_values_in_nonempty_bins_by_source_summary_field": {
            column: int((~np.isfinite(rows.loc[source_counts.gt(0), column])).sum()) for column in BIN_STATISTICS
        },
        "coverage_by_width": coverage,
        "preaggregated_10s_audit": _compare_preaggregated(rows, wide, coverage),
        "one_second_feature_columns": BIN_FEATURES,
        "window_feature_columns": FEATURES,
        "feature_semantics": {
            "counts": "Sums of the recorded per-second packet and TCP flag counts over the trailing bins.",
            "nonempty_bin_count": "Number of included bins with a positive all-packet count.",
            "max_one_second_packet_count": "Maximum recorded all-packet count in one included bin.",
            "summaries": "Min/max or unweighted mean of finite bin-level summaries over positive-packet bins, NaN when none qualify. The time-delta summary keeps the source unit and numeric sign.",
            "scope": "Causal summaries of recorded CSV bins. Packet-level recomputation and agreement with independent wider aggregates are unverified.",
        },
        "provenance": {
            "source_csv_record_number": "Logical CSV record, with the header numbered 1.",
            "interval": "Half-open UTC [start,end) with exact 1s adjacency; tick is the 1-based endpoint offset in seconds.",
            "window_record_key": "For stream_id and endpoint tick t, join source_ticks.csv.gz at ticks t-width+1 through t inclusive.",
            "boundary": "Start a new stream on any gap or change to device, capture label, group, partition or labels. Freeze all assignments before building windows.",
            "identity": "Device MAC and source label_full with frozen inferred capture group or benign block. Official capture IDs, raw packet timestamps, and device-level attack onset are unavailable in the CSV.",
            "data_use": "Only the listed numeric features enter models. Stream provenance and labels are retained for audit and evaluation.",
        },
        "reproduce": "'../중간팀플/테스트 환경/.venv/bin/python' -m scripts.continuous_inputs",
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".input-", dir=output.parent) as temporary:
        staging = Path(temporary)
        _write_inputs(staging, rows, roster)
        audit["artifacts_sha256"] = {name: sha256(staging / name) for name in INPUT_FILES}
        manifest = staging / "audit.json"
        manifest.write_text(json.dumps(audit, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        output.mkdir(exist_ok=True)
        for name in (*INPUT_FILES, manifest.name):
            (staging / name).replace(output / name)
    return audit


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV)
    parser.add_argument("--split-dir", type=Path, default=VOTING_SPLITS)
    parser.add_argument("--frozen-split-dir", type=Path, default=FROZEN_SPLITS)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    audit = prepare(args.csv, args.split_dir, args.frozen_split_dir, args.output_dir)
    print(f"Wrote {audit['one_second_bins']:,} original bins across {audit['streams']:,} continuous streams to {args.output_dir}")
    print(f"Available causal windows: {audit['coverage_by_width']['10']['total_rows']:,} at 10s", flush=True)


if __name__ == "__main__":
    main()
