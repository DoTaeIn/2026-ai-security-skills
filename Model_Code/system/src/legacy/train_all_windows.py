"""k = 1..10 전 구간 binary_{k}s / multi_{k}s 학습 (1s에서 확정한 base+fe 파이프라인).

파이프라인 (k마다 동일):
  0행 제거 → 메타 17개 제외(수치 피처 71개만 사용) → (피처, label2) 중복 제거 → 라벨 충돌 제거
  → 그룹 (label_full, 30s 블록) StratifiedGroupKFold 분할 (test ~1/7, val ~1/6 of rest)
  → 시간 기준 경계 퍼지 → 비율/밀도 파생 피처 13개 추가(행 단위, fit 없음) → LightGBM
퍼지 규칙: 같은 연속구간(label_full, device) 안에서 서로 다른 split의 두 윈도우가
  |start_i - start_j| < (윈도우 길이 + 간격) 이면 "겹침/인접"으로 보고, 우선순위 train > val > test
  에서 낮은 쪽 행을 제거한다. 겹치는 윈도우(간격 < 길이)일수록 퍼지 폭이 자동으로 넓어진다.

    python src/train_all_windows.py              # 이미 끝난 k는 건너뜀
    python src/train_all_windows.py --k 3 7 --force
Test는 평가하지 않는다(--eval-test 는 최종 1회용).
"""
from __future__ import annotations

import argparse
import gc
import json
import sys
import time
from pathlib import Path

import joblib
import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.model_selection import StratifiedGroupKFold

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(1, str(Path(__file__).resolve().parents[1]))
from eda import load_source  # noqa: E402
from exp_1s_features import add_ratio_features  # noqa: E402
from train_baseline_1s import bin_metrics, lgbm, multi_metrics  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
PRIORITY = {"train": 0, "val": 1, "test": 2}


def window_structure(df: pd.DataFrame) -> dict:
    """source별 윈도우 길이/간격(같은 label_full·device 안 연속 행 기준)."""
    out = {}
    for src, d in df.groupby("source", observed=True):
        d = d.sort_values(["_segkey", "timestamp_start"])
        ln = (d["timestamp_end"] - d["timestamp_start"]) / 1e9
        st = np.diff(d["timestamp_start"].values) / 1e9
        same = d["_segkey"].values[1:] == d["_segkey"].values[:-1]
        st = st[same & (st > 0)]
        out[str(src)] = {
            "len_sec": float(np.median(ln)),
            "step_sec": float(np.median(st)) if len(st) else float("nan"),
            "overlap_share": float((st < np.median(ln)).mean()) if len(st) else 0.0,
        }
    return out


def build_dataset(k: int, block_sec: float, seed: int, max_shift: int = 6):
    att = load_source(ROOT / "attack_data" / f"attack_samples_{k}sec.csv", "attack")
    ben = load_source(ROOT / "benign_data" / f"benign_samples_{k}sec.csv", "benign")
    df = pd.concat([att, ben], ignore_index=True)
    del att, ben
    gc.collect()
    feats = [c for c in df.columns if df[c].dtype == "float32"]
    df = df[["source", "label_full", "label1", "label2", "device_name", "timestamp_start", "timestamp_end"] + feats]
    for c in ("source", "label_full", "label1", "label2", "device_name"):
        df[c] = df[c].astype(str)
    df["_segkey"] = df["label_full"] + "|" + df["device_name"]
    log: dict = {"raw_rows": len(df), "n_base_features": len(feats)}
    struct = window_structure(df)
    log["window_structure"] = struct

    zero = (df[feats].fillna(0) == 0).all(axis=1)
    df = df.loc[~zero]
    log["removed_zero_rows"] = int(zero.sum())
    h = pd.util.hash_pandas_object(df[feats], index=False).values
    df = df.assign(_h=h)
    n0 = len(df)
    df = df[~df.duplicated(["_h", "label2"])]
    log["removed_dup_rows"] = n0 - len(df)
    conflict = df.groupby("_h")["label2"].transform("nunique") > 1
    df = df[~conflict].copy()
    log["removed_conflict_rows"] = int(conflict.sum())

    t0 = df.groupby("label_full")["timestamp_start"].transform("min")
    df["group"] = pd.factorize(df["label_full"])[0].astype("int64") * 100000 + (
        (df["timestamp_start"] - t0) // int(block_sec * 1e9)).astype("int64")
    y, g = df["label2"].values, df["group"].values
    split = np.full(len(df), "train", dtype=object)
    tr, te = next(StratifiedGroupKFold(7, shuffle=True, random_state=seed).split(np.zeros(len(df)), y, g))
    split[te] = "test"
    _, va = next(StratifiedGroupKFold(6, shuffle=True, random_state=seed).split(np.zeros(len(tr)), y[tr], g[tr]))
    split[tr[va]] = "val"
    df["split"] = split

    # 시간 기준 퍼지: 윈도우 길이 + 간격(가장 보수적인 source 기준) 이내의 다른 split 행 제거
    ln = max(v["len_sec"] for v in struct.values())
    step = np.nanmax([v["step_sec"] for v in struct.values()])
    purge_ns = int((ln + step) * 1e9)
    o = df.sort_values(["_segkey", "timestamp_start"])
    seg, ts = o["_segkey"].values, o["timestamp_start"].values
    pr = o["split"].map(PRIORITY).values
    victim = purge_victims(seg, ts, pr, purge_ns, max_shift)
    df = df.drop(index=o.index.values[victim])
    log.update({"purge_window_sec": round(purge_ns / 1e9, 2), "purged_rows": int(victim.sum()),
                "final_rows": len(df)})
    log["_purge_ns"] = purge_ns
    return df[["label1", "label2", "split", "group", "_segkey", "timestamp_start"] + feats], feats, log


def purge_victims(seg, ts, pr, purge_ns: int, max_shift: int = 6) -> np.ndarray:
    """seg/ts는 (segkey, timestamp) 정렬 상태. split 우선순위(pr)가 다른 인접 윈도우 중 낮은 쪽을 표시."""
    victim = np.zeros(len(seg), dtype=bool)
    for j in range(1, max_shift + 1):
        a, b = slice(0, len(seg) - j), slice(j, len(seg))
        hit = (seg[a] == seg[b]) & (pr[a] != pr[b]) & ((ts[b] - ts[a]) < purge_ns)
        ia, ib = np.where(hit)[0], np.where(hit)[0] + j
        lose = np.where(pr[ia] > pr[ib], ia, ib)
        victim[lose] = True
    return victim


def run_k(k: int, a) -> dict:
    t = time.time()
    rep = ROOT / "artifacts" / "reports" / "windows" / f"{k}s"
    mdir = ROOT / "artifacts" / "models" / f"{k}s"
    rep.mkdir(parents=True, exist_ok=True)
    mdir.mkdir(parents=True, exist_ok=True)

    df, feats, log = build_dataset(k, a.block_sec, a.seed)
    parts = {s: df[df["split"] == s] for s in ("train", "val", "test")}
    del df
    X = {s: add_ratio_features(p[feats]) for s, p in parts.items()}
    cols = list(X["train"].columns)
    sets = ["train", "val"] + (["test"] if a.eval_test else [])
    res: dict = {"k": k, "preprocess": log, "n_features": len(cols),
                 "split_rows": {s: len(p) for s, p in parts.items()},
                 "split_dist": pd.crosstab(pd.concat([p["label2"] for p in parts.values()]),
                                           pd.concat([p["split"] for p in parts.values()])).to_dict()}

    yb = {s: (p["label1"] != "benign").astype(int).values for s, p in parts.items()}
    mb = lgbm("binary", a.seed)
    mb.fit(X["train"], yb["train"], eval_set=[(X["val"], yb["val"])],
           callbacks=[lgb.early_stopping(100, verbose=False)])
    res["binary"] = {"best_iter": int(mb.best_iteration_)}
    for s in sets:
        res["binary"][s] = bin_metrics(yb[s], mb.predict_proba(X[s])[:, 1])
    joblib.dump({"model": mb, "features": cols}, mdir / f"binary_{k}s.joblib")

    classes = sorted(parts["train"]["label2"].unique())
    cidx = {c: i for i, c in enumerate(classes)}
    ym = {s: p["label2"].map(cidx).values for s, p in parts.items()}
    mm = lgbm("multiclass", a.seed)
    mm.fit(X["train"], ym["train"], eval_set=[(X["val"], ym["val"])],
           callbacks=[lgb.early_stopping(100, verbose=False)])
    res["multi"] = {"best_iter": int(mm.best_iteration_), "classes": classes}
    per = {}
    for s in sets:
        yhat = np.array(classes)[mm.predict(X[s])]
        res["multi"][s], per[s] = multi_metrics(parts[s]["label2"].values, yhat, classes)
    joblib.dump({"model": mm, "features": cols, "classes": classes}, mdir / f"multi_{k}s.joblib")
    pd.concat(per, axis=1).to_csv(rep / "multi_per_class.csv")
    imp = pd.DataFrame({"binary_gain": mb.booster_.feature_importance("gain"),
                        "multi_gain": mm.booster_.feature_importance("gain")}, index=cols)
    (imp / imp.sum()).round(4).sort_values("multi_gain", ascending=False).to_csv(rep / "feature_importance.csv")
    res["ttl_win_importance_share"] = round(float(
        (imp / imp.sum()).loc[[c for c in cols if "ttl" in c or "window-size" in c], "multi_gain"].sum()), 3)
    res["elapsed_sec"] = round(time.time() - t, 1)
    (rep / "metrics.json").write_text(json.dumps(res, indent=2, ensure_ascii=False, default=float), encoding="utf-8")
    del parts, X, mb, mm
    gc.collect()
    return res


def summary_row(r: dict) -> dict:
    b, m = r["binary"]["val"], r["multi"]
    st = r["preprocess"]["window_structure"]
    return {
        "k": r["k"], "rows": r["preprocess"]["final_rows"], "val_rows": r["split_rows"]["val"],
        "atk_step_s": st.get("attack", {}).get("step_sec"), "atk_overlap": st.get("attack", {}).get("overlap_share"),
        "purge_s": r["preprocess"]["purge_window_sec"], "purged": r["preprocess"]["purged_rows"],
        "bin_roc_auc": b["roc_auc"], "bin_f2": b["f2"], "bin_fpr_benign": b["fpr_benign"],
        "multi_acc": m["val"]["accuracy"], "multi_macro_f1": m["val"]["macro_f1"],
        "multi_attack_f1": m["val"]["attack_macro_f1"],
        "multi_gap": m["train"]["macro_f1"] - m["val"]["macro_f1"],
        "ttl_win_share": r["ttl_win_importance_share"], "sec": r["elapsed_sec"],
    }


def write_summary(out: Path) -> pd.DataFrame:
    rows, per = [], {}
    for k in range(1, 11):
        f = out / f"{k}s" / "metrics.json"
        if f.exists():
            rows.append(summary_row(json.loads(f.read_text(encoding="utf-8"))))
            pc = pd.read_csv(out / f"{k}s" / "multi_per_class.csv", header=[0, 1], index_col=0)
            per[k] = pc["val"][["precision", "recall"]]
    s = pd.DataFrame(rows)
    s.to_csv(out / "summary.csv", index=False)
    s.to_json(out / "summary.json", orient="records", indent=2)
    if per:
        pcs = pd.concat(per, axis=1)
        pcs.to_csv(out / "per_class_val.csv")
    return s


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--k", type=int, nargs="*", default=list(range(1, 11)))
    ap.add_argument("--block-sec", type=float, default=30.0)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--eval-test", action="store_true")
    a = ap.parse_args()
    out = ROOT / "artifacts" / "reports" / "windows"
    out.mkdir(parents=True, exist_ok=True)
    for k in a.k:
        if (out / f"{k}s" / "metrics.json").exists() and not a.force:
            print(f"[skip] k={k}", flush=True)
            continue
        r = run_k(k, a)
        sr = summary_row(r)
        print(f"[done] k={k} rows={sr['rows']} purge={sr['purge_s']}s/{sr['purged']} "
              f"binAUC={sr['bin_roc_auc']:.4f} macroF1={sr['multi_macro_f1']:.4f} ({sr['sec']}s)", flush=True)
        write_summary(out)  # 중간 저장
    s = write_summary(out)
    pd.set_option("display.width", 220)
    print(s.round(4).to_string(index=False))


if __name__ == "__main__":
    main()
