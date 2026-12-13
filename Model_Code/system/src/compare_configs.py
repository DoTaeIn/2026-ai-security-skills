"""경보 구성 비교 (scenario_cv.py의 교차 예측 사용).

각 fold에서 정상 약 12분 위에 장비당 10~20회, 1~10초 공격을 넣는다. 구성별 기준값은 나머지 4개 fold에서
"오경보 ≤ 예산"을 지키며 탐지율이 가장 높은 값으로 고르고, 남겨 둔 fold에서만 평가한다(nested CV).

구성
  A_1s          binary_1s                              (현재 시뮬레이터 방식)
  B_hier        binary_1s + multi_1s 계층형 (PLAN §4: 재확인·CAUTION)
  C_fused       binary_1s와 multi_1s 확률의 로짓 평균
  D_fused_ctx   C + 최근 5초 평균 로짓
  E_long_*      C + 긴 윈도우(3/5/10초)의 로짓 평균이 기준 이상이면 추가 발령

긴 윈도우의 한계: CSV에는 정상과 공격이 섞인 윈도우가 없으므로, 공격 구간에 완전히 들어가는 윈도우만 쓴다.
공격 시작점을 15초 격자에 맞춰 길이 D >= k인 공격이면 첫 k초 윈도우가 대체로 존재하게 한다.

    python src/compare_configs.py
"""
from __future__ import annotations

import itertools
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from alerting import QUIET  # noqa: E402
from scenario_cv import N_FOLDS, OUT  # noqa: E402
from simulate_factory import MIN_GAP  # noqa: E402

KS = (1, 3, 5, 10)
SEEDS = 10
BUDGETS = (5, 10, 20, 40)  # 시간당 오경보 허용치
P_GRID = np.array([.3, .5, .6, .7, .8, .9, .95, .98, .99, .995, .999])


def logit(p):
    p = np.clip(p, 1e-5, 1 - 1e-5)
    return np.log(p / (1 - p))


class Fold:
    """한 fold의 정상 배경과 공격 일정. 값은 윈도우가 끝나는 초에 기록한다(그 전에는 알 수 없음)."""

    def __init__(self, data: dict, classes: list[str], f: int):
        pc = [f"p_{c}" for c in classes]
        d = {k: data[k][data[k].fold == f] for k in KS}
        b1 = d[1][d[1].label1 == "benign"]
        self.devices, t0 = sorted(b1.device_name.unique()), b1.sec.min()
        self.T = b1.sec.max() - t0 + 1
        nd, nc = len(self.devices), len(classes)
        di = {x: i for i, x in enumerate(self.devices)}
        self.bg = {}
        for k in KS:
            b = d[k][(d[k].label1 == "benign") & (d[k].sec >= t0)]
            p, pm = np.full((nd, self.T), np.nan, np.float32), np.full((nd, self.T, nc), np.nan, np.float32)
            e = (b.sec - t0 + k - 1).values
            ok = e < self.T
            i = b.device_name.map(di).values[ok]
            p[i, e[ok]], pm[i, e[ok]] = b.p_attack.values[ok], b[pc].values[ok]
            self.bg[k] = (p, pm)
        look = {k: {key: g for key, g in d[k][d[k].label1 != "benign"].groupby(["device_name", "label_full"])} for k in KS}
        runs: dict = {}
        for (dev, lf), g in look[1].items():
            s = np.sort(g.sec.values)
            for c in np.split(s, np.flatnonzero(np.diff(s) != 1) + 1):
                if len(c) >= 10:
                    runs.setdefault(dev, {}).setdefault(g.label2.iloc[0], []).append((lf, c[0], c[-1] + 1))
        arr = {(k, key): (g.sec.values, g.p_attack.values, g[pc].values) for k in KS for key, g in look[k].items()}
        P = {k: [] for k in KS}
        PM = {k: [] for k in KS}
        ev = []
        for seed in range(SEEDS):
            rng = np.random.RandomState(1000 * f + seed)
            p = {k: self.bg[k][0].copy() for k in KS}
            pm = {k: self.bg[k][1].copy() for k in KS}
            for i, dev in enumerate(self.devices):
                types = sorted(runs.get(dev, {}))
                if not types:
                    continue
                n = rng.randint(10, 21)
                dur = rng.permutation(np.r_[np.arange(1, 11), rng.randint(1, 11, n - 10)])
                slack = self.T - dur.sum() - MIN_GAP * (n + 1)
                extra, t = np.diff(np.r_[0, np.sort(rng.randint(0, slack + 1, n))]), 0
                for D, x in zip(dur, extra):
                    t += MIN_GAP + x
                    c = types[rng.randint(len(types))]
                    lf, lo, hi = runs[dev][c][rng.randint(len(runs[dev][c]))]
                    cand = np.arange(-(-lo // 15) * 15, hi - D + 1, 15)
                    if not len(cand):
                        cand = np.arange(lo, hi - D + 1)
                    o, row = int(rng.choice(cand)), {"pure1": 0}
                    for k in KS:
                        p[k][i, t:t + D + k - 1], pm[k][i, t:t + D + k - 1] = np.nan, np.nan
                        a = arr.get((k, (dev, lf)))
                        if a is None:
                            continue
                        m = (a[0] >= o) & (a[0] + k <= o + D)
                        e = t + a[0][m] - o + k - 1
                        p[k][i, e], pm[k][i, e] = a[1][m], a[2][m]
                        row[f"pure{k}"] = int(np.isfinite(a[1][m]).sum())
                    ev.append({"fold": f, "row": seed * nd + i, "device": dev, "start": t, "dur": int(D), "type": c, **row})
                    t += D
            for k in KS:
                P[k].append(p[k])
                PM[k].append(pm[k])
        self.sim = {k: (np.concatenate(P[k]), np.concatenate(PM[k])) for k in KS}
        self.ev = pd.DataFrame(ev)


def signals(arrs: dict, ben: int) -> dict:
    """발령에 쓰는 초 단위 신호. NaN(무트래픽·해당 윈도우 없음)은 -inf."""
    out = {}
    for k in KS:
        p, pm = arrs[k]
        q = (logit(p) - logit(pm[:, :, ben])) / 2
        out[f"q{k}"] = np.nan_to_num(q, nan=-np.inf, neginf=-np.inf)
    p, pm = arrs[1]
    out["p"] = np.nan_to_num(p, nan=-1.0)
    out["ben"] = np.nan_to_num(pm[:, :, ben], nan=1.0)
    out["top"] = np.nan_to_num(np.delete(pm, ben, axis=2).max(2), nan=0.0)
    q = (logit(p) - logit(pm[:, :, ben])) / 2
    fin, v = np.isfinite(q), np.nan_to_num(q, nan=0.0)
    n, s = fin.astype(int), v.copy()
    for j in range(1, 5):
        n[:, j:] += fin[:, :-j]
        s[:, j:] += v[:, :-j]
    out["ctx"] = np.where(fin & (n >= 3), s / np.maximum(n, 1), -np.inf)  # 최근 5초 중 트래픽 있는 3초 이상
    return out


def two_of_three(s: np.ndarray) -> np.ndarray:
    c = s.astype(np.int8)
    c[:, 1:] += s[:, :-1]
    c[:, 2:] += s[:, :-2]
    return s & (c >= 2)


def policies() -> dict[str, list]:
    L = logit(P_GRID)
    pairs = [(h, m) for h, m in itertools.product(L, L) if m <= h]
    coarse = logit(np.array([.7, .9, .98, .995, .999]))
    cp = [(h, m) for h, m in itertools.product(coarse, coarse) if m <= h]
    inf = np.inf
    longs = [inf, *coarse]
    return {
        "A_1s": [("A", h, m) for h, m in itertools.product(P_GRID, P_GRID) if m <= h],
        "B_hier": [("B", atk, low, strong, cau) for atk, low, strong, cau in itertools.product(
            (.45, .6, .7, .8, .9, .95, .99), (.15, .3), (.8, .9, .95, .99), (True, False)) if low < atk],
        "C_fused": [("E", h, m, inf, inf, inf, inf) for h, m in pairs],
        "D_fused_ctx": [("E", h, m, c, inf, inf, inf) for (h, m), c in itertools.product(cp, longs)],
        "E_long_3": [("E", h, m, inf, a, inf, inf) for (h, m), a in itertools.product(cp, longs)],
        "E_long_3_5": [("E", h, m, inf, a, b, inf) for (h, m), a, b in itertools.product(cp, longs, longs)],
        "E_long_3_5_10": [("E", h, m, inf, a, b, c) for (h, m), a, b, c in
                          itertools.product(cp, longs[::2], longs[::2], longs[::2])],
    }


def fire(s: dict, pol: tuple) -> np.ndarray:
    if pol[0] == "A":
        return (s["p"] >= pol[1]) | two_of_three(s["p"] >= pol[2])
    if pol[0] == "B":
        _, atk, low, strong, cau = pol
        gray = (s["p"] >= low) & (s["p"] < atk) & (s["ben"] < .6)
        t = (s["p"] >= atk) | (gray & (s["top"] >= strong))
        return t | (two_of_three(gray | t) if cau else False)
    _, h, m, c, a3, a5, a10 = pol
    t = (s["q1"] >= h) | two_of_three(s["q1"] >= m)
    for key, th in (("ctx", c), ("q3", a3), ("q5", a5), ("q10", a10)):
        if np.isfinite(th):
            t = t | (s[key] >= th)
    return t


def n_incidents(t: np.ndarray) -> int:
    r, c = np.nonzero(t)
    return 0 if not len(r) else int(1 + ((np.diff(r) != 0) | (np.diff(c) > QUIET)).sum())


def hits(t: np.ndarray, ev: pd.DataFrame) -> np.ndarray:
    cs = np.pad(np.cumsum(t, axis=1, dtype=np.int32), ((0, 0), (1, 0)))
    r, a = ev.row.values, ev.start.values
    return cs[r, a + ev.dur.values] - cs[r, a] > 0


def type_preds(F: Fold, s: dict, t: np.ndarray, ev: pd.DataFrame, classes: list[str], ben: int) -> dict[str, list]:
    """발령된 공격의 종류 판정. first=첫 경보 시점, sum=공격 중 1초 확률 합, log=로그확률 합, long=긴 윈도우까지 로그확률 합."""
    atk = [i for i in range(len(classes)) if i != ben]
    out = {"first": [], "sum": [], "log": [], "long": []}
    lp = {k: np.log(np.clip(F.sim[k][1][:, :, atk], 1e-4, 1)) for k in KS}
    for r, a, D in zip(ev.row.values, ev.start.values, ev.dur.values):
        sl = slice(a, a + D)
        j = a + int(np.argmax(t[r, sl]))
        seen = slice(max(a, j - 9), j + 1)
        first = np.nansum(lp[1][r, seen], 0)
        if not first.any():
            first = sum(np.nansum(lp[k][r, seen], 0) for k in KS)
        one = np.nansum(lp[1][r, sl], 0)
        allk = one + sum(np.nansum(lp[k][r, sl], 0) * k for k in KS[1:])
        pr = np.nansum(F.sim[1][1][r, sl][:, atk], 0)
        for key, v in (("first", first), ("sum", pr), ("log", one), ("long", allk)):
            out[key].append(classes[atk[int(np.argmax(v))]])
    return out


def main() -> None:
    loaded = {k: joblib.load(OUT / f"{k}s.pkl") for k in KS}
    classes = loaded[1]["classes"]
    assert all(loaded[k]["classes"] == classes for k in KS)
    ben = classes.index("benign")
    data = {k: loaded[k]["df"] for k in KS}
    folds = [Fold(data, classes, f) for f in range(N_FOLDS)]
    sb, ss = [signals(F.bg, ben) for F in folds], [signals(F.sim, ben) for F in folds]
    hours = np.array([F.T / 3600 for F in folds])
    ev_all = pd.concat([F.ev for F in folds])
    print("attacks", len(ev_all), "benign minutes", round(hours.sum() * 60, 1), "devices/fold with attacks",
          [F.ev.device.nunique() for F in folds])
    print("pure window 보유율 (D>=k):", {k: round((ev_all[ev_all.dur >= k][f"pure{k}"] > 0).mean(), 3) for k in KS})

    rows, evs, chosen, curve = [], [], [], []
    for name, pols in policies().items():
        fa, det = np.zeros((len(pols), N_FOLDS)), np.zeros((len(pols), N_FOLDS))
        for j, pol in enumerate(pols):
            for f, F in enumerate(folds):
                fa[j, f] = n_incidents(fire(sb[f], pol))
                det[j, f] = hits(fire(ss[f], pol), F.ev).mean()
        for B in BUDGETS:
            fold_fa, parts = [], []
            for f, F in enumerate(folds):
                tr = [x for x in range(N_FOLDS) if x != f]
                rate, d = fa[:, tr].sum(1) / hours[tr].sum(), det[:, tr].mean(1)
                ok = rate <= B
                if not ok.any():
                    ok = rate == rate.min()
                best = max(np.flatnonzero(ok), key=lambda j: (round(d[j], 4), -rate[j]))
                t = fire(ss[f], pols[best])
                e = F.ev.assign(config=name, budget=B, detected=hits(t, F.ev))
                cs = e[e.detected].copy()
                cs["delay"] = [int(np.argmax(t[r, a:a + D])) + 1 for r, a, D in zip(cs.row, cs.start, cs.dur)]
                if B == 10:
                    for key, v in type_preds(F, ss[f], t, cs, classes, ben).items():
                        cs[f"type_{key}"] = v
                parts.append(e.join(cs[[c for c in cs.columns if c not in e.columns]]))
                fold_fa.append(fa[best, f])
                chosen.append({"config": name, "budget": B, "fold": f, "policy": pols[best], "fa": fa[best, f],
                               "detect": det[best, f]})
            e = pd.concat(parts)
            plug = e.device.str.startswith("plug")
            d = e[e.detected]
            rows.append({"config": name, "budget": B, "fa_per_hour": sum(fold_fa) / hours.sum(),
                         "fa_folds": "/".join(str(int(x)) for x in fold_fa), "detect": e.detected.mean(),
                         "non_plug": e[~plug].detected.mean(), "plug": e[plug].detected.mean(),
                         "d1": e[e.dur == 1].detected.mean(), "d2_4": e[e.dur.between(2, 4)].detected.mean(),
                         "d5_10": e[e.dur >= 5].detected.mean(), "within_1s": (e.delay <= 1).mean(),
                         "within_3s": (e.delay <= 3).mean(), "delay_p95": d.delay.quantile(.95)})
            if B == 10:
                evs.append(e)
    res = pd.DataFrame(rows)
    res.to_csv(OUT / "compare_configs.csv", index=False)
    pd.DataFrame(chosen).to_csv(OUT / "chosen_policies.csv", index=False)
    ev = pd.concat(evs)
    ev.to_csv(OUT / "events_budget10.csv.gz", index=False)
    pd.set_option("display.width", 250)
    pd.set_option("display.max_columns", 30)
    print(res.round(3).to_string(index=False))
    d = ev[ev.detected]
    print("\n종류 정확도 (예산 10/h)")
    print(pd.DataFrame({k: (d[f"type_{k}"] == d.type).groupby(d.config).mean() for k in ("first", "sum", "log", "long")}).round(3).to_string())
    c = d[d.config == "C_fused"]
    print(pd.DataFrame({k: (c[f"type_{k}"] == c.type).groupby(c.type).mean() for k in ("first", "sum", "log", "long")}).round(3).to_string())
    print("\n종류별 탐지율 (예산 10/h)")
    print(ev.pivot_table(index="type", columns="config", values="detected").round(3).to_string())


if __name__ == "__main__":
    main()
