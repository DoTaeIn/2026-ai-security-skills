"""multi_{k}s 학습 (label2: benign + 공격 7종). 파라미터는 modeling.MULTI_PARAMS (튜닝 결과).

    python src/train_multi.py            # k = 1..10
    python src/train_multi.py --k 1
산출물: artifacts/models/{k}s/multi_{k}s.joblib, artifacts/reports/train/multi_summary.csv, multi_{k}s_per_class.csv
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
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import modeling  # noqa: E402
from modeling import fit_es, lgbm, multi_metrics  # noqa: E402
from preprocess import ROOT, build_dataset, make_features  # noqa: E402

REP = ROOT / "artifacts" / "reports" / "train"


def train_k(k: int, seed: int, eval_test: bool) -> dict:
    t = time.time()
    df, feats, log = build_dataset(k, 30.0, seed)
    parts = {s: df[df["split"] == s] for s in ("train", "val", "test")}
    del df
    drop_fp = modeling.MULTI_DROP_FINGERPRINT
    X = {s: make_features(p, feats, drop_fp) for s, p in parts.items()}
    classes = sorted(parts["train"]["label2"].unique())
    cidx = {c: i for i, c in enumerate(classes)}
    y = {s: p["label2"].map(cidx).values for s, p in parts.items()}
    m = fit_es(lgbm("multiclass", seed, **modeling.MULTI_PARAMS), X["train"], y["train"], X["val"], y["val"])
    res = {"k": k, "best_iter": int(m.best_iteration_), "n_features": X["train"].shape[1],
           "drop_fingerprint": drop_fp, "params": modeling.MULTI_PARAMS,
           "rows": {s: len(p) for s, p in parts.items()}}
    per = {}
    for s in ["train", "val"] + (["test"] if eval_test else []):
        yhat = np.array(classes)[m.predict(X[s])]
        res[s], per[s] = multi_metrics(parts[s]["label2"].values, yhat, classes)
    d = ROOT / "artifacts" / "models" / f"{k}s"
    d.mkdir(parents=True, exist_ok=True)
    joblib.dump({"model": m, "features": list(X["train"].columns), "classes": classes,
                 "params": modeling.MULTI_PARAMS}, d / f"multi_{k}s.joblib")
    pd.concat(per, axis=1).to_csv(REP / f"multi_{k}s_per_class.csv")
    res["elapsed_sec"] = round(time.time() - t, 1)
    (REP / f"multi_{k}s.json").write_text(json.dumps(res, indent=2, ensure_ascii=False, default=float), encoding="utf-8")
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
        print(f"[multi_{k}s] iter={r['best_iter']} val macroF1={r['val']['macro_f1']:.4f} "
              f"attackF1={r['val']['attack_macro_f1']:.4f} gap={r['train']['macro_f1'] - r['val']['macro_f1']:.4f} "
              f"({r['elapsed_sec']}s)", flush=True)
    rows = []
    for f in sorted(REP.glob("multi_*s.json")):
        r = json.loads(f.read_text(encoding="utf-8"))
        rows.append({"k": r["k"], "train_macro_f1": r["train"]["macro_f1"], "val_macro_f1": r["val"]["macro_f1"],
                     "val_attack_f1": r["val"]["attack_macro_f1"], "val_acc": r["val"]["accuracy"],
                     "gap": r["train"]["macro_f1"] - r["val"]["macro_f1"]})
    pd.DataFrame(rows).sort_values("k").to_csv(REP / "multi_summary.csv", index=False)


if __name__ == "__main__":
    main()
