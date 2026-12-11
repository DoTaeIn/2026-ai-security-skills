"""Inventory device windows and replay candidates in the local DataSense aggregate CSV."""

import argparse
from collections import Counter, defaultdict
import csv
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path


DEFAULT_CSV = Path("중간팀플 재사용 자료/combined_dataset.csv")
WINDOWS = set(range(1, 6))
COMPARISON_WIDTHS = range(2, 6)
COUNT_FIELDS = ("network_packets_all_count", "log_messages_count")
FIELDS = (
    "device_mac", "device_name", "label_full", "label1", "label2", "timestamp_start", "timestamp_end",
    *COUNT_FIELDS,
)
ATTACK_TYPES = {"recon", "dos", "ddos", "mitm", "malware", "web", "bruteforce"}


@dataclass(frozen=True, slots=True)
class Aggregate:
    record: int
    identity: tuple[str, str, str]
    counts: tuple[int, ...]

    @property
    def label(self):
        return self.identity[2]


def compare_counts(observations, duplicates, source_counts):
    """Compare reported counts with the sum of disjoint, exactly aligned 1 s rows."""
    by_width = {
        width: {
            label: {
                "aggregate_rows": count,
                "matched_1s_coverage": 0,
                **{f"{name}_mismatches": 0 for name in COUNT_FIELDS},
            }
            for label, count in source_counts[width].items()
        }
        for width in COMPARISON_WIDTHS
    }
    aligned_outcomes = defaultdict(Counter)
    case_rows = []
    for (mac, start), windows in observations.items():
        if windows.keys() == {1}:
            continue
        comparisons = {}
        subwindows = []
        for width in range(1, 6):
            key_1s = mac, start + timedelta(seconds=width - 1)
            one_second = observations.get(key_1s, {}).get(1)
            if (key_1s, 1) in duplicates:
                one_second = None
            subwindows.append(one_second)
            window = windows.get(width)
            if width == 1 or window is None:
                continue
            if ((mac, start), width) in duplicates or any(
                row is None or row.identity != window.identity for row in subwindows
            ):
                continue
            breakdown = by_width[width][window.label]
            breakdown["matched_1s_coverage"] += 1
            count_sums = tuple(sum(counts) for counts in zip(*(row.counts for row in subwindows)))
            for name, reported, expected in zip(COUNT_FIELDS, window.counts, count_sums):
                breakdown[f"{name}_mismatches"] += reported != expected
            comparisons[width] = window.counts[0], count_sums[0]

        if windows.keys() != WINDOWS or any(((mac, start), width) in duplicates for width in WINDOWS):
            continue
        first = windows[1]
        if any(window.identity != first.identity for window in windows.values()):
            continue
        mismatch_widths = [width for width, (reported, expected) in comparisons.items() if reported != expected]
        if mismatch_widths:
            outcome = "mismatch"
        elif len(comparisons) == len(COMPARISON_WIDTHS):
            outcome = "match"
        else:
            outcome = "unverified"
        aligned_outcomes[first.label][outcome] += 1
        case_rows.append((
            first.record, first.label, outcome, "|".join(map(str, mismatch_widths)),
            *(value for width in COMPARISON_WIDTHS for value in comparisons.get(width, (None, None))),
        ))
    return by_width, aligned_outcomes, sorted(case_rows)


def audit(source, *, counts_output=None):
    if counts_output is not None and counts_output.resolve() == source.resolve():
        raise ValueError("Count comparison output must differ from the source CSV")
    counts_by_window = defaultdict(Counter)
    observations = defaultdict(dict)
    duplicates = set()
    period_by_class = {}
    macs = set()
    csv.field_size_limit(32 * 1024 * 1024)

    with source.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream)
        header = next(reader)
        indices = tuple(header.index(field) for field in FIELDS)
        for ordinal, row in enumerate(reader, 2):
            if len(row) != len(header):
                raise ValueError(f"Invalid column count at record {ordinal}")
            mac, device, capture, binary, label, start, end, *raw_counts = (row[i] for i in indices)
            mac = mac.strip().lower()
            begin, finish = datetime.fromisoformat(start), datetime.fromisoformat(end)
            if not mac or not device or not capture or begin.utcoffset() is None or finish.utcoffset() is None:
                raise ValueError(f"Missing device, capture label, or timezone at record {ordinal}")
            begin, finish = begin.astimezone(timezone.utc), finish.astimezone(timezone.utc)
            duration = finish - begin
            width = duration.seconds
            if duration.days or duration.microseconds or not 1 <= width <= 10:
                raise ValueError(f"Invalid window duration at record {ordinal}")
            if (binary, label) != ("benign", "benign") and (
                binary != "attack" or label not in ATTACK_TYPES
            ):
                raise ValueError(f"Invalid label pair at record {ordinal}")

            macs.add(mac)
            counts_by_window[width][label] += 1
            first, last = period_by_class.get(binary, (begin, finish))
            period_by_class[binary] = min(first, begin), max(last, finish)
            if width in WINDOWS:
                values = tuple(Decimal(count) for count in raw_counts)
                if any(not value.is_finite() or value < 0 or value != int(value) for value in values):
                    raise ValueError(f"Invalid packet or log count at record {ordinal}")
                key = mac, begin
                windows = observations[key]
                if width in windows:
                    duplicates.add((key, width))
                    continue
                windows[width] = Aggregate(ordinal, (device, capture, label), tuple(map(int, values)))

    aligned = Counter()
    decreasing_count = Counter()
    complete = duplicate_lengths = inconsistent_labels = inconsistent_identity = 0
    for key, windows in observations.items():
        if windows.keys() != WINDOWS:
            continue
        complete += 1
        if any((key, width) in duplicates for width in WINDOWS):
            duplicate_lengths += 1
            continue
        if len({window.label for window in windows.values()}) != 1:
            inconsistent_labels += 1
            continue
        label = windows[1].label
        aligned[label] += 1
        if len({window.identity for window in windows.values()}) != 1:
            inconsistent_identity += 1
        packet_counts = [windows[width].counts[0] for width in sorted(WINDOWS)]
        if any(previous > current for previous, current in zip(packet_counts, packet_counts[1:])):
            decreasing_count[label] += 1

    by_width, aligned_outcomes, case_rows = compare_counts(observations, duplicates, counts_by_window)
    if counts_output is not None:
        counts_output.parent.mkdir(parents=True, exist_ok=True)
        with counts_output.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow((
                "csv_record_1s", "label2", "packet_count_comparison", "packet_count_mismatch_widths",
                *(column for width in COMPARISON_WIDTHS for column in (
                    f"packets_{width}s_csv", f"packets_{width}s_sum_of_1s",
                )),
            ))
            writer.writerows(case_rows)

    with source.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    return {
        "source": {
            "filename": source.name,
            "bytes": source.stat().st_size,
            "sha256": digest,
            "columns": len(header),
            "rows": sum(sum(counts.values()) for counts in counts_by_window.values()),
            "devices": len(macs),
        },
        "rows_by_window_seconds": {
            str(width): {"total": sum(counts.values()), "by_label2": dict(counts)}
            for width, counts in sorted(counts_by_window.items())
        },
        "time_coverage": {
            binary: {"first_start": first.isoformat(), "last_end": last.isoformat()}
            for binary, (first, last) in period_by_class.items()
        },
        "aligned_1_to_5_second_groups": {
            "key": ["device_mac", "timestamp_start"],
            "with_all_widths": complete,
            "with_duplicate_widths": duplicate_lengths,
            "without_duplicates_with_conflicting_label2": inconsistent_labels,
            "without_duplicate_widths_or_label2_conflicts_with_conflicting_capture_or_device": inconsistent_identity,
            "unique_and_label_consistent_by_label2": dict(aligned),
            "packet_count_decreases_in_at_least_one_step_by_label2": dict(decreasing_count),
        },
        "counts_compared_with_1_second_rows": {
            "matched_metadata": ["device_mac", "device_name", "label_full", "label2", "timestamp_start"],
            "rows_by_width_and_label2": {str(width): values for width, values in by_width.items()},
            "complete_series_packet_count_outcomes_by_label2": dict(aligned_outcomes),
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--counts-output", type=Path, help="CSV of packet comparisons for complete 1–5 s series")
    args = parser.parse_args()
    paths = [path.resolve() for path in (args.csv, args.output, args.counts_output) if path is not None]
    if len(set(paths)) != len(paths):
        parser.error("Source and output paths must be different")
    result = json.dumps(audit(args.csv, counts_output=args.counts_output), indent=2, sort_keys=True) + "\n"
    if args.output is None:
        print(result, end="")
    else:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(result, encoding="utf-8")


if __name__ == "__main__":
    main()
