"""소리 알림 기준 확률(RING_PROB) 탐색.

  1) 기준 확률별로 정상 1시간의 오경보 사건 수와 공격 1회가 알림까지 가는 비율
  2) nested CV: 4개 fold에서 "오경보 0건인 가장 낮은 기준"을 고르고 남은 fold에서 평가
  3) 정상 확률의 꼬리를 지수분포(로짓 척도)로 맞춰 관측되지 않은 드문 오경보의 빈도를 추정 (참고용)

    python src/ring_sweep.py
산출물: artifacts/scenario/cv/ring_sweep.csv
"""
from __future__ import annotations

import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from alert_load import poisson_upper  # noqa: E402
from alerting import group  # noqa: E402
from compare_configs import KS, Fold, logit  # noqa: E402
from scenario_cv import N_FOLDS, OUT  # noqa: E402

GRID = np.array([.90, .95, .97, .98, .985, .99, .993, .995, .997, .998, .999, .9993, .9995, .9997, .9999])
TAIL_FROM = (.1, .2, .3, .5)


def main() -> None:
    L = {k: joblib.load(OUT / f"{k}s.pkl") for k in KS}
    ben, atk, hours = [], [], []
    for f in range(N_FOLDS):
        F = Fold({k: L[k]["df"] for k in KS}, L[1]["classes"], f)
        hours.append(F.T / 3600)
        p = F.bg[1][0]
        for u in (*GRID, *TAIL_FROM):
            for i, dev in enumerate(F.devices):
                for g in group(np.flatnonzero(np.nan_to_num(p[i]) >= u)):
                    ben.append({"fold": f, "u": u, "device": dev, "max": float(p[i][g].max())})
        P = np.nan_to_num(F.sim[1][0])
        atk.append(F.ev.assign(max=[P[r, a:a + D].max() for r, a, D in zip(F.ev.row, F.ev.start, F.ev.dur)]))
    ben, atk, hours = pd.DataFrame(ben), pd.concat(atk), np.array(hours)
    H, plug = hours.sum(), atk.device.str.startswith("plug")
    tail = {}
    for u in TAIL_FROM:
        m = logit(ben[ben.u == u]["max"].values) - logit(np.array([u]))[0]
        tail[u] = (len(m) / H, m.mean())
    rows, fa = [], np.zeros((len(GRID), N_FOLDS))
    det = np.zeros_like(fa)
    for j, t in enumerate(GRID):
        hit, b = atk["max"] >= t, ben[ben.u == t]
        fa[j] = [(b.fold == f).sum() for f in range(N_FOLDS)]
        det[j] = [hit[atk.fold == f].mean() for f in range(N_FOLDS)]
        est = [r * np.exp(-(logit(np.array([t]))[0] - logit(np.array([u]))[0]) / s) for u, (r, s) in tail.items()]
        rows.append({"p": t, "false_n": len(b), "upper95_h": poisson_upper(len(b)) / H, "tail_per_day_min": 24 * min(est),
                     "tail_per_day_max": 24 * max(est), "attack": hit.mean(), "non_plug": hit[~plug].mean(),
                     "plug": hit[plug].mean(), "mitm": hit[atk.type == "mitm"].mean(), "web": hit[atk.type == "web"].mean(),
                     "recon": hit[atk.type == "recon"].mean()})
    res = pd.DataFrame(rows)
    res.to_csv(OUT / "ring_sweep.csv", index=False)
    pd.set_option("display.width", 220)
    print(res.round(4).to_string(index=False))
    print("tail fit (시간당 빈도, 로짓 평균 초과):", {u: (round(r, 1), round(s, 2)) for u, (r, s) in tail.items()})
    print("정상 최고 확률:", ben[ben.u == .9].sort_values("max", ascending=False).drop(columns="u").head(8).round(5).to_string(index=False))
    for extra in (0, 1):  # 고른 기준 그대로 / 한 칸 더 엄격하게
        picks, n, d = [], 0, 0.0
        for f in range(N_FOLDS):
            tr = [x for x in range(N_FOLDS) if x != f]
            j = min(int(np.flatnonzero(fa[:, tr].sum(1) == 0)[0]) + extra, len(GRID) - 1)
            picks.append((float(GRID[j]), int(fa[j, f])))
            n, d = n + fa[j, f], d + det[j, f] * (atk.fold == f).sum()
        print(f"nested(+{extra}): (기준, 남은 fold 오경보)={picks} 합계={int(n)} 탐지={d / len(atk):.4f}")


if __name__ == "__main__":
    main()
