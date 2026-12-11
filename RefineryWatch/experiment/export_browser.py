"""Export the fitted models and the exact, held-out feature rows used in the offline demo."""

import argparse
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from train import FEATURES, WIDTHS, sha256


def portable_tree(pipeline):
    imputer, classifier = (step for _, step in pipeline.steps)
    names = imputer.feature_names_in_.tolist()
    if names != list(FEATURES):
        raise ValueError("The tree and the CSV reader disagree on feature order")
    tree = classifier.tree_
    nodes = []
    for node in range(tree.node_count):
        left = int(tree.children_left[node])
        if left < 0:
            values = tree.value[node, 0].tolist()
            if not np.isclose(sum(values), 1):
                raise ValueError("Expected probability values in this version of scikit-learn")
            nodes.append([values])
        else:
            nodes.append([int(tree.feature[node]), float(tree.threshold[node]),
                          left, int(tree.children_right[node])])
    return dict(classes=classifier.classes_.tolist(), medians=imputer.statistics_.tolist(), nodes=nodes)


def export(source, results):
    audit = json.loads((results / "source_audit.json").read_text())
    if sha256(source) != audit["source_sha256"]:
        raise ValueError("The source file differs from the CSV used to train these models")
    replay = json.loads((results / "replay.json").read_text())
    panels = [*replay["traces"], *replay.get("width_comparisons", [])]
    frames = [frame for panel in panels for frame in panel["frames"]]
    widths = {int(f["csv_record"]): int(f["k"]) for f in frames}
    manifest = json.loads((results / "model_manifest.json").read_text())
    models = {}
    for k in WIDTHS:
        for family in ("B", "M"):
            key = f"{family}{k}"
            path = results / "models" / f"{key}.joblib"
            if sha256(path) != manifest[key]["sha256"]:
                raise ValueError(f"Artifact differs from training manifest: {key}")
            models[key] = portable_tree(joblib.load(path))

    # csv_record counts the header as record 1. Pandas keeps a continuous index across chunks.
    indices = {row - 2 for row in widths}
    rows = {}
    for chunk in pd.read_csv(source, usecols=list(FEATURES), dtype="float32", chunksize=32_768):
        picked = chunk.loc[chunk.index.isin(indices), list(FEATURES)]
        for index, values in zip(picked.index, picked.to_numpy()):
            rows[int(index + 2)] = [float(x) if np.isfinite(x) else None for x in values]
    if rows.keys() != widths.keys():
        raise ValueError("One or more trace records are missing from the original CSV")
    rule = json.loads((results / "locked_policy.json").read_text())["selected"]
    bundle = dict(features=list(FEATURES), models=models, rows=rows, widths=widths, policy=rule)
    output = results / "browser_bundle.json"
    output.write_text(json.dumps(bundle, separators=(",", ":"), allow_nan=False), encoding="utf-8")
    print(f"Exported {len(rows)} observations and {len(models)} models to {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True, help="Existing fitted experiment directory")
    args = parser.parse_args()
    export(args.source, args.output)
