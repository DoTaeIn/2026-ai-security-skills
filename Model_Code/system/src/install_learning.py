"""설치 학습 실험: 처음 보는 장비의 정상 트래픽을 N분 학습하면 오경보가 얼마나 줄어드나.

장비를 5개 fold로 나눠 한 fold를 "새 장비"로 둔다(scenario_cv.py --group device와 같은 배정).
  학습 : 나머지 장비의 공격 전체 + 나머지 장비의 정상 앞 30분 + 새 장비의 정상 앞 N분
  평가 : 새 장비의 정상 뒤 30분(오경보), 새 장비의 공격(탐지율, 종류)
평가하는 30분은 다른 장비의 정상도 학습하지 않는다(같은 시각의 정보가 새는 것을 막음).
새 장비의 공격은 학습에 쓰지 않는다. 기준값은 최종 시스템의 것을 그대로 쓴다.

    python src/install_learning.py --train          # 모델 학습 (중단해도 이어서 실행됨)
    python src/install_learning.py --eval --n 100   # 시나리오 100개로 평가
산출물: artifacts/scenario/install/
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
from alert_load import poisson_upper  # noqa: E402
from cumulative import KS  # noqa: E402
from modeling import fit_es, lgbm  # noqa: E402
from preprocess import is_zero_row, make_features  # noqa: E402
from scenario_cv import KEEP, N_FOLDS, OUT as CV, load, unseen_fold  # noqa: E402
from scenario_data import GAP, SEED, clean  # noqa: E402
from staged import POLICY  # noqa: E402

OUT = CV.parent / "install"
MINUTES = (0, 3, 10, 30)
HALF = 1800


def train(ks: list[int]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    meta = joblib.load(CV / "meta.pkl")
    for k in ks:
        todo = [n for n in MINUTES if not (OUT / f"{n}min_{k}s.pkl").exists()]
        if not todo:
            continue
        t = time.time()
        df, feats = load(k)
        df["sec"] = ((df.timestamp_start - df.label_full.map(meta["t0"])) / 1e9).round().astype(int)
        df["fold"] = unseen_fold(df, "device", k, meta)
        ben, zero = (df.label1 == "benign").values, is_zero_row(df[feats])
        end, fold = df.sec.values + k, df.fold.values
        block = pd.util.hash_pandas_object(df.label_full + "|" + (df.sec // 30).astype(str), index=False).values % 10 == 0
        test = ~ben | (df.sec.values >= HALF)
        classes = sorted(df.label2.unique())
        cid = {c: i for i, c in enumerate(classes)}
        for n in todo:
            p, pm = np.full(len(df), np.nan, np.float32), np.full((len(df), len(classes)), np.nan, np.float32)
            for f in range(N_FOLDS):
                new = fold == f
                # 평가 구간과 GAP초 이상 띄운다
                pool = (~new & (~ben | (end <= HALF - GAP))) | (new & ben & (end <= min(n * 60, HALF - GAP)))
                assert not (pool & new & ~ben).any() and not (pool & ben & (df.sec.values >= HALF)).any()
                fit, es = clean(df[pool & ~block], feats), clean(df[pool & block], feats)
                seen = sorted(fit.label2.unique())
                es_m = es.label2.isin(seen).values
                te = np.flatnonzero(new & test & ~zero)
                Xf, Xe, Xt = (make_features(d, feats) for d in (fit, es, df.iloc[te]))
                yb = [(d.label1 != "benign").astype(int).values for d in (fit, es)]
                ym = [d.label2.map({c: i for i, c in enumerate(seen)}).values for d in (fit, es[es_m])]
                p[te] = fit_es(lgbm("binary", SEED, **modeling.BINARY_PARAMS), Xf, yb[0], Xe, yb[1]).predict_proba(Xt)[:, 1]
                pm[te] = 0.0
                pm[np.ix_(te, [cid[c] for c in seen])] = fit_es(
                    lgbm("multiclass", SEED, **modeling.MULTI_PARAMS), Xf, ym[0], Xe[es_m], ym[1]).predict_proba(Xt)
                del fit, es, Xf, Xe, Xt
                gc.collect()
            out = df.loc[test, KEEP + ["sec", "fold"]].copy()
            out["zero"], out["p_attack"] = zero[test], p[test]
            for c, i in cid.items():
                out[f"p_{c}"] = pm[test, i]
            joblib.dump({"df": out, "classes": classes}, OUT / f"{n}min_{k}s.pkl")
            b = out[(out.label1 == "benign") & ~out.zero].p_attack
            print(f"k={k} N={n}min benign>=.95 {(b >= .95).mean():.4f} {time.time() - t:.0f}s", flush=True)
        del df
        gc.collect()


def evaluate(n_scen: int) -> None:
    from mass_eval import benign_load, boot, schedules, score_attacks
    P = json.loads(POLICY.read_text(encoding="utf-8"))["approx_10"]
    ev, rows, devs = schedules(n_scen), [], {}
    for n in MINUTES:
        data = {}
        for k in KS:
            o = joblib.load(OUT / f"{n}min_{k}s.pkl")
            data[k], classes = o["df"], o["classes"]
        pc, ben = [f"p_{c}" for c in classes], classes.index("benign")
        for mode in ("strict", "approx"):
            e = score_attacks(data, pc, ben, ev, mode == "approx", P)
            b = benign_load(data, pc, ben, mode == "approx", P)
            h, plug = e[e.hit == 1], e.device.str.startswith("plug")
            lo, hi = boot(e, "hit")
            rows.append({"min": n, "mode": mode, "fa_30min": b["alarm"], "fa_h": 2 * b["alarm"], "fa_h_up": 2 * poisson_upper(b["alarm"]),
                         "ring_30min": b["ring"], "ring_h_up": 2 * poisson_upper(b["ring"]), "caution_h": 2 * b["caution"],
                         "detect": e.hit.mean(), "lo": lo, "hi": hi, "non_plug": e[~plug].hit.mean(), "plug": e[plug].hit.mean(),
                         "ring": e.ring.mean(), "type_acc": (h.pred == h.type).mean(),
                         **{f"d_{c}": e[e.type == c].hit.mean() for c in sorted(e.type.unique())}})
            if mode == "approx":
                devs[n] = b["by"]
                e.drop(columns=["role", "zone"]).to_csv(OUT / f"events_{n}min.csv.gz", index=False)
        print(n, "완료", flush=True)
    res, d = pd.DataFrame(rows), pd.DataFrame(devs)
    res.to_csv(OUT / "summary.csv", index=False)
    d.to_csv(OUT / "false_by_device.csv")
    pd.set_option("display.width", 250)
    print(res.round(3).T.to_string())
    print("장비별 오경보 (뒤 30분, approx)\n", d[d.sum(axis=1) > 0].sort_values(0, ascending=False).to_string())


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--train", action="store_true")
    ap.add_argument("--eval", action="store_true")
    ap.add_argument("--ks", type=int, nargs="+", default=list(KS))
    ap.add_argument("--n", type=int, default=100)
    a = ap.parse_args()
    if a.train:
        train(a.ks)
    if a.eval:
        evaluate(a.n)
