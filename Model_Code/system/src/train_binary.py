"""binary_{k}s 학습 (label1: benign vs attack).

    python src/train_binary.py            # k = 1..10
    python src/train_binary.py --k 1 9 10
산출물: artifacts/models/{k}s/binary_{k}s.joblib, artifacts/reports/train/binary_summary.csv
Test는 평가하지 않는다 (--eval-test 는 최종 1회용).
"""
from __future__ import annotations

import argparse
import gc
import json
import sys
import time
from pathlib import Path

import joblib
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import modeling  # noqa: E402
from modeling import bin_metrics, fit_es, lgbm  # noqa: E402
from preprocess import ROOT, build_dataset, make_features  # noqa: E402

REP = ROOT / "artifacts" / "reports" / "train"


def train_k(k: int, seed: int, eval_test: bool) -> dict:
    t = time.time()
    df, feats, log = build_dataset(k, 30.0, seed)
    parts = {s: df[df["split"] == s] for s in ("train", "val", "test")}
    del df
    X = {s: make_features(p, feats) for s, p in parts.items()}
    y = {s: (p["label1"] != "benign").astype(int).values for s, p in parts.items()}
    m = fit_es(lgbm("binary", seed, **modeling.BINARY_PARAMS), X["train"], y["train"], X["val"], y["val"])
    res = {"k": k, "best_iter": int(m.best_iteration_), "n_features": X["train"].shape[1],
           "rows": {s: len(p) for s, p in parts.items()},
           "preprocess": {kk: v for kk, v in log.items() if not kk.startswith("_")}}
    for s in ["train", "val"] + (["test"] if eval_test else []):
        res[s] = bin_metrics(y[s], m.predict_proba(X[s])[:, 1])
    d = ROOT / "artifacts" / "models" / f"{k}s"
    d.mkdir(parents=True, exist_ok=True)
    joblib.dump({"model": m, "features": list(X["train"].columns), "params": modeling.BINARY_PARAMS}, d / f"binary_{k}s.joblib")
    res["elapsed_sec"] = round(time.time() - t, 1)
    (REP / f"binary_{k}s.json").write_text(json.dumps(res, indent=2, ensure_ascii=False, default=float), encoding="utf-8")
    gc.collect()
    return res


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--k", type=int, nargs="*", default=list(range(1, 11)))
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--eval-test", action="store_true")
    a = ap.parse_args()
    REP.mkdir(parents=True, exist_ok=True)
    for k in a.k:
        r = train_k(k, a.seed, a.eval_test)
        print(f"[binary_{k}s] iter={r['best_iter']} val AUC={r['val']['roc_auc']:.4f} F2={r['val']['f2']:.4f} "
              f"FPR={r['val']['fpr_benign']:.4f} ({r['elapsed_sec']}s)", flush=True)
    rows = []
    for f in sorted(REP.glob("binary_*s.json")):
        r = json.loads(f.read_text(encoding="utf-8"))
        rows.append({"k": r["k"], **{f"train_{m}": r["train"][m] for m in ("f2", "roc_auc")},
                     **{f"val_{m}": r["val"][m] for m in ("roc_auc", "f2", "recall", "fpr_benign")}})
    pd.DataFrame(rows).sort_values("k").to_csv(REP / "binary_summary.csv", index=False)


if __name__ == "__main__":
    main()
