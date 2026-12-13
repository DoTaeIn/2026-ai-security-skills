"""1s 베이스라인: 전처리(0행/메타/중복 제거 + 그룹 층화 분할) → LightGBM binary_1s / multi_1s.

    python src/train_baseline_1s.py            # Train/Val만 평가 (Test 격리)
    python src/train_baseline_1s.py --eval-test  # 최종 1회 평가 시에만

산출물:
    artifacts/models/1s/{binary_1s,multi_1s}.joblib
    artifacts/splits/split_1s.csv.gz           원본 행 번호(row_id) ↔ split
    artifacts/reports/baseline_1s/*.csv, metrics.json
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import joblib
import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import (
    accuracy_score, average_precision_score, balanced_accuracy_score, f1_score,
    fbeta_score, precision_recall_fscore_support, precision_score, recall_score, roc_auc_score,
)
from sklearn.model_selection import StratifiedGroupKFold

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(1, str(Path(__file__).resolve().parents[1]))
from eda import ID_COLS, LABEL_COLS, TIME_COLS, is_list_col, load_source  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
K = 1


# ------------------------------------------------------------------ 전처리
def build_dataset(data_dir: Path, block_sec: float, seed: int) -> tuple[pd.DataFrame, list[str], dict]:
    att = load_source(data_dir / "attack_data" / f"attack_samples_{K}sec.csv", "attack")
    ben = load_source(data_dir / "benign_data" / f"benign_samples_{K}sec.csv", "benign")
    df = pd.concat([att, ben], ignore_index=True)
    del att, ben
    df["row_id"] = np.arange(len(df))
    log: dict = {"raw_rows": len(df)}

    meta = [c for c in df.columns if c in TIME_COLS or c in ID_COLS or is_list_col(c)] + ["log_data-types"]
    feats = [c for c in df.columns if df[c].dtype == "float32"]
    log["dropped_meta_cols"] = len(meta)  # timestamp는 로드 시 이미 제외되어 timestamp_start/end로 집계
    log["n_features"] = len(feats)

    # 1) 0행 제거
    zero = (df[feats].fillna(0) == 0).all(axis=1)
    df = df.loc[~zero].copy()
    log["removed_zero_rows"] = int(zero.sum())

    # 2) 중복 제거: (피처, label2) 중복 제거 후 라벨 충돌 벡터 제거
    df["label2"] = df["label2"].astype(str)
    df["_h"] = pd.util.hash_pandas_object(df[feats], index=False).values
    n0 = len(df)
    df = df[~df.duplicated(["_h", "label2"])]
    log["removed_dup_rows"] = n0 - len(df)
    conflict = df.groupby("_h")["label2"].transform("nunique") > 1
    df = df[~conflict].copy()
    log["removed_conflict_rows"] = int(conflict.sum())

    # 3) 그룹 = (label_full, 30s 블록) / 연속구간 = (label_full, device) 시간순
    lf = df["label_full"].astype(str)
    t0 = df.groupby(lf)["timestamp_start"].transform("min")
    df["group"] = pd.factorize(lf)[0].astype("int64") * 100000 + (
        (df["timestamp_start"] - t0) // int(block_sec * 1e9)
    ).astype("int64")
    seg_key = lf + "|" + df["device_name"].astype(str)

    y, g = df["label2"].values, df["group"].values
    split = np.full(len(df), "train", dtype=object)
    tr, te = next(StratifiedGroupKFold(7, shuffle=True, random_state=seed).split(np.zeros(len(df)), y, g))
    split[te] = "test"
    _, va = next(StratifiedGroupKFold(6, shuffle=True, random_state=seed).split(np.zeros(len(tr)), y[tr], g[tr]))
    split[tr[va]] = "val"
    df["split"] = split

    # 4) Purge: 같은 연속구간에서 split이 바뀌는 경계의 K개 윈도우를 val/test 쪽에서 제거
    o = df.assign(_s=seg_key).sort_values(["_s", "timestamp_start"])
    s, sp, ts = o["_s"].values, o["split"].values, o["timestamp_start"].values
    adj = (s[1:] == s[:-1]) & (sp[1:] != sp[:-1]) & ((ts[1:] - ts[:-1]) <= 2 * K * 1e9)
    i_prev, i_next = np.where(adj)[0], np.where(adj)[0] + 1
    # train이 아닌 쪽을 버림 (둘 다 non-train이면 뒤쪽)
    victim = np.where(sp[i_next] != "train", i_next, i_prev)
    drop_idx = o.index.values[np.unique(victim)]
    df = df.drop(index=drop_idx)
    log["purged_boundary_rows"] = int(len(drop_idx))
    log["final_rows"] = len(df)
    return df[["row_id", "label1", "label2", "group", "split"] + feats], feats, log


# ------------------------------------------------------------------ 모델
def lgbm(objective: str, seed: int) -> lgb.LGBMClassifier:
    return lgb.LGBMClassifier(
        objective=objective, n_estimators=3000, learning_rate=0.05,
        num_leaves=31, max_depth=-1, min_child_samples=50,
        subsample=0.8, subsample_freq=1, colsample_bytree=0.8,
        reg_lambda=1.0, class_weight="balanced",
        random_state=seed, n_jobs=-1, verbose=-1,
    )


def bin_metrics(y, p, thr=0.5) -> dict:
    yhat = (p >= thr).astype(int)
    return {
        "precision": precision_score(y, yhat), "recall": recall_score(y, yhat),
        "f1": f1_score(y, yhat), "f2": fbeta_score(y, yhat, beta=2),
        "roc_auc": roc_auc_score(y, p), "pr_auc": average_precision_score(y, p),
        "fpr_benign": float(((yhat == 1) & (y == 0)).sum() / max((y == 0).sum(), 1)),
    }


def multi_metrics(y, yhat, classes) -> tuple[dict, pd.DataFrame]:
    attacks = [c for c in classes if c != "benign"]
    p, r, f, s = precision_recall_fscore_support(y, yhat, labels=classes, zero_division=0)
    per = pd.DataFrame({"precision": p, "recall": r, "f1": f, "support": s}, index=classes)
    return {
        "accuracy": accuracy_score(y, yhat),
        "balanced_acc": balanced_accuracy_score(y, yhat),
        "macro_f1": f1_score(y, yhat, labels=classes, average="macro", zero_division=0),
        "attack_macro_f1": f1_score(y, yhat, labels=attacks, average="macro", zero_division=0),
    }, per


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=ROOT)
    ap.add_argument("--block-sec", type=float, default=30.0)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--eval-test", action="store_true", help="최종 1회만 사용. 튜닝 중에는 금지")
    a = ap.parse_args()
    t_start = time.time()

    rep = ROOT / "artifacts" / "reports" / "baseline_1s"
    mdir = ROOT / "artifacts" / "models" / "1s"
    sdir = ROOT / "artifacts" / "splits"
    for d in (rep, mdir, sdir):
        d.mkdir(parents=True, exist_ok=True)

    df, feats, log = build_dataset(a.data_dir, a.block_sec, a.seed)
    df[["row_id", "label2", "group", "split"]].to_csv(sdir / "split_1s.csv.gz", index=False)
    dist = pd.crosstab(df["label2"], df["split"])[["train", "val", "test"]]
    dist.to_csv(rep / "split_distribution.csv")

    parts = {s: df[df["split"] == s] for s in ("train", "val", "test")}
    eval_sets = ["train", "val"] + (["test"] if a.eval_test else [])
    X = {s: parts[s][feats] for s in parts}
    res: dict = {"preprocess": log, "split_rows": {s: len(v) for s, v in parts.items()}}

    # ---- binary_1s
    yb = {s: (parts[s]["label1"].astype(str) != "benign").astype(int).values for s in parts}
    mb = lgbm("binary", a.seed)
    mb.fit(X["train"], yb["train"], eval_set=[(X["val"], yb["val"])],
           callbacks=[lgb.early_stopping(100, verbose=False)])
    res["binary_1s"] = {"best_iter": int(mb.best_iteration_)}
    for s in eval_sets:
        res["binary_1s"][s] = bin_metrics(yb[s], mb.predict_proba(X[s])[:, 1])
    joblib.dump({"model": mb, "features": feats}, mdir / "binary_1s.joblib")

    # ---- multi_1s
    classes = sorted(df["label2"].unique())
    cidx = {c: i for i, c in enumerate(classes)}
    ym = {s: parts[s]["label2"].map(cidx).values for s in parts}
    mm = lgbm("multiclass", a.seed)
    mm.fit(X["train"], ym["train"], eval_set=[(X["val"], ym["val"])],
           callbacks=[lgb.early_stopping(100, verbose=False)])
    res["multi_1s"] = {"best_iter": int(mm.best_iteration_), "classes": classes}
    per_tables = {}
    for s in eval_sets:
        yhat = np.array(classes)[mm.predict(X[s])]
        overall, per = multi_metrics(parts[s]["label2"].values, yhat, classes)
        res["multi_1s"][s] = overall
        per_tables[s] = per
    joblib.dump({"model": mm, "features": feats, "classes": classes}, mdir / "multi_1s.joblib")

    per_all = pd.concat({s: t for s, t in per_tables.items()}, axis=1)
    per_all.to_csv(rep / "multi_1s_per_class.csv")
    imp = pd.DataFrame({
        "binary_gain": mb.booster_.feature_importance("gain"),
        "multi_gain": mm.booster_.feature_importance("gain"),
    }, index=feats)
    (imp / imp.sum()).round(4).sort_values("multi_gain", ascending=False).to_csv(rep / "feature_importance.csv")
    res["elapsed_sec"] = round(time.time() - t_start, 1)
    (rep / "metrics.json").write_text(json.dumps(res, indent=2, ensure_ascii=False, default=float), encoding="utf-8")

    # ---- 콘솔 요약
    pd.set_option("display.width", 160)
    print("preprocess:", log)
    print(dist.to_string())
    b = pd.DataFrame({s: res["binary_1s"][s] for s in eval_sets}).T
    b["gap(train-val)"] = np.nan
    print(f"\n[binary_1s] best_iter={res['binary_1s']['best_iter']}")
    print(b.drop(columns="gap(train-val)").round(4).to_string())
    m = pd.DataFrame({s: res["multi_1s"][s] for s in eval_sets}).T
    print(f"\n[multi_1s] best_iter={res['multi_1s']['best_iter']}")
    print(m.round(4).to_string())
    show = per_all.loc[[c for c in classes]].copy()
    cols = [(s, mtr) for s in eval_sets for mtr in ("precision", "recall")] + [("val", "support")]
    print("\n[multi_1s per-class]")
    print(show[cols].round(3).to_string())
    print(f"\nelapsed {res['elapsed_sec']}s -> {rep}")


if __name__ == "__main__":
    main()
