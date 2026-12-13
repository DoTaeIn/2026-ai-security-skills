"""구성 비교용 교차 예측: k=1,3,5,10을 공통 시간 기준 5개 fold로 나눠 재학습하고 모든 윈도우의 확률을 저장.

  정상                         : 1시간을 연속된 12분 구간 5개로 분리
  ddos·dos·recon·mitm·malware : label_full(공격 실행) 통째로 한 fold에만
  web·bruteforce               : 실행이 적어 각 실행을 시간순 5등분 (같은 실행의 다른 시점 → 낙관적일 수 있음)
모든 k가 같은 fold 배정을 쓰므로 어느 길이의 모델도 평가 구간을 학습하지 않는다.
fold f 예측: f+1은 early stopping, 나머지 3개로 학습.

--group variant : 공격 변형(label4)을 통째로 한 fold에만 둔다 → 처음 보는 공격 변형
--group device  : 장비를 통째로 한 fold에만 둔다(정상·공격 모두) → 처음 보는 장비
  두 경우 early stopping은 학습 구간에서 뗀 (label_full, 30초 블록) 10%를 쓴다(변형이 2개뿐인 종류가 학습에서 사라지지 않게).

    python src/scenario_cv.py --ks 1 3 5 10
산출물: artifacts/scenario/cv/{k}s.pkl, cv_variant/, cv_device/
"""
from __future__ import annotations

import argparse
import gc
import sys
import time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import modeling  # noqa: E402
from modeling import fit_es, lgbm  # noqa: E402
from preprocess import ROOT, is_zero_row, load_source, make_features  # noqa: E402
from scenario_data import GAP, SEED, TAIL_CLASSES, clean  # noqa: E402

N_FOLDS = 5
KEEP = ["label1", "label2", "label4", "label_full", "device_name"]
OUT = ROOT / "artifacts" / "scenario" / "cv"


def time_fold(s: np.ndarray, k: int, total: int) -> np.ndarray:
    """윈도우 [s, s+k)가 한 구간에 완전히 들어가고 구간 시작에서 GAP초 이상 떨어진 것만 사용."""
    L = total / N_FOLDS
    f = np.clip((s // L).astype(int), 0, N_FOLDS - 1)
    ok = (s + k <= np.ceil((f + 1) * L)) & ((f == 0) | (s >= f * L + GAP))
    return np.where(ok, f, -1)


def load(k: int) -> tuple[pd.DataFrame, list[str]]:
    df = pd.concat([load_source(ROOT / f"{s}_data" / f"{s}_samples_{k}sec.csv", s) for s in ("attack", "benign")],
                   ignore_index=True)
    feats = [c for c in df.columns if df[c].dtype == "float32"]
    df = df[KEEP + ["timestamp_start"] + feats]
    for c in KEEP:
        df[c] = df[c].astype(str)
    return df, feats


def make_meta(df: pd.DataFrame) -> dict:
    """k=1에서 실행별 시작 시각·길이·fold를 정해 모든 k에 공통으로 쓴다."""
    g = df.groupby("label_full")
    t0, t1 = g.timestamp_start.min(), g.timestamp_start.max()
    meta = {"t0": t0.to_dict(), "total": (((t1 - t0) / 1e9).round().astype(int) + 1).to_dict(), "fold": {}}
    rng, cls = np.random.RandomState(SEED), g.label2.first()
    for c in sorted(set(cls) - {"benign", *TAIL_CLASSES}):
        for i, r in enumerate(rng.permutation(sorted(cls.index[cls == c]))):
            meta["fold"][r] = i % N_FOLDS
    return meta


def unseen_fold(df: pd.DataFrame, group: str, k: int, meta: dict) -> np.ndarray:
    """시드로 섞어 fold에 고르게 배정. variant에서 정상은 시간 구간, device에서는 정상도 장비로 나눈다."""
    rng, out = np.random.RandomState(SEED), np.full(len(df), -1)
    ben = (df.label1 == "benign").values
    if group == "device":
        # 같은 부류(통신 장비, 플러그, 카메라, 센서)가 한 fold에 몰리지 않게 부류별로 배정
        def kind(d):
            return ("net" if d in ("ap", "edge1", "mqtt-broker", "router", "switch") else "plug" if d.startswith("plug-")
                    else "cam" if d.endswith("camera") else "sensor")
        devs, fold = sorted(df.device_name.unique()), {}
        for kd in ("net", "plug", "cam", "sensor"):
            for d in rng.permutation([d for d in devs if kind(d) == kd]):
                fold[d] = len(fold) % N_FOLDS
        return df.device_name.map(fold).values
    for c in sorted(df.label2[~ben].unique()):
        for i, v in enumerate(rng.permutation(sorted(df.label4[df.label2 == c].unique()))):
            out[(df.label4 == v).values & ~ben] = i % N_FOLDS
    lf = df.label_full[ben].iloc[0]
    out[ben] = time_fold(df.sec.values[ben], k, meta["total"][lf])
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ks", type=int, nargs="+", default=[1, 3, 5, 10])
    ap.add_argument("--group", choices=("run", "variant", "device"), default="run")
    a = ap.parse_args()
    dst = OUT if a.group == "run" else OUT.parent / f"cv_{a.group}"
    dst.mkdir(parents=True, exist_ok=True)
    mf = OUT / "meta.pkl"
    for k in a.ks:
        t = time.time()
        df, feats = load(k)
        if k == 1 and not mf.exists():
            joblib.dump(make_meta(df), mf)
        meta = joblib.load(mf)
        assert set(df.label_full) <= set(meta["t0"]), "k별 실행 이름이 다름"
        raw = (df.timestamp_start - df.label_full.map(meta["t0"])) / 1e9
        df["sec"] = raw.round().astype(int)
        off = float((raw - df.sec).abs().max())
        df["fold"] = df.label_full.map(meta["fold"]).fillna(-1).astype(int)
        for lf in [x for x in meta["t0"] if x not in meta["fold"]]:
            m = (df.label_full == lf).values
            df.loc[m, "fold"] = time_fold(df.loc[m, "sec"].values, k, meta["total"][lf])
        if a.group != "run":
            df["fold"] = unseen_fold(df, a.group, k, meta)
        classes = sorted(df.label2.unique())
        cid = {c: i for i, c in enumerate(classes)}
        p, pm, zero = np.full(len(df), np.nan), np.full((len(df), len(classes)), np.nan), is_zero_row(df[feats])
        for f in range(N_FOLDS):
            es_f = (f + 1) % N_FOLDS
            if a.group == "run":
                tr, va = ~df.fold.isin([f, es_f, -1]), df.fold == es_f
            else:
                pool = ~df.fold.isin([f, -1])
                block = pd.util.hash_pandas_object(df.label_full + "|" + (df.sec // 30).astype(str), index=False).values % 10
                tr, va = pool & (block != 0), pool & (block == 0)
            fit, es = clean(df[tr], feats), clean(df[va], feats)
            Xf, Xe = make_features(fit, feats), make_features(es, feats)
            te = np.flatnonzero((df.fold == f).values & ~zero)
            Xt = make_features(df.iloc[te], feats)
            yb = [(d.label1 != "benign").astype(int).values for d in (fit, es)]
            seen = sorted(fit.label2.unique())  # 장비 제외 시 edge1 fold에는 web이 학습에 없다
            es_m = es.label2.isin(seen).values
            ym = [d.label2.map({c: i for i, c in enumerate(seen)}).values for d in (fit, es[es_m])]
            mb = fit_es(lgbm("binary", SEED, **modeling.BINARY_PARAMS), Xf, yb[0], Xe, yb[1])
            p[te] = mb.predict_proba(Xt)[:, 1]
            mm = fit_es(lgbm("multiclass", SEED, **modeling.MULTI_PARAMS), Xf, ym[0], Xe[es_m], ym[1])
            pm[te] = 0.0
            pm[np.ix_(te, [cid[c] for c in seen])] = mm.predict_proba(Xt)
            print(f"k={k} fold={f} fit={len(fit)} es={len(es)} test={len(te)} {time.time() - t:.0f}s", flush=True)
            del fit, es, Xf, Xe, Xt
            gc.collect()
        out = df.loc[df.fold >= 0, KEEP + ["sec", "fold"]].copy()
        keep = (df.fold >= 0).values
        out["zero"], out["p_attack"] = zero[keep], p[keep]
        for c, i in cid.items():
            out[f"p_{c}"] = pm[keep, i]
        joblib.dump({"df": out, "classes": classes}, dst / f"{k}s.pkl")
        live = out[~out.zero]
        ben = live[live.label1 == "benign"]
        pred = live[[f"p_{c}" for c in classes]].values.argmax(1)
        print(f"k={k} offset_max={off:.3f}s benign>=.5 {(ben.p_attack >= .5).mean():.4f} "
              f"attack>=.5 {(live[live.label1 != 'benign'].p_attack >= .5).mean():.4f} "
              f"multi_acc {(pred == live.label2.map(cid)).mean():.4f}", flush=True)
        del df, out
        gc.collect()


if __name__ == "__main__":
    main()
