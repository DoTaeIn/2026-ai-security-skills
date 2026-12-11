"""Build the DataSense internal split manifests from local CSV metadata."""

import argparse
from collections import Counter, defaultdict
import csv
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import gzip
import hashlib
import io
from itertools import zip_longest
import json
from pathlib import Path
import tempfile

from scripts.audit_team_csv import ATTACK_TYPES, DEFAULT_CSV, WINDOWS


PARTITIONS = ("train", "validation", "test")
EXCLUDED = "excluded_boundary"
LABELS = {"benign", *ATTACK_TYPES}
CAPTURE_GAP = timedelta(seconds=10)
DEFAULT_OUTPUT = Path("results/splits")
EXTENDED_OUTPUT = Path("results/voting/splits")
EXTENDED_WINDOWS = tuple(range(1, 11))
FIELDS = ("device_mac", "label_full", "label1", "label2", "timestamp_start", "timestamp_end")
ASSIGNMENT_FIELDS = ("csv_record", "window_seconds", "group_id", "partition")
GROUP_FIELDS = (
    "group_id", "label2", "partition", "start_utc", "end_utc", "capture_label_count",
    "assigned_rows", "excluded_boundary_rows",
)


@dataclass(frozen=True, slots=True)
class Window:
    csv_record: int
    mac: str
    capture_label: str
    label: str
    start: datetime
    end: datetime
    seconds: int


@dataclass(slots=True)
class Capture:
    label: str
    start: datetime
    end: datetime
    members: list[str] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class Group:
    group_id: str
    label: str
    partition: str
    start: datetime
    end: datetime
    capture_labels: tuple[str, ...] = ()


def utc(value):
    stamp = datetime.fromisoformat(value)
    if stamp.utcoffset() is None:
        raise ValueError(f"Timestamp has no UTC offset: {value}")
    return stamp.astimezone(timezone.utc)


def read_metadata(source, widths=WINDOWS):
    """Keep the requested widths and use all available widths for capture envelopes."""
    windows = []
    captures = {}
    benign_start = benign_end = None
    with source.open(encoding="utf-8-sig", newline="") as stream:
        csv.field_size_limit(32 * 1024 * 1024)
        rows = csv.reader(stream)
        header = next(rows, [])
        indices = tuple(header.index(name) for name in FIELDS)
        for record, row in enumerate(rows, 2):
            if len(row) != len(header):
                raise ValueError(f"Invalid column count at CSV record {record}")
            mac, capture_label, binary, label, start, end = (row[i] for i in indices)
            start, end = utc(start), utc(end)
            duration = end - start
            mac = mac.strip().lower()
            if not mac or not capture_label or duration.days or duration.microseconds or not 1 <= duration.seconds <= 10:
                raise ValueError(f"Invalid capture metadata at CSV record {record}")
            if (binary, label) == ("benign", "benign"):
                benign_start = start if benign_start is None else min(benign_start, start)
                benign_end = end if benign_end is None else max(benign_end, end)
            elif binary == "attack" and label in ATTACK_TYPES:
                capture = captures.get(capture_label)
                if capture is None:
                    captures[capture_label] = Capture(label, start, end, [capture_label])
                elif capture.label == label:
                    capture.start = min(capture.start, start)
                    capture.end = max(capture.end, end)
                else:
                    raise ValueError(f"Conflicting types for capture label {capture_label}")
            else:
                raise ValueError(f"Invalid label at CSV record {record}")
            if duration.seconds in widths:
                windows.append(Window(record, mac, capture_label, label, start, end, duration.seconds))
    if benign_start is None or benign_end is None:
        raise ValueError("Normal recording not found")
    return windows, captures, (benign_start, benign_end)


def combine_captures(captures):
    """Join envelopes within the guard interval, including across devices."""
    combined = []
    for capture in sorted(captures, key=lambda item: (item.start, item.end, item.members)):
        current = combined[-1] if combined else None
        if current is None or capture.start > current.end + CAPTURE_GAP:
            combined.append(Capture(capture.label, capture.start, capture.end, list(capture.members)))
        else:
            if current.label != capture.label:
                raise ValueError("A shared capture envelope spans multiple attack types")
            current.end = max(capture.end, current.end)
            current.members.extend(capture.members)
    return combined


def build_groups(captures, benign_range):
    by_label = defaultdict(list)
    attack_captures = combine_captures(captures.values())
    if any(c.start < benign_range[1] and c.end > benign_range[0] for c in attack_captures):
        raise ValueError("Attack and normal recording envelopes overlap")
    for position, capture in enumerate(attack_captures, 1):
        by_label[capture.label].append((f"attack-{position:04d}", capture))

    attack_groups = []
    for label in sorted(ATTACK_TYPES):
        sequence = by_label[label]
        size = len(sequence)
        if size < len(PARTITIONS):
            raise ValueError(f"At least three capture groups are required for {label}")
        train_end = min((size * 3 + 2) // 5, size - 2)
        validation_end = min(max((size * 4 + 2) // 5, train_end + 1), size - 1)
        parts = (sequence[:train_end], sequence[train_end:validation_end], sequence[validation_end:])
        for partition, part in zip(PARTITIONS, parts):
            attack_groups.extend(
                Group(group_id, label, partition, capture.start, capture.end, tuple(capture.members))
                for group_id, capture in part
            )

    start, end = benign_range
    duration = end - start
    edges = (start, start + duration * 3 / 5, start + duration * 4 / 5, end)
    benign_groups = [
        Group(f"benign-{index:02d}", "benign", partition, left, right)
        for index, (partition, left, right) in enumerate(zip(PARTITIONS, edges, edges[1:]), 1)
    ]
    return sorted(attack_groups, key=lambda group: group.start), benign_groups


def assign_rows(windows, attack_groups, benign_groups, writer, widths=WINDOWS):
    capture_map = {name: group for group in attack_groups for name in group.capture_labels}
    seen_windows = set()
    start_partitions = {}
    group_counts = Counter()
    totals = defaultdict(Counter)
    writer.writerow(ASSIGNMENT_FIELDS)
    for row in windows:
        row_key = row.mac, row.start, row.end
        if row_key in seen_windows:
            raise ValueError(f"Repeated device/time window at CSV record {row.csv_record}")
        seen_windows.add(row_key)
        if row.label == "benign":
            group = next(group for group in benign_groups if group.start <= row.start < group.end)
            partition = group.partition if row.end <= group.end else EXCLUDED
        else:
            group = capture_map[row.capture_label]
            if group.label != row.label or not group.start <= row.start < row.end <= group.end:
                raise ValueError(f"Attack capture mismatch at CSV record {row.csv_record}")
            partition = group.partition
        if partition != EXCLUDED:
            previous = start_partitions.setdefault((row.mac, row.start), partition)
            if partition != previous:
                raise ValueError(f"Aligned windows span partitions at CSV record {row.csv_record}")
        group_counts[group.group_id, partition] += 1
        totals[partition, row.seconds][row.label] += 1
        writer.writerow((row.csv_record, row.seconds, group.group_id, partition))

    for partition in PARTITIONS:
        for second in sorted(widths):
            if totals[partition, second].keys() != LABELS:
                raise ValueError(f"Missing classes in {partition}, {second}s")
    return totals, group_counts


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read_split_summary(split_dir):
    summary_path = split_dir / "summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    if summary["scope"] != "internal_datasense":
        raise ValueError("Expected the DataSense internal split")
    for filename in ("assignments.csv.gz", "groups.csv"):
        if sha256(split_dir / filename) != summary["manifest_sha256"][filename]:
            raise ValueError(f"Split artifact checksum does not match: {filename}")
    return summary


def verify_frozen_groups(frozen_dir, groups):
    with (frozen_dir / "groups.csv").open(encoding="utf-8", newline="") as stream:
        rows = csv.DictReader(stream)
        for row, group in zip_longest(rows, groups):
            if row is None or group is None or tuple(row[name] for name in GROUP_FIELDS[:6]) != (
                group.group_id, group.label, group.partition, group.start.isoformat(),
                group.end.isoformat(), str(len(group.capture_labels)),
            ):
                raise ValueError("Extended capture groups or benign boundaries differ from the frozen split")


def verify_frozen_assignments(assignments, frozen_dir, frozen_summary):
    count = 0
    with (
        gzip.open(assignments, "rt", encoding="utf-8", newline="") as stream,
        gzip.open(frozen_dir / "assignments.csv.gz", "rt", encoding="utf-8", newline="") as frozen_stream,
    ):
        rows = csv.DictReader(stream)
        frozen_rows = csv.DictReader(frozen_stream)
        legacy_rows = (row for row in rows if int(row["window_seconds"]) in WINDOWS)
        for count, (row, old_row) in enumerate(zip_longest(legacy_rows, frozen_rows), 1):
            if row is None or old_row is None or row != old_row:
                raise ValueError(f"Extended assignment differs from the frozen split at row {count}")
    if count != frozen_summary["source_rows_1_to_5_seconds"]:
        raise ValueError("Extended split has an invalid number of frozen assignments")
    return count


def read_width_overlap_stats(windows, assignments):
    # A component joins same-device, same-width rows that overlap directly or through a chain.
    # Every retained row in a component must stay within one capture/block and partition.
    by_device_width = defaultdict(list)
    with gzip.open(assignments, "rt", encoding="utf-8", newline="") as stream:
        for window, row in zip(windows, csv.DictReader(stream), strict=True):
            if window.seconds >= 8:
                by_device_width[window.mac, window.seconds].append(
                    (window.start, window.end, row["group_id"], row["partition"]),
                )
    stats = {str(width): Counter(overlapping_components=0, rows_in_overlapping_components=0)
             for width in EXTENDED_WINDOWS if width >= 8}
    for (_, width), rows in by_device_width.items():
        component_end = None
        count = 0
        retained = set()
        for start, end, group_id, partition in sorted(rows):
            if component_end is None or start >= component_end:
                if count > 1:
                    stats[str(width)]["overlapping_components"] += 1
                    stats[str(width)]["rows_in_overlapping_components"] += count
                component_end, count = end, 0
                retained.clear()
            component_end = max(end, component_end)
            count += 1
            if partition != EXCLUDED:
                retained.add((group_id, partition))
            if len(retained) > 1:
                raise ValueError(f"Overlapping {width}s rows span frozen groups or partitions")
        if count > 1:
            stats[str(width)]["overlapping_components"] += 1
            stats[str(width)]["rows_in_overlapping_components"] += count
    return stats


def build_manifest(source, output, *, frozen_dir=None):
    widths = EXTENDED_WINDOWS if frozen_dir is not None else WINDOWS
    row_count_field = f"source_rows_1_to_{max(widths)}_seconds"
    frozen_summary = None
    source_identity = {"filename": source.name, "bytes": source.stat().st_size, "sha256": sha256(source)}
    if frozen_dir is not None:
        if output.resolve() == frozen_dir.resolve():
            raise ValueError("The extended split output must differ from the frozen split directory")
        frozen_summary = read_split_summary(frozen_dir)
        if any(source_identity[key] != frozen_summary["source"][key] for key in ("bytes", "sha256")):
            raise ValueError("Source CSV does not match the frozen split")
        source_identity = frozen_summary["source"]

    windows, captures, benign_range = read_metadata(source, widths)
    attack_groups, benign_groups = build_groups(captures, benign_range)
    groups = attack_groups + benign_groups
    if frozen_summary is not None:
        verify_frozen_groups(frozen_dir, groups)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as directory:
        staging = Path(directory)
        assignments = staging / "assignments.csv.gz"
        group_file = staging / "groups.csv"
        with (
            assignments.open("wb") as raw,
            gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as compressed,
            io.TextIOWrapper(compressed, encoding="utf-8", newline="") as stream,
        ):
            totals, group_counts = assign_rows(windows, attack_groups, benign_groups, csv.writer(stream), widths)
        with group_file.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(GROUP_FIELDS)
            for group in groups:
                writer.writerow((
                    group.group_id, group.label, group.partition, group.start.isoformat(), group.end.isoformat(),
                    len(group.capture_labels), group_counts[group.group_id, group.partition],
                    group_counts[group.group_id, EXCLUDED],
                ))
        summary = {
            "source": source_identity,
            "scope": "internal_datasense",
            "capture_grouping": {
                "capture_id_source": "inferred_from_label_full_and_time_envelopes",
                "envelope_window_seconds": list(range(1, 11)),
                "merge_max_gap_seconds": int(CAPTURE_GAP.total_seconds()),
                "unique_attack_capture_labels": len(captures),
                "attack_groups": len(attack_groups),
                "benign_blocks": len(benign_groups),
            },
            "target_partition_shares": dict(zip(PARTITIONS, (0.6, 0.2, 0.2))),
            row_count_field: len(windows),
            "partitions": {
                partition: {
                    "total_rows": sum(totals[partition, second].total() for second in widths),
                    "attack_groups_by_label2": dict(Counter(
                        group.label for group in attack_groups if group.partition == partition
                    )),
                    "rows_by_window_seconds": {
                        str(second): {label: totals[partition, second][label] for label in sorted(LABELS)}
                        for second in sorted(widths)
                    },
                }
                for partition in (*PARTITIONS, EXCLUDED)
            },
            "manifest_sha256": {path.name: sha256(path) for path in (assignments, group_file)},
        }
        if frozen_summary is not None:
            summary.update({
                "window_seconds": list(widths),
                "frozen_split": {
                    "summary_sha256": sha256(frozen_dir / "summary.json"),
                    "manifest_sha256": frozen_summary["manifest_sha256"],
                    "unchanged_assignments": verify_frozen_assignments(assignments, frozen_dir, frozen_summary),
                },
                "same_width_overlap": read_width_overlap_stats(windows, assignments),
            })
        summary_path = staging / "summary.json"
        summary_path.write_text(json.dumps(summary, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        output.mkdir(exist_ok=True)
        for path in (assignments, group_file, summary_path):
            path.replace(output / path.name)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--extended", action="store_true", help="extend the verified frozen split to 1–10s")
    parser.add_argument("--frozen-split-dir", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    output = args.output_dir or (EXTENDED_OUTPUT if args.extended else DEFAULT_OUTPUT)
    summary = build_manifest(args.csv, output, frozen_dir=args.frozen_split_dir if args.extended else None)
    width = 10 if args.extended else 5
    print(f"Wrote {summary[f'source_rows_1_to_{width}_seconds']:,} window assignments to {output}")
    for partition, values in summary["partitions"].items():
        print(f"{partition}: {values['total_rows']:,}")


if __name__ == "__main__":
    main()
