"""실시간 시연(live_server.py)에 쓸 모델 20개와 흘려 보낼 트래픽을 만든다.

시연 구간(FOLD)의 정상 12분과 공격 기록은 학습에서 뺀다. 학습 방법은 scenario_cv.py의 같은 fold와 똑같고,
저장된 교차 예측값과 다시 비교해 같은 모델인지 확인한다.
  단, web·bruteforce는 실행이 적어 같은 실행의 다른 시점이 학습에 있다(낙관적일 수 있음).
FOLD는 탐지 결과가 아니라 (장비, 공격 종류) 조합이 가장 많은 구간으로 정했다.

    python src/live_prepare.py      # 원본 CSV와 artifacts/scenario/cv 필요
산출물: artifacts/live/{binary,multi}_{k}s.joblib, artifacts/live/feed.joblib
"""
from __future__ import annotations

import gc
import sys
import time
from pathlib import Path

import joblib
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import modeling  # noqa: E402
from modeling import fit_es, lgbm  # noqa: E402
from preprocess import ROOT, is_zero_row, make_features  # noqa: E402
from scenario_cv import N_FOLDS, OUT as CV, load, time_fold  # noqa: E402
from scenario_data import SEED, clean  # noqa: E402

FOLD = 1
LIVE = ROOT / "artifacts" / "live"


def main() -> None:
    LIVE.mkdir(parents=True, exist_ok=True)
    meta, feed = joblib.load(CV / "meta.pkl"), {"fold": FOLD, "rows": {}}
    for k in range(1, 11):
        t = time.time()
        df, feats = load(k)
        df["sec"] = ((df.timestamp_start - df.label_full.map(meta["t0"])) / 1e9).round().astype(int)
        df["fold"] = df.label_full.map(meta["fold"]).fillna(-1).astype(int)
        for lf in [x for x in meta["t0"] if x not in meta["fold"]]:
            m = (df.label_full == lf).values
            df.loc[m, "fold"] = time_fold(df.loc[m, "sec"].values, k, meta["total"][lf])
        classes = sorted(df.label2.unique())
        if k == 1:  # 화면에서 비교할 장비별 평소 범위 (시연 구간을 뺀 정상 트래픽의 1, 50, 99%)
            ben = df[(df.label1 == "benign") & ~df.fold.isin([FOLD, -1])]
            ben = ben[~is_zero_row(ben[feats])]
            feed["normal"] = {d: np.percentile(g[feats].values.astype(float), [1, 50, 99], axis=0) for d, g in ben.groupby("device_name")}
        es_f = (FOLD + 1) % N_FOLDS
        fit, es = clean(df[~df.fold.isin([FOLD, es_f, -1])], feats), clean(df[df.fold == es_f], feats)
        test = df[df.fold == FOLD].reset_index(drop=True)
        del df
        gc.collect()
        assert sorted(fit.label2.unique()) == classes
        Xf, Xe = make_features(fit, feats), make_features(es, feats)
        names = list(Xf.columns)
        cid = {c: i for i, c in enumerate(classes)}
        b = fit_es(lgbm("binary", SEED, **modeling.BINARY_PARAMS), Xf, (fit.label1 != "benign").astype(int).values,
                   Xe, (es.label1 != "benign").astype(int).values)
        m = fit_es(lgbm("multiclass", SEED, **modeling.MULTI_PARAMS), Xf, fit.label2.map(cid).values, Xe, es.label2.map(cid).values)
        joblib.dump({"model": b, "features": names}, LIVE / f"binary_{k}s.joblib", compress=3)
        joblib.dump({"model": m, "features": names, "classes": classes}, LIVE / f"multi_{k}s.joblib", compress=3)

        # 저장된 교차 예측값과 비교
        zero = is_zero_row(test[feats])
        old = joblib.load(CV / f"{k}s.pkl")["df"]
        old = old[old.fold == FOLD].reset_index(drop=True)
        assert (old[["label_full", "device_name", "sec"]].values == test[["label_full", "device_name", "sec"]].values).all()
        Xt = make_features(test[~zero], feats)
        d1 = np.abs(b.predict_proba(Xt)[:, 1] - old.p_attack[~zero].values).max()
        d2 = np.abs(m.predict_proba(Xt) - old.loc[~zero, [f"p_{c}" for c in classes]].values).max()
        print(f"k={k} fit={len(fit)} feed={len(test)} 저장값과 최대 차이 binary {d1:.2e} multi {d2:.2e} {time.time() - t:.0f}s", flush=True)

        keep = test[["device_name", "label_full", "label2", "label4", "sec"]].copy()
        for c in ("device_name", "label_full", "label2", "label4"):
            keep[c] = keep[c].astype("category")
        feed["rows"][k] = {"info": keep, "zero": zero, "X": test[feats].values.astype(np.float32)}
        feed["feats"], feed["classes"] = feats, classes
        del fit, es, Xf, Xe, Xt, test, old
        gc.collect()
    joblib.dump(feed, LIVE / "feed.joblib", compress=3)
    print("완료", f"{sum(p.stat().st_size for p in LIVE.iterdir()) / 1e6:.0f}MB")


if __name__ == "__main__":
    main()
