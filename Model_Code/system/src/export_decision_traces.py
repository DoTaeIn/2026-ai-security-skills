"""Recreate the console's example traces from the approximate factory replay.

Run after run_factory_staged.py. Uses recorded probabilities, never attack labels.
"""
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from run_factory_staged import CV, KS, OUT, DEVICES, cumulative_windows, POLICY
from staged import SAFE, prepare, run


def load():
    events = pd.read_csv(OUT / "schedule.csv")
    timeline = pd.read_csv(OUT / "timeline.csv.gz")
    data = {}
    for k in KS:
        item = joblib.load(CV / f"{k}s.pkl")
        data[k], classes = item["df"], list(item["classes"])
    pc = ["p_" + c for c in classes]
    q = timeline.p_attack.values.reshape(len(DEVICES), -1)
    m = timeline[pc].values.reshape(*q.shape, -1)
    windows = cumulative_windows(data, pc, q, m, events, True)
    return prepare(windows, classes.index("benign")), json.loads(POLICY.read_text())["approx_10"]


def export(scores, policy, target):
    alarm, caution, _, stage = run(scores, **policy, detail=True)
    assert (policy["atk1"], policy["atkk"], policy["low"], SAFE, policy["strong"], policy["kmax"]) == (
        .95, .95, .15, .60, .99, 10)
    rows = []
    reproduced = np.zeros_like(alarm)
    for start in range(alarm.shape[1]):
        # Keep every ambiguous or positive path and one ordinary sample per second.
        sampled = False
        for d in np.flatnonzero(np.isfinite(scores[1][0][:, start])):
            if scores[1][0][d, start] < policy["low"]:
                if sampled:
                    continue
                sampled = True
            steps = []
            for k in range(1, policy["kmax"] + 1):
                if start + k > alarm.shape[1]:
                    break
                p, benign, top = (a[d, start] for a in scores[k])
                # Preserve missing observations as gaps. An unavailable window is never a zero.
                if not np.isfinite(p):
                    steps.append(None)
                    continue
                threshold = policy["atk1"] if k == 1 else policy["atkk"]
                if p >= threshold:
                    verdict = "hit"
                elif p < policy["low"] or benign >= SAFE:
                    verdict = "clear"
                elif top >= policy["strong"]:
                    verdict = "hit"
                else:
                    verdict = "extend"
                steps.append([round(float(v), 7) if np.isfinite(v) else None
                              for v in (p, benign, top)] + [verdict])
                if verdict == "hit":
                    reproduced[d, start + k - 1] = True
                if verdict != "extend":
                    break
            if len(steps) == policy["kmax"] and (not steps[-1] or steps[-1][-1] == "extend"):
                assert caution[d, start]
            rows.append([int(d), start, steps])
    np.testing.assert_array_equal(reproduced, alarm)
    target.write_text("const DECISIONS=" + json.dumps(rows, allow_nan=False, separators=(",", ":")) + ";\n")
    print(f"{len(rows)} traces, {alarm.sum()} positive device-seconds verified")


if __name__ == "__main__":
    export(*load(), Path(__file__).resolve().parents[1] / "dashboard" / "decision_traces.js")
