"""공장 시나리오용 데이터 분리 + 전용 모델 학습 (k=1).

기존 Test는 30초 조각으로 흩어져 있어 연속 재생에 쓸 수 없다. 시나리오 전용으로 다시 나눈다.
  fit  : 모델 학습          es  : early stopping
  dev  : 경보 정책 튜닝     eval: 최종 시뮬레이션 (정책 확정 뒤에만 사용)

분리 규칙
  정상                         : 1시간 캡처를 시간순으로 fit 0-34분 / es 34-40분 / dev 40-50분 / eval 50-60분
  ddos·dos·recon·mitm·malware : label_full(공격 실행) 통째로 한쪽에만 → holdout="run"
  web·bruteforce               : 실행이 5~8개뿐이라 각 실행을 시간순으로 분리 → holdout="tail"
                                 (같은 실행의 뒷부분이므로 성능이 낙관적일 수 있음)
0행·중복·라벨 충돌 제거는 fit/es에만 적용한다. dev/eval은 운영처럼 모든 윈도우를 그대로 둔다.

    python src/scenario_data.py
산출물: artifacts/models/scenario_1s/*.joblib, artifacts/scenario/pools.pkl (dev/eval 윈도우별 확률)
"""
from __future__ import annotations

import gc
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import modeling  # noqa: E402
from modeling import bin_metrics, fit_es, lgbm, multi_metrics  # noqa: E402
from preprocess import ROOT, is_zero_row, load_source, make_features  # noqa: E402

SEED = 42
GAP = 5  # 시간순 분리 경계에서 버리는 윈도우 수(초)
TAIL_CLASSES = ("web", "bruteforce")
PARTS = ("fit", "es", "dev", "eval")
BENIGN_EDGES = (0, 2040, 2400, 3000, 3600)
TAIL_FRAC = (0.0, 0.50, 0.60, 0.80, 1.0)
RUN_FRAC = (0.55, 0.10, 0.175, 0.175)
OUT = ROOT / "artifacts" / "scenario"
MDIR = ROOT / "artifacts" / "models" / "scenario_1s"


def time_split(sec: np.ndarray, edges) -> np.ndarray:
    part = np.full(len(sec), "drop", dtype=object)
    for p, lo, hi in zip(PARTS, edges[:-1], edges[1:]):
        part[(sec >= lo + (GAP if lo > 0 else 0)) & (sec < hi)] = p
    return part


def assign_parts(df: pd.DataFrame) -> pd.DataFrame:
    df["part"], df["holdout"] = "drop", "run"
    df["sec"] = ((df["timestamp_start"] - df.groupby("label_full")["timestamp_start"].transform("min")) / 1e9).round().astype(int)
    ben = (df["label1"] == "benign").values
    df.loc[ben, "part"] = time_split(df.loc[ben, "sec"].values, BENIGN_EDGES)
    rng = np.random.RandomState(SEED)
    for cls in sorted(df.loc[~ben, "label2"].unique()):
        m = (df["label2"] == cls).values
        if cls in TAIL_CLASSES:
            for _, idx in df[m].groupby("label_full").groups.items():
                s = df.loc[idx, "sec"].values
                df.loc[idx, "part"] = time_split(s, [f * (s.max() + 1) for f in TAIL_FRAC])
            df.loc[m, "holdout"] = "tail"
            continue
        runs = rng.permutation(sorted(df.loc[m, "label_full"].unique()))
        cut = np.round(np.cumsum(RUN_FRAC) * len(runs)).astype(int)
        for p, r in zip(PARTS, np.split(runs, cut[:-1])):
            df.loc[m & df["label_full"].isin(r).values, "part"] = p
    return df


def clean(d: pd.DataFrame, feats: list[str]) -> pd.DataFrame:
    d = d[~is_zero_row(d[feats])]
    d = d.assign(_h=pd.util.hash_pandas_object(d[feats], index=False).values)
    d = d[~d.duplicated(["_h", "label2"])]
    return d[d.groupby("_h")["label2"].transform("nunique") == 1]


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    MDIR.mkdir(parents=True, exist_ok=True)
    df = pd.concat([load_source(ROOT / f"{s}_data" / f"{s}_samples_1sec.csv", s) for s in ("attack", "benign")],
                   ignore_index=True)
    feats = [c for c in df.columns if df[c].dtype == "float32"]
    keep = ["label1", "label2", "label4", "label_full", "device_name"]
    df = df[keep + ["timestamp_start"] + feats]
    for c in keep:
        df[c] = df[c].astype(str)
    df = assign_parts(df)
    gc.collect()
    print(pd.crosstab(df["label2"], df["part"]).to_string())

    fit, es = clean(df[df.part == "fit"], feats), clean(df[df.part == "es"], feats)
    Xf, Xe = make_features(fit, feats), make_features(es, feats)
    yb = [(d["label1"] != "benign").astype(int).values for d in (fit, es)]
    mb = fit_es(lgbm("binary", SEED, **modeling.BINARY_PARAMS), Xf, yb[0], Xe, yb[1])
    classes = sorted(fit["label2"].unique())
    ym = [d["label2"].map({c: i for i, c in enumerate(classes)}).values for d in (fit, es)]
    mm = fit_es(lgbm("multiclass", SEED, **modeling.MULTI_PARAMS), Xf, ym[0], Xe, ym[1])
    joblib.dump({"model": mb, "features": list(Xf.columns)}, MDIR / "binary.joblib")
    joblib.dump({"model": mm, "features": list(Xf.columns), "classes": classes}, MDIR / "multi.joblib")

    # 윈도우는 서로 독립이므로 dev/eval 전체를 한 번만 채점해 두고 시뮬레이션에서는 조회만 한다.
    pools = {}
    for part in ("dev", "eval"):
        d = df[df.part == part].sort_values(["label_full", "device_name", "sec"]).reset_index(drop=True)
        zero = is_zero_row(d[feats])
        X = make_features(d, feats)
        p, pm = mb.predict_proba(X)[:, 1], mm.predict_proba(X)
        p[zero], pm[zero] = np.nan, np.nan  # 0행은 모델을 호출하지 않음
        out = d[keep + ["sec", "holdout"]].copy()
        out["zero"], out["p_attack"] = zero, p
        for i, c in enumerate(classes):
            out[f"p_{c}"] = pm[:, i]
        pools[part] = out
        if part == "dev":  # eval은 여기서 지표를 보지 않는다
            live = ~zero
            print("dev binary:", {a: round(b, 4) for a, b in
                                  bin_metrics((d["label1"] != "benign").astype(int).values[live], p[live]).items()})
            o, per = multi_metrics(d["label2"].values[live], np.array(classes)[pm[live].argmax(1)], classes)
            print("dev multi:", {a: round(b, 4) for a, b in o.items()})
            print(per.round(3).to_string())
    pools["classes"] = classes
    joblib.dump(pools, OUT / "pools.pkl")


if __name__ == "__main__":
    main()
