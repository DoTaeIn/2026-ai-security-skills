"""k = 1..10 그룹 교차검증 (Test 격리).

  --group block    : 그룹 = (label_full, 30s 블록)  → 같은 시나리오의 다른 시점
  --group scenario : 공격은 label_full 전체, 정상은 1분 블록 → 처음 보는 시나리오
  --tuned          : modeling.MULTI_PARAMS / MULTI_DROP_FINGERPRINT 사용 (기본은 기존 베이스라인)

산출물: artifacts/reports/{cv|cv_scenario}[_tuned]/
    python src/cv_all_windows.py --group scenario --tuned --k 1 5
"""
from __future__ import annotations

import argparse
import gc
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import f1_score
from sklearn.model_selection import StratifiedGroupKFold

sys.path.insert(0, str(Path(__file__).resolve().parent))
import modeling  # noqa: E402
from modeling import BASE_PARAMS, bin_metrics, fit_es, lgbm, multi_metrics  # noqa: E402
from preprocess import ROOT, build_dataset, make_features, purge_victims, scenario_groups  # noqa: E402


def make_pool(k: int, mode: str, seed: int = 42):
    """CV 풀(Test 제외)과 그룹. 반환: pool, base_feats, purge_ns, log, n_test."""
    df, feats, log = build_dataset(k, 30.0, seed)
    pool = df[df["split"] != "test"].reset_index(drop=True)
    n_test = int((df["split"] == "test").sum())
    del df
    gc.collect()
    if mode == "scenario":
        pool["group"] = scenario_groups(pool)
    return pool, feats, log["_purge_ns"], log, n_test


def cv_folds(pool: pd.DataFrame, purge_ns: int, n_folds: int = 5, seed: int = 42):
    """fold마다 (train_idx, val_idx[퍼지 후], n_purged) 생성."""
    sgk = StratifiedGroupKFold(n_folds, shuffle=True, random_state=seed)
    for tr, va in sgk.split(np.zeros(len(pool)), pool["label2"].values, pool["group"].values):
        role = np.zeros(len(pool), dtype=np.int8)
        role[va] = 1
        o = pool.assign(_r=role).sort_values(["_segkey", "timestamp_start"])
        v = purge_victims(o["_segkey"].values, o["timestamp_start"].values, o["_r"].values, purge_ns)
        drop = np.zeros(len(pool), dtype=bool)
        drop[o.index.values[v]] = True
        yield tr, va[~drop[va]], int(drop.sum())


def eval_multi_fold(pool, feats, tr, va, params: dict, drop_fp: bool, seed: int = 42):
    classes = sorted(pool["label2"].unique())
    cidx = {c: i for i, c in enumerate(classes)}
    Ptr, Pva = pool.iloc[tr], pool.iloc[va]
    Xtr, Xva = make_features(Ptr, feats, drop_fp), make_features(Pva, feats, drop_fp)
    m = fit_es(lgbm("multiclass", seed, **params), Xtr, Ptr["label2"].map(cidx).values,
               Xva, Pva["label2"].map(cidx).values)
    ptr = np.array(classes)[m.predict(Xtr)]
    pva = np.array(classes)[m.predict(Xva)]
    tr_f1 = f1_score(Ptr["label2"].values, ptr, labels=classes, average="macro", zero_division=0)
    present = sorted(Pva["label2"].unique())
    mva, _ = multi_metrics(Pva["label2"].values, pva, present)
    _, per = multi_metrics(Pva["label2"].values, pva, classes)
    return {"multi_best_iter": int(m.best_iteration_), "multi_acc": mva["accuracy"],
            "multi_macro_f1": mva["macro_f1"], "multi_attack_f1": mva["attack_macro_f1"],
            "multi_train_macro_f1": tr_f1, "multi_gap": tr_f1 - mva["macro_f1"]}, per


def eval_binary_fold(pool, feats, tr, va, seed: int = 42):
    Ptr, Pva = pool.iloc[tr], pool.iloc[va]
    Xtr, Xva = make_features(Ptr, feats), make_features(Pva, feats)
    ytr = (Ptr["label1"] != "benign").astype(int).values
    yva = (Pva["label1"] != "benign").astype(int).values
    m = fit_es(lgbm("binary", seed, **modeling.BINARY_PARAMS), Xtr, ytr, Xva, yva)
    btr, bva = bin_metrics(ytr, m.predict_proba(Xtr)[:, 1]), bin_metrics(yva, m.predict_proba(Xva)[:, 1])
    return {"bin_best_iter": int(m.best_iteration_), "bin_roc_auc": bva["roc_auc"], "bin_pr_auc": bva["pr_auc"],
            "bin_f2": bva["f2"], "bin_recall": bva["recall"], "bin_fpr_benign": bva["fpr_benign"],
            "bin_gap_f2": btr["f2"] - bva["f2"]}


def run_k(k: int, out: Path, mode: str, n_folds: int, seed: int, params: dict, drop_fp: bool) -> None:
    t0 = time.time()
    pool, feats, purge_ns, log, n_test = make_pool(k, mode, seed)
    folds, per_rows = [], []
    for f, (tr, va, npurge) in enumerate(cv_folds(pool, purge_ns, n_folds, seed)):
        row = {"k": k, "fold": f, "train_rows": len(tr), "val_rows": len(va), "val_purged": npurge}
        row.update(eval_binary_fold(pool, feats, tr, va, seed))
        mrow, per = eval_multi_fold(pool, feats, tr, va, params, drop_fp, seed)
        row.update(mrow)
        folds.append(row)
        per_rows.append(per.assign(k=k, fold=f).rename_axis("label2").reset_index())
        print(f"  k={k} fold={f} val={len(va)} macroF1={row['multi_macro_f1']:.4f} "
              f"binAUC={row['bin_roc_auc']:.4f}", flush=True)
        gc.collect()
    d = out / f"{k}s"
    d.mkdir(parents=True, exist_ok=True)
    pd.concat(per_rows).to_csv(d / "per_class_folds.csv", index=False)
    meta = {"k": k, "mode": mode, "n_folds": n_folds, "pool_rows": len(pool), "test_rows_isolated": n_test,
            "n_groups": int(pool["group"].nunique()), "multi_params": params, "drop_fingerprint": drop_fp,
            "preprocess": {kk: v for kk, v in log.items() if not kk.startswith("_")},
            "elapsed_sec": round(time.time() - t0, 1), "folds": folds}
    (d / "folds.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False, default=float), encoding="utf-8")


def aggregate(out: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    folds, pers = [], []
    for k in range(1, 11):
        d = out / f"{k}s"
        if (d / "folds.json").exists():
            folds += json.loads((d / "folds.json").read_text(encoding="utf-8"))["folds"]
            pers.append(pd.read_csv(d / "per_class_folds.csv"))
    if not folds:
        return pd.DataFrame(), pd.DataFrame()
    fl = pd.DataFrame(folds)
    fl.to_csv(out / "cv_folds_long.csv", index=False)
    cols = ["bin_roc_auc", "bin_f2", "bin_fpr_benign", "bin_gap_f2", "multi_acc",
            "multi_macro_f1", "multi_attack_f1", "multi_gap"]
    agg = fl.groupby("k")[cols].agg(["mean", "std"])
    agg.columns = [f"{c}_{s}" for c, s in agg.columns]
    agg.insert(0, "val_rows_mean", fl.groupby("k")["val_rows"].mean().round(0))
    agg.to_csv(out / "cv_summary.csv")
    pcs = pd.concat(pers).groupby(["k", "label2"]).agg(
        precision_mean=("precision", "mean"), precision_std=("precision", "std"),
        recall_mean=("recall", "mean"), recall_std=("recall", "std"),
        f1_mean=("f1", "mean"), f1_std=("f1", "std"),
        support_min=("support", "min"), support_mean=("support", "mean"))
    pcs.to_csv(out / "cv_per_class.csv")
    return agg, pcs


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--k", type=int, nargs="*", default=list(range(1, 11)))
    ap.add_argument("--folds", type=int, default=5)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--group", choices=["block", "scenario"], default="block")
    ap.add_argument("--tuned", action="store_true", help="modeling.MULTI_PARAMS 사용")
    a = ap.parse_args()
    name = "cv" if a.group == "block" else "cv_scenario"
    params, drop_fp = (modeling.MULTI_PARAMS, modeling.MULTI_DROP_FINGERPRINT) if a.tuned else (BASE_PARAMS, False)
    out = ROOT / "artifacts" / "reports" / (name + ("_tuned" if a.tuned else ""))
    out.mkdir(parents=True, exist_ok=True)
    for k in a.k:
        if (out / f"{k}s" / "folds.json").exists() and not a.force:
            print(f"[skip] k={k}", flush=True)
            continue
        t = time.time()
        run_k(k, out, a.group, a.folds, a.seed, params, drop_fp)
        aggregate(out)
        print(f"[done] k={k} ({time.time() - t:.0f}s)", flush=True)
    agg, _ = aggregate(out)
    pd.set_option("display.width", 250)
    print(agg.round(4).to_string())


if __name__ == "__main__":
    main()
