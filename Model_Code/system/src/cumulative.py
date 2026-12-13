"""누적 계층 알고리즘: 1초 → 2초 → ... → 10초로 트래픽을 쌓아 가며 판단 (모델 20개 사용).

장비마다 매초:
  1단계  p1 >= hi 이면 즉시 경보
  시작   p1 >= low 이면 그 초(s)부터 누적을 시작 (low < 0 이면 무트래픽을 포함해 매초 시작)
  k단계  [s, s+k)의 k초 트래픽을 binary_k로 판정 (k = 2..10)
           pk >= acc 가 need개 단계에서 나오면 경보
           pk <  close 이면 정상으로 보고 누적 종료
           그 사이면 1초 더 모아 다음 단계로
  종류   경보 후 multi_1 ... multi_k의 로그확률을 길이로 가중해 합산, 누적될수록 갱신

공격 길이는 미리 알 필요가 없다. 누적은 의심이 시작된 초부터 하므로 앞쪽에 정상 트래픽이 덜 섞인다.

CSV에는 임의의 초에서 시작하는 k초 윈도우가 없으므로(k초 간격으로만 존재) 두 가지로 평가한다.
  strict : 정확히 그 초에 시작하는 윈도우만 사용              → 긴 단계에 불리
  approx : 같은 실행·같은 장비에서 시작이 가장 가까운 윈도우로 대체 → 긴 단계에 유리
정상·공격 경계에 걸친 윈도우는 두 경우 모두 "값 없음"으로 둔다(실제로는 섞인 트래픽이 들어온다).

    python src/cumulative.py
"""
from __future__ import annotations

import itertools
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from compare_configs import P_GRID, hits, n_incidents, two_of_three  # noqa: E402
from scenario_cv import N_FOLDS, OUT  # noqa: E402
from simulate_factory import MIN_GAP  # noqa: E402

KS = tuple(range(1, 11))
SEEDS = 6
BUDGETS = (5, 10, 20)
ALWAYS = -2.0


class Source:
    """한 (장비, 실행)의 k초 윈도우 조회."""

    def __init__(self, frames: dict, pc: list[str]):
        self.w = {}
        for k, g in frames.items():
            g = g.sort_values("sec")
            self.w[k] = (g.sec.values, g.p_attack.values.astype(np.float32), g[pc].values.astype(np.float32))

    def get(self, k: int, starts: np.ndarray, approx: bool):
        s, p, pm = self.w[k]
        j = np.clip(np.searchsorted(s, starts), 0, len(s) - 1)
        if approx:
            i = np.clip(j - 1, 0, len(s) - 1)
            j = np.where(np.abs(s[i] - starts) <= np.abs(s[j] - starts), i, j)
            ok = np.abs(s[j] - starts) < k
        else:
            ok = s[j] == starts
        return np.where(ok, p[j], np.nan), np.where(ok[:, None], pm[j], np.nan)


def mask_silent(arrs: dict) -> None:
    """[s, s+k)의 모든 초가 무트래픽이면 k초 윈도우도 무트래픽이다. approx가 옆 구간의 트래픽을 빌려오지 않게 한다."""
    live = np.isfinite(arrs[1][0])
    for k in KS[1:]:
        shifted = np.zeros_like(live)
        shifted[:, :-(k - 1)] = np.isfinite(arrs[1][0])[:, k - 1:]
        live = live | shifted
        arrs[k][0][~live], arrs[k][1][~live] = np.nan, np.nan


class Fold:
    """Q[k][r, s] = 초 s에 시작하는 k초 윈도우의 공격 확률. 무트래픽은 값 없음(NaN)."""

    def __init__(self, data: dict, classes: list[str], f: int, approx: bool):
        pc = [f"p_{c}" for c in classes]
        d = {k: data[k][data[k].fold == f] for k in KS}
        grp = {k: dict(list(d[k].groupby(["device_name", "label_full"]))) for k in KS}
        b1 = d[1][d[1].label1 == "benign"]
        blf, t0 = b1.label_full.iloc[0], int(b1.sec.min())
        self.devices, self.T = sorted(b1.device_name.unique()), int(b1.sec.max()) - t0 + 1
        nd, nc, T = len(self.devices), len(classes), self.T
        self.bg = {}
        src = {}
        for key in grp[1]:
            fr = {k: grp[k][key] for k in KS if key in grp[k]}
            src[key] = Source(fr, pc)
        for k in KS:
            q, m = np.full((nd, T), np.nan, np.float32), np.full((nd, T, nc), np.nan, np.float32)
            for i, dev in enumerate(self.devices):
                n = T - k + 1
                q[i, :n], m[i, :n] = src[(dev, blf)].get(k, t0 + np.arange(n), approx)
            self.bg[k] = (q, m)
        runs: dict = {}
        for (dev, lf), g in grp[1].items():
            if lf == blf:
                continue
            s = np.sort(g.sec.values)
            for c in np.split(s, np.flatnonzero(np.diff(s) != 1) + 1):
                if len(c) >= 10:
                    runs.setdefault(dev, {}).setdefault(g.label2.iloc[0], []).append((lf, c[0], c[-1] + 1))
        Q, M, ev = {k: [] for k in KS}, {k: [] for k in KS}, []
        for seed in range(SEEDS):
            rng = np.random.RandomState(1000 * f + seed)
            q, m = {k: self.bg[k][0].copy() for k in KS}, {k: self.bg[k][1].copy() for k in KS}
            for i, dev in enumerate(self.devices):
                types = sorted(runs.get(dev, {}))
                if not types:
                    continue
                n = rng.randint(10, 21)
                dur = rng.permutation(np.r_[np.arange(1, 11), rng.randint(1, 11, n - 10)])
                slack = T - dur.sum() - MIN_GAP * (n + 1)
                extra, t = np.diff(np.r_[0, np.sort(rng.randint(0, slack + 1, n))]), 0
                for D, x in zip(dur, extra):
                    t += MIN_GAP + x
                    c = types[rng.randint(len(types))]
                    lf, lo, hi = runs[dev][c][rng.randint(len(runs[dev][c]))]
                    o = rng.randint(lo, hi - D + 1)
                    S = src[(dev, lf)]
                    for k in KS:
                        a = max(t - k + 1, 0)
                        q[k][i, a:t + D], m[k][i, a:t + D] = np.nan, np.nan  # 공격과 조금이라도 겹치는 윈도우
                        if k <= D and k in S.w:
                            v, w = S.get(k, o + np.arange(D - k + 1), approx)
                            q[k][i, t:t + D - k + 1], m[k][i, t:t + D - k + 1] = v, w
                    ev.append({"fold": f, "row": seed * nd + i, "device": dev, "start": t, "dur": int(D), "type": c})
                    t += D
            for k in KS:
                Q[k].append(q[k])
                M[k].append(m[k])
        self.sim = {k: (np.concatenate(Q[k]), np.concatenate(M[k])) for k in KS}
        self.ev = pd.DataFrame(ev)
        mask_silent(self.bg)
        mask_silent(self.sim)


def fire_single(Q: dict, hi: float, mid: float, **_) -> np.ndarray:
    p = np.nan_to_num(Q[1][0], nan=-1.0)
    return (p >= hi) | two_of_three(p >= mid)


def fire_cumulative(Q: dict, hi: float, low: float, acc: float, close: float, need: int, level=None) -> np.ndarray:
    """경보가 뜨는 초(윈도우의 마지막 초)를 True로 반환. level을 주면 (행, 초)별 최초 경보 단계를 기록."""
    p = np.nan_to_num(Q[1][0], nan=-1.0)
    out = p >= hi
    if level is not None:
        level[out] = 1
    alive = p >= low if low >= 0 else np.ones_like(out)
    votes = (p >= acc).astype(np.int8)
    for k in KS[1:]:
        q = Q[k][0]
        votes += q >= acc  # NaN은 False
        ok = alive & (q >= acc) & (votes >= need)
        shifted = np.zeros_like(out)
        shifted[:, k - 1:] = ok[:, :-(k - 1)]
        if level is not None:
            level[shifted & ~out] = k
        out |= shifted
        alive = alive & ~(q < close)
    return out


def policies() -> dict[str, list]:
    cum = [dict(hi=h, low=l, acc=a, close=c, need=n) for h, l, a, c, n in itertools.product(
        (.9, .95, .98, .99), (ALWAYS, .02, .05, .15, .3), (.5, .7, .9, .95, .98, .99, .995), (0., .3), (1, 2, 3))]
    return {"현재 (1초 2개)": [dict(hi=h, mid=m) for h, m in itertools.product(P_GRID, P_GRID) if m <= h],
            "누적 계층 (20개)": cum}


def fire(Q, pol, level=None):
    return fire_cumulative(Q, level=level, **pol) if "low" in pol else fire_single(Q, **pol)


def type_preds(F: Fold, t: np.ndarray, ev: pd.DataFrame, classes: list[str]) -> pd.DataFrame:
    """first: 첫 경보까지의 1초 결과, one: 공격 중 1초 결과 전체, cum: 1~10초 누적 결과 전체."""
    atk = [i for i, c in enumerate(classes) if c != "benign"]
    names = np.array([classes[i] for i in atk])
    lp = {k: np.log(np.clip(F.sim[k][1][:, :, atk], 1e-4, 1)) for k in KS}
    rows = []
    for r, a, D in zip(ev.row.values, ev.start.values, ev.dur.values):
        j = a + int(np.argmax(t[r, a:a + D]))
        one = np.nansum(lp[1][r, a:a + D], 0)
        seen = np.nansum(lp[1][r, a:j + 1], 0)
        cum = sum(k * np.nan_to_num(lp[k][r, a]) for k in KS if k <= D)  # 공격 시작 초부터 누적
        cum = cum + one
        seen = seen if seen.any() else sum(k * np.nan_to_num(lp[k][r, a]) for k in KS if k <= j - a + 1)
        rows.append([names[np.argmax(v)] if np.any(v) else "?" for v in (seen, one, cum)])
    return pd.DataFrame(rows, columns=["t_first", "t_one", "t_cum"], index=ev.index)


def main() -> None:
    loaded = {k: joblib.load(OUT / f"{k}s.pkl") for k in KS}
    classes = loaded[1]["classes"]
    assert all(loaded[k]["classes"] == classes for k in KS)
    data = {k: loaded[k]["df"] for k in KS}
    rows, chosen, evs = [], [], []
    for mode in ("strict", "approx"):
        folds = [Fold(data, classes, f, mode == "approx") for f in range(N_FOLDS)]
        hours = np.array([F.T / 3600 for F in folds])
        print(mode, "attacks", sum(len(F.ev) for F in folds), flush=True)
        for name, pols in policies().items():
            fa = np.array([[n_incidents(fire(F.bg, p)) for F in folds] for p in pols])
            det = np.array([[hits(fire(F.sim, p), F.ev).mean() for F in folds] for p in pols])
            for B in BUDGETS:
                parts, held = [], []
                for f, F in enumerate(folds):
                    tr = [x for x in range(N_FOLDS) if x != f]
                    rate, d = fa[:, tr].sum(1) / hours[tr].sum(), det[:, tr].mean(1)
                    ok = np.flatnonzero(rate <= B)
                    ok = ok if len(ok) else np.flatnonzero(rate == rate.min())
                    best = max(ok, key=lambda j: (round(d[j], 4), -rate[j]))
                    lv = np.zeros(F.sim[1][0].shape, np.int8)
                    t = fire(F.sim, pols[best], lv if "low" in pols[best] else None)
                    e = F.ev.assign(mode=mode, config=name, budget=B, detected=hits(t, F.ev))
                    x = e[e.detected]
                    j = np.array([a + int(np.argmax(t[r, a:a + D])) for r, a, D in zip(x.row, x.start, x.dur)])
                    add = pd.DataFrame({"delay": j - x.start.values + 1, "level": lv[x.row.values, j]}, index=x.index)
                    if B == 10:
                        add = add.join(type_preds(F, t, x, classes))
                    parts.append(e.join(add))
                    held.append(int(fa[best, f]))
                    chosen.append({"mode": mode, "config": name, "budget": B, "fold": f, **pols[best], "fa": fa[best, f]})
                e = pd.concat(parts)
                plug, x = e.device.str.startswith("plug"), e[e.detected]
                r = {"mode": mode, "config": name, "budget": B, "fa_h": sum(held) / hours.sum(),
                     "fa_folds": "/".join(map(str, held)), "detect": e.detected.mean(), "non_plug": e[~plug].detected.mean(),
                     "plug": e[plug].detected.mean(), "d1": e[e.dur == 1].detected.mean(),
                     "d2_4": e[e.dur.between(2, 4)].detected.mean(), "d5_10": e[e.dur >= 5].detected.mean(),
                     "in_1s": (e.delay <= 1).mean(), "in_3s": (e.delay <= 3).mean()}
                if B == 10:
                    r |= {c: (x[c] == x.type).mean() for c in ("t_first", "t_one", "t_cum")}
                    evs.append(e)
                rows.append(r)
        del folds
    pd.set_option("display.width", 260)
    pd.set_option("display.max_columns", 40)
    res, ev = pd.DataFrame(rows), pd.concat(evs, ignore_index=True)
    res.to_csv(OUT / "cumulative_compare.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(chosen).to_csv(OUT / "cumulative_policies.csv", index=False, encoding="utf-8-sig")
    ev.to_csv(OUT / "cumulative_events.csv.gz", index=False)
    print(res.round(3).to_string(index=False))
    ch = pd.DataFrame(chosen)
    print(ch[ch.budget == 10].to_string(index=False))
    c = ev[ev.config.str.startswith("누적")]
    print("\n최초 경보 단계 (탐지한 공격 중 비율)")
    print(pd.crosstab(c[c.detected]["mode"], c[c.detected].level, normalize="index").round(4).to_string())
    print("\n종류별 탐지율")
    print(ev.pivot_table(index="type", columns=["mode", "config"], values="detected").round(3).to_string())
    x = c[c.detected]
    print("\n종류 정확도 (누적 계층): 1초만 / 누적")
    print(pd.DataFrame({k: (x[k] == x.type).groupby([x["mode"], x.type]).mean() for k in ("t_one", "t_cum")}).unstack(0).round(3).to_string())


if __name__ == "__main__":
    main()
