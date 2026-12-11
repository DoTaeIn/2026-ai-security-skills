"""Cross-check saved aggregate results and replay against held-out score rows."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from evaluate import Rule, read_scores
from train import LABELS, WIDTHS, sha256


def gate_one(row, rule):
    """Independent scalar check of decisions in the vectorized evaluator."""
    b, benign, peak = row.p_attack, row.p_benign, row.best
    if b < rule.low:
        return "NORMAL", False
    if b >= rule.atk:
        return "ATTACK", True
    if benign >= rule.benign_safe and peak < rule.strong_attack:
        return "NORMAL", True
    if peak >= rule.strong_attack and benign < rule.benign_cap:
        return "ATTACK", True
    return "CAUTION", True


def verify(directory):
    load = lambda name: json.loads((directory / name).read_text())
    audit, summary = load("source_audit.json"), load("summary.json")
    grid = pd.read_csv(directory / "validation_grid.csv")
    kept = grid.loc[grid.feasible]
    selected = grid.loc[grid.selected]
    assert len(kept) == summary["policies"]["selection"]["feasible"]
    assert len(selected) == 1 and selected.iloc[0].loss == kept.loss.min()
    manifest = load("model_manifest.json")
    assert set(manifest) == {f"{family}{k}" for k in WIDTHS for family in ("B", "M")}
    for name, item in manifest.items():
        assert sha256(directory / "models" / f"{name}.joblib") == item["sha256"]
    captures = pd.read_csv(directory / "captures.csv").set_index("group")
    assert captures.index.is_unique and captures.rows.sum() == audit["retained_rows"]
    assert audit["retained_rows"] + audit["excluded_windows"] == audit["source_rows"]
    scores = {}
    for part in ("validation", "test"):
        data = read_scores(directory / f"{part}_scores.csv.gz")
        assert len(data) == audit["rows_by_partition"][part]
        assert data.csv_record.is_unique and data.group.map(captures.partition).eq(part).all()
        assert np.allclose(data[[f"p_{label}" for label in LABELS]].sum(axis=1), 1)
        assert set(data.k) == set(WIDTHS) and set(data.label2) == set(LABELS)
        for policy in ("example", "selected"):
            rule = Rule(**summary["policies"][policy])
            result = pd.DataFrame([gate_one(row, rule) for row in data.itertuples(index=False)],
                                  columns=["verdict", "m_called"])
            counts = pd.crosstab(data.label2.ne("benign"), result.verdict)
            totals = summary[part][policy]["windows"]
            assert totals["missed"] == counts.loc[True, "NORMAL"]
            assert totals["attack_urgent"] == counts.loc[True, "ATTACK"]
            assert totals["attack_caution"] == counts.loc[True, "CAUTION"]
            assert totals["benign_urgent"] == counts.loc[False, "ATTACK"]
            assert totals["benign_caution"] == counts.loc[False, "CAUTION"]
            assert totals["multi_calls"] == result.m_called.sum()
        scores[part] = data.set_index("csv_record", drop=False)
    assert not (set(scores["validation"].group) & set(scores["test"].group))
    replay = load("replay.json")
    rule = Rule(**summary["policies"]["selected"])
    test = scores["test"]
    assert replay["policies"]["selected"] == summary["policies"]["selected"]
    for item in [*replay["traces"], *replay["width_comparisons"]]:
        values = item["frames"]
        records = test.loc[[frame["csv_record"] for frame in values]]
        assert records.group.eq(item["capture_id"]).all()
        assert records.device_id.eq(item["device"]).all()
        assert records.label2.eq(item["true_label"]).all()
        if "focus_index" in item:
            assert len(values) == replay["trace_windows"] == 50 and records.index.is_unique
            assert 0 <= item["focus_index"] < len(values)
            assert records.end.is_monotonic_increasing and records.k.eq(item["k"]).all()
            assert (records.start.iloc[1:].array == records.end.iloc[:-1].array).all()
        else:
            assert records.start.nunique() == 1 and tuple(records.k) == WIDTHS
        for row in values:
            sample = test.loc[row["csv_record"]]
            assert row["timestamp_start"] == sample.start.isoformat()
            assert row["timestamp_end"] == sample.end.isoformat()
            assert row["binary_prob"] == sample.p_attack
            verdict, called = gate_one(sample, rule)
            assert row["verdict"] == verdict
            assert (row["multi_probs"] is not None) == called
            if called:
                assert row["multi_probs"] == {label: float(sample[f"p_{label}"]) for label in LABELS}
    print("Verified split membership, 20 model hashes, scalar-policy totals and replay provenance.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    verify(parser.parse_args().output)
