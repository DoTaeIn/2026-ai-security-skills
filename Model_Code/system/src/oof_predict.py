"""Out-of-fold 확률 생성 (Phase 5 임계값 튜닝용, Test 격리).

CV 풀(Train+Val)에서 5-Fold 그룹 CV로 binary_k / multi_k를 fold마다 학습해 Val 확률을 모은다.
  --group block    : (label_full, 30s 블록) — 임계값 튜닝용
  --group scenario : 공격 label_full 전체 홀드아웃 — 처음 보는 시나리오에서의 임계값 안정성 점검용
산출물: artifacts/oof/{block|scenario}/{k}s.csv.gz  (label1, label2, fold, p_attack, p_<class>...)

    python src/oof_predict.py --group block
    python src/oof_predict.py --group scenario --k 1
"""
from __future__ import annotations

import argparse
import gc
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import modeling  # noqa: E402
from cv_all_windows import cv_folds, make_pool  # noqa: E402
from modeling import fit_es, lgbm  # noqa: E402
from preprocess import ROOT, make_features  # noqa: E402


def oof_k(k: int, mode: str, seed: int) -> pd.DataFrame:
    pool, feats, purge_ns, _, _ = make_pool(k, mode, seed)
    classes = sorted(pool["label2"].unique())
    cidx = {c: i for i, c in enumerate(classes)}
    yb = (pool["label1"] != "benign").astype(int).values
    ym = pool["label2"].map(cidx).values
    out = []
    for f, (tr, va, _) in enumerate(cv_folds(pool, purge_ns, 5, seed)):
        Xtr, Xva = make_features(pool.iloc[tr], feats), make_features(pool.iloc[va], feats)
        mb = fit_es(lgbm("binary", seed, **modeling.BINARY_PARAMS), Xtr, yb[tr], Xva, yb[va])
        if modeling.MULTI_DROP_FINGERPRINT:
            Xtr_m = make_features(pool.iloc[tr], feats, True)
            Xva_m = make_features(pool.iloc[va], feats, True)
        else:
            Xtr_m, Xva_m = Xtr, Xva
        mm = fit_es(lgbm("multiclass", seed, **modeling.MULTI_PARAMS), Xtr_m, ym[tr], Xva_m, ym[va])
        o = pool.iloc[va][["label1", "label2"]].copy()
        o["fold"] = f
        o["p_attack"] = mb.predict_proba(Xva)[:, 1].astype("float32")
        pm = mm.predict_proba(Xva_m).astype("float32")
        for i, c in enumerate(classes):
            o[f"p_{c}"] = pm[:, i]
        out.append(o)
        print(f"  k={k} {mode} fold={f} val={len(va)}", flush=True)
        del Xtr, Xva, Xtr_m, Xva_m, mb, mm
        gc.collect()
    return pd.concat(out)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--k", type=int, nargs="*", default=list(range(1, 11)))
    ap.add_argument("--group", choices=["block", "scenario"], default="block")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    out = ROOT / "artifacts" / "oof" / a.group
    out.mkdir(parents=True, exist_ok=True)
    for k in a.k:
        f = out / f"{k}s.csv.gz"
        if f.exists() and not a.force:
            print(f"[skip] k={k}", flush=True)
            continue
        t = time.time()
        oof_k(k, a.group, a.seed).to_csv(f, index=False)
        print(f"[done] {a.group} k={k} ({time.time() - t:.0f}s)", flush=True)


if __name__ == "__main__":
    main()
