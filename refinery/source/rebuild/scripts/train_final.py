"""Fit only the 1-second binary tree and normal-inclusive 2-second tree per fold."""
from pathlib import Path
from tempfile import TemporaryDirectory
import shutil

import numpy as np
import pandas as pd

from scripts import continuous_cv as cv, continuous_inputs as inputs, continuous_models as models

RESULTS = Path("results")


def fit_window(width, data, output):
    frame = inputs.load_width(width, data)
    features = list(inputs.FEATURES)
    models._check_windows(frame, width, features)
    frame[features] = frame[features].astype(np.float32).replace([np.inf, -np.inf], np.nan)
    partitions = {key: group for key, group in frame.groupby("partition")}
    held = frame.loc[frame.partition.ne("train")]
    name = "B1" if width == 1 else "M2"
    pipeline, spec, evaluation = models._fit_model(
        name, width, features, partitions, held, output, include_benign_type=width == 2
    )
    distribution = pipeline.predict_proba(held[features])
    labels = pipeline.classes_
    np.testing.assert_allclose(distribution.sum(axis=1), 1)
    predicted = labels[distribution.argmax(axis=1)]
    np.testing.assert_array_equal(predicted, pipeline.predict(held[features]))
    out = held[["stream_id", "tick", "label2", "partition"]].set_index(["stream_id", "tick"])
    if width == 1:
        out["b"] = distribution[:, list(labels).index("attack")]
        out["b_hit"] = predicted == "attack"
    else:
        out = out.iloc[:, :0].copy()
        for i, label in enumerate(labels):
            out[f"p_{label}"] = distribution[:, i]
        attack = labels != "benign"
        ranked = np.sort(distribution[:, attack], axis=1)
        out["m_label"] = predicted
        out["candidate"] = labels[attack][distribution[:, attack].argmax(axis=1)]
        out["best"] = ranked[:, -1]
        out["gap"] = ranked[:, -1] - ranked[:, -2]
    cv.write_json(output/f"{name}_설정.json", spec)
    cv.write_json(output/f"{name}_성능.json", evaluation)
    return out


def main():
    source = RESULTS/"input"
    lineage = models.checked_input_lineage(source)
    rows, roster = cv.base_folds(source)
    raw = inputs.load_bins(source)
    example = raw.loc[raw.stream_id.eq(raw.stream_id.iat[0])].iloc[:2]
    online = inputs.latest_features(example)
    for width in (1, 2):
        table = inputs.load_width(width,source)
        row = table[(table.stream_id == example.stream_id.iat[0]) & table.tick.eq(2)]
        np.testing.assert_array_equal(online.loc[width], row[list(inputs.FEATURES)].iloc[0])
    online.to_csv(RESULTS/"동일_종료시각_입력특징.csv", index_label="width")
    tests = []
    for fold in range(cv.N_FOLDS):
        with TemporaryDirectory(dir=RESULTS) as work:
            work = Path(work)
            inp, out = work/"input", work/"output"
            out.mkdir()
            cv.make_input(inp, rows, roster, fold, lineage)
            shutil.copyfile(inp/"audit.json", out/"audit.json")
            shutil.copyfile(inp/"stream_roster.csv", out/"stream_roster.csv")
            table = pd.read_csv(inp/"stream_roster.csv")
            assert table.groupby("group_id").partition.nunique().eq(1).all()
            tests.append(set(table.loc[table.partition.eq("test"),"group_id"]))
            binary, multi = [fit_window(width, inp, out) for width in (1, 2)]
            score = binary.join(multi, validate="one_to_one").reset_index()
            assert score.m_label.notna().eq(score.tick.gt(1)).all()
            score.to_csv(out/"scores.csv.gz",index=False)
            dest = RESULTS/f"fold-{fold+1:02}"
            if dest.exists():
                # Replace this experiment's prior outputs only after an entire fold is ready.
                dest.rename(work/"previous")
            out.rename(dest)
        print(f"Fold {fold+1}: newly fitted and verified B1 and M2", flush=True)
    assert all(not a & b for i,a in enumerate(tests) for b in tests[i+1:])


if __name__ == "__main__":
    main()
