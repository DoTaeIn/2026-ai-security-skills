"""multi 일반화 튜닝 — 시나리오 홀드아웃 CV(Test 격리)를 목표 지표로 정규화 강도 × 지문 피처 비교.

선정 기준: 시나리오 CV Macro-F1 평균 최대, 단 블록 CV Macro-F1이 베이스라인 대비 1%p 이상 떨어지지 않을 것.
    python src/tune_multi.py --k 1
산출물: artifacts/reports/tune_multi/{k}s/{scenario.csv, block.csv, per_class.csv, summary.json}
"""
from __future__ import annotations

import argparse
import gc
import json
import sys
import time
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cv_all_windows import cv_folds, eval_multi_fold, make_pool  # noqa: E402
from modeling import BASE_PARAMS  # noqa: E402
from preprocess import ROOT  # noqa: E402

REG_MID = dict(BASE_PARAMS, num_leaves=15, min_child_samples=200, reg_lambda=5.0, colsample_bytree=0.6)
REG_STRONG = dict(BASE_PARAMS, num_leaves=7, min_child_samples=500, reg_lambda=10.0, reg_alpha=1.0,
                  colsample_bytree=0.5)
VARIANTS = {
    "base": (BASE_PARAMS, False),
    "base-fp": (BASE_PARAMS, True),
    "reg_mid": (REG_MID, False),
    "reg_mid-fp": (REG_MID, True),
    "reg_strong": (REG_STRONG, False),
    "reg_strong-fp": (REG_STRONG, True),
    "reg_mid+xt": (dict(REG_MID, extra_trees=True), False),
}
MINOR = ["bruteforce", "web", "malware", "mitm"]


def run_cv(k: int, mode: str, names: list[str], seed: int):
    pool, feats, purge_ns, _, _ = make_pool(k, mode, seed)
    folds = list(cv_folds(pool, purge_ns, 5, seed))
    rows, pers = [], []
    for name in names:
        params, drop_fp = VARIANTS[name]
        t = time.time()
        for f, (tr, va, _) in enumerate(folds):
            r, per = eval_multi_fold(pool, feats, tr, va, params, drop_fp, seed)
            rows.append({"variant": name, "fold": f, **r})
            pers.append(per.assign(variant=name, fold=f).rename_axis("label2").reset_index())
        m = pd.DataFrame([x for x in rows if x["variant"] == name])
        print(f"  [{mode}] {name:14s} macroF1={m.multi_macro_f1.mean():.4f}±{m.multi_macro_f1.std():.4f} "
              f"gap={m.multi_gap.mean():.4f} ({time.time() - t:.0f}s)", flush=True)
        gc.collect()
    del pool
    gc.collect()
    return pd.DataFrame(rows), pd.concat(pers)


def summarize(df: pd.DataFrame) -> pd.DataFrame:
    g = df.groupby("variant")
    s = pd.DataFrame({
        "macro_f1": g.multi_macro_f1.mean(), "macro_f1_std": g.multi_macro_f1.std(),
        "attack_f1": g.multi_attack_f1.mean(), "gap": g.multi_gap.mean(), "best_iter": g.multi_best_iter.mean(),
    })
    return s


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--k", type=int, default=1)
    ap.add_argument("--seed", type=int, default=42)
    a = ap.parse_args()
    out = ROOT / "artifacts" / "reports" / "tune_multi" / f"{a.k}s"
    out.mkdir(parents=True, exist_ok=True)

    sc, sc_per = run_cv(a.k, "scenario", list(VARIANTS), a.seed)
    sc.to_csv(out / "scenario.csv", index=False)
    ss = summarize(sc)
    rec = sc_per.groupby(["variant", "label2"])["recall"].mean().unstack()[MINOR]
    prec = sc_per.groupby(["variant", "label2"])["precision"].mean().unstack()[MINOR]
    per = pd.concat({"recall": rec, "precision": prec}, axis=1)
    per.to_csv(out / "per_class.csv")

    top = ss.sort_values("macro_f1", ascending=False).index[:2].tolist()
    cands = list(dict.fromkeys(["base"] + top))
    bl, _ = run_cv(a.k, "block", cands, a.seed)
    bl.to_csv(out / "block.csv", index=False)
    bs = summarize(bl)

    ss["block_macro_f1"] = bs["macro_f1"]
    ss["block_gap"] = bs["gap"]
    base_block = bs.loc["base", "macro_f1"]
    ok = ss[ss["block_macro_f1"].notna() & (ss["block_macro_f1"] >= base_block - 0.01)]
    best = ok["macro_f1"].idxmax()
    summary = {"k": a.k, "selected": best, "params": VARIANTS[best][0], "drop_fingerprint": VARIANTS[best][1],
               "rule": "max scenario-CV macro-F1 s.t. block-CV macro-F1 >= base - 0.01"}
    (out / "summary.json").write_text(json.dumps(summary, indent=2, default=float), encoding="utf-8")
    ss.to_csv(out / "variants.csv")

    pd.set_option("display.width", 220)
    print("\n[variants] (scenario CV unless noted)")
    print(ss.sort_values("macro_f1", ascending=False).round(4).to_string())
    print("\n[minor classes, scenario CV mean]")
    print(per.round(3).to_string())
    print("\nselected:", best)


if __name__ == "__main__":
    main()
