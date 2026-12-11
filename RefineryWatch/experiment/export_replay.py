"""Export consecutive 50-window examples of held-out traffic for offline replay."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from evaluate import Rule, decisions, read_scores
from train import LABELS, WIDTHS, save_json

TRACE_WINDOWS = 50


def frame(row, packet_counts):
    truth = row.label2
    annotated = row.attack_type or None
    return {
        "k": int(row.k), "csv_record": int(row.csv_record),
        "timestamp_start": row.start.isoformat(), "timestamp_end": row.end.isoformat(),
        "binary_prob": float(row.p_attack),
        "multi_probs": {f"{label}": float(getattr(row, f"p_{label}")) for label in LABELS} if row.multi_called else None,
        "verdict": row.verdict, "verification": row.verification, "route": row.route, "action": row.action,
        "attack_type": annotated,
        "candidate_attack_type": row.candidate_attack_type or None,
        "type_status": row.type_status or None,
        "model_error": ("MISSED_ATTACK" if truth != "benign" and row.verdict == "NORMAL" else
                        "FALSE_URGENT" if truth == "benign" and row.verdict == "ATTACK" else
                        "INCORRECT_TYPE" if truth != "benign" and annotated and annotated != truth else None),
        "packet_count": int(packet_counts.loc[row.csv_record]),
    }


def run(source, destination):
    policy = json.loads((destination / "locked_policy.json").read_text())
    rule = Rule(**policy["selected"])
    test = decisions(read_scores(destination / "test_scores.csv.gz"), "selected", rule)
    test = test.sort_values(["group", "device_id", "k", "end", "start", "csv_record"]).reset_index(drop=True)
    cols = ("group", "device_id", "k")
    starts = test.groupby(list(cols), sort=False).cumcount().eq(0)
    # A replay track advances through disjoint windows, with no filled gaps or overlaps.
    split_here = test.start.ne(test.end.shift()) | starts
    test["continuous"] = split_here.cumsum()
    lengths = test.continuous.value_counts()
    test["run_size"] = test.continuous.map(lengths)
    test["index_in_run"] = test.groupby("continuous", sort=False).cumcount()
    normal = test.label2.eq("benign")
    tests = (
        ("verified-normal", "Clear normal traffic", normal & test.verification.eq("VERIFIED_NORMAL"), "low", (2, 4, 5)),
        ("reverified-normal", "Normal after recheck", normal & test.verification.eq("REVERIFIED_NORMAL"), "benign", (3, 4, 7)),
        ("caution", "Uncertain traffic for review", test.caution & normal, "caution", (4, 3, 2)),
        ("primary-attack", "Primary attack alert", ~normal & test.route.eq("B_PRIMARY_ATTACK") &
         test.attack_type.eq(test.label2), "high", (5, 6, 4, 3, 2, 1)),
        ("rescued-attack", "Attack promoted by recheck", ~normal & test.verification.eq("REVERIFIED_ATTACK") &
         test.attack_type.eq(test.label2), "high", (6, 7, 8, 2, 1)),
        ("false-alarm", "Benign traffic with a false urgent alert", normal & test.urgent, "high", (7, 8, 9)),
        ("missed-attack", "An attack-labelled window passed the gate", ~normal & test.verdict.eq("NORMAL"), "low", (8, 9, 10, 6, 5, 4)),
    )
    examples = []
    used_records = set()
    for key, title, mask, priority, widths in tests:
        rows = test.loc[mask & test.run_size.ge(TRACE_WINDOWS)].copy()
        if rows.empty:
            raise ValueError(f"No uninterrupted {TRACE_WINDOWS}-window test track for {key}")
        rows["preference"] = rows.k.map({k: i for i, k in enumerate(widths)}).fillna(len(widths))
        rows["balance"] = np.minimum(rows.index_in_run, rows.run_size - 1 - rows.index_in_run)
        rows["score"] = {
            "low": -rows.p_attack, "benign": rows.p_benign,
            "caution": -abs(rows.p_benign - rows.best), "high": rows.best,
        }[priority]
        rows["reused_capture"] = rows.group.isin(used_records)
        focus = rows.sort_values(["reused_capture", "preference", "balance", "score", "csv_record"],
                                 ascending=[True, True, False, False, True]).iloc[0]
        used_records.add(focus.group)
        same_run = test.loc[test.continuous.eq(focus.continuous)]
        first = max(0, min(int(focus.index_in_run) - (TRACE_WINDOWS - 1) // 2, len(same_run) - TRACE_WINDOWS))
        sequence = same_run.iloc[first:first + TRACE_WINDOWS]
        focus_at = int(np.flatnonzero(sequence.csv_record.eq(focus.csv_record))[0])
        examples.append((key, title, focus, focus_at, sequence))
    if not examples:
        raise ValueError("No suitable test traces")

    packets = pd.read_csv(source, usecols=["network_packets_all_count"]).iloc[:, 0]
    packets.index += 2
    traces = [
        dict(id=key, kind=key, title=title, true_label=focus.label2, capture_id=focus.group,
             device=focus.device_id, k=int(focus.k), focus_index=focus_at,
             frames=[frame(row, packets) for row in sequence.itertuples(index=False)])
        for key, title, focus, focus_at, sequence in examples
    ]
    widths = test.groupby(["group", "device_id", "label2", "start"], sort=False).k.nunique()
    aligned = widths[widths.eq(len(WIDTHS))]
    comparisons = []
    for truth, subset in (
        ("benign", aligned[aligned.index.get_level_values("label2") == "benign"]),
        ("attack", aligned[aligned.index.get_level_values("label2") != "benign"]),
    ):
        if not len(subset):
            continue
        group, device, label, start = subset.index[0]
        rows = test.loc[test.group.eq(group) & test.device_id.eq(device) &
                        test.label2.eq(label) & test.start.eq(start)].sort_values("k")
        if tuple(rows.k) != WIDTHS:
            raise ValueError("Same-start width comparison must contain exactly one sample of each length")
        comparisons.append(dict(id=f"widths-{truth}", true_label=label, capture_id=group, device=device,
                                timestamp_start=start.isoformat(),
                                frames=[frame(row, packets) for row in rows.itertuples(index=False)]))

    save_json(destination / "replay.json", {
        "schema_version": 1, "data_split": "held-out test", "label_order": LABELS,
        "trace_windows": TRACE_WINDOWS,
        "time_order": "Fixed-width real aggregate rows, sorted by UTC window end on one capture and one device.",
        "width_comparisons_note": "10 verified same-start aggregate widths on a shared capture/device. "
                                  "Inspect each width independently. The windows overlap.",
        "width_comparisons_available": len(aligned),
        "policies": {k: policy[k] for k in ("example", "selected")},
        "traces": traces, "width_comparisons": comparisons,
    })
    for trace in traces:
        item = trace["frames"][trace["focus_index"]]
        print(trace["id"], trace["true_label"], trace["k"], len(trace["frames"]), item["csv_record"], item["verdict"])
    print(f"Found {len(aligned)} exactly aligned 1–10 second starts across test devices.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run(args.source, args.output)
