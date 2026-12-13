"""단계별 계층형 판정: k = 1, 2, ..., 10초 단계마다 공격 / 의심 / 정상으로 나눈다 (모델 20개).

초 s에 시작한 판정이 k단계에 도달하면 [s, s+k)의 트래픽을 본다.
  binary_k >= atk                                  → 공격
  low <= binary_k < atk → multi_k 재확인
       정상 확률 >= SAFE                            → 정상 (종료)
       최고 공격 확률 >= strong                     → 공격
       그 외                                        → 의심: 1초 더 모아 k+1단계로
  binary_k < low                                   → 정상 (종료)
공격이면 그 단계의 multi_k로 종류를 정하고, 그 단계의 확률이 RING_PROB 이상이면 소리로 알린다.
10단계까지 의심이면 CAUTION(관찰 목록)으로 남긴다. 무트래픽인 초에서는 시작하지 않는다.

atk는 1단계(atk1)와 2~10단계(atkk)를 따로 둔다. 값이 없는 윈도우(strict에서 없는 시작 시각, 정상·공격 경계)는
판정하지 않고 다음 단계로 넘긴다.

    python src/staged.py     # 교차 검증 비교 → artifacts/scenario/policy_staged.json
"""
from __future__ import annotations

import itertools
import json
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from alerting import QUIET, RING_PROB  # noqa: E402
from compare_configs import hits, n_incidents, two_of_three  # noqa: E402
from cumulative import KS, Fold  # noqa: E402
from scenario_cv import N_FOLDS, OUT  # noqa: E402

SAFE = 0.60
BUDGET = 10  # 정상 1시간에 허용하는 경보(소리 + 목록) 수
POLICY = OUT.parent / "policy_staged.json"


def prepare(Q: dict, ben: int) -> dict:
    """단계마다 쓰는 binary 확률, multi의 정상 확률, multi의 최고 공격 확률."""
    return {k: (q, m[:, :, ben], np.delete(m, ben, axis=2).max(2)) for k, (q, m) in Q.items()}


def run(S: dict, atk1: float, atkk: float, low: float, strong: float, kmax: int = 10, detail: bool = False):
    """반환: alarm[장비, 초] (경보가 뜨는 초), caution[장비, 시작 초], best[장비, 초] (경보 확률), stage[장비, 초]."""
    shape = S[1][0].shape
    alarm, best, stage = np.zeros(shape, bool), np.zeros(shape, np.float32), np.zeros(shape, np.int8)
    alive = np.isfinite(S[1][0])
    for k in range(1, kmax + 1):
        q, ben, top = S[k]
        atk = atk1 if k == 1 else atkk
        gray = (q >= low) & (q < atk)
        hit = alive & ((q >= atk) | (gray & (ben < SAFE) & (top >= strong)))
        done = hit | (q < low) | (gray & (ben >= SAFE))
        end = np.zeros(shape, bool)
        end[:, k - 1:] = hit[:, :shape[1] - k + 1]
        if detail:
            v = np.zeros(shape, np.float32)
            v[:, k - 1:] = np.where(hit, q, 0)[:, :shape[1] - k + 1]
            better = end & (v > best)
            best[better], stage[better] = v[better], k
        alarm |= end
        alive = alive & ~done
    return alarm, alive, best, stage


def dilate(a: np.ndarray, n: int) -> np.ndarray:
    c = np.pad(np.cumsum(a, axis=1, dtype=np.int32), ((0, 0), (1, 0)))
    t = np.arange(a.shape[1])
    return c[:, np.minimum(t + n + 1, a.shape[1])] - c[:, np.maximum(t - n, 0)] > 0


def grid(kmax: int) -> list[dict]:
    return [dict(atk1=a, atkk=b, low=l, strong=s, kmax=kmax) for a, b, l, s in itertools.product(
        (.9, .95), (.9, .95, .99, .995, .998) if kmax > 1 else (.9,), (.05, .15, .3), (.95, .99, 2.0))]


def best_of(pols, fa, det, hours, tr):
    rate, d = fa[:, tr].sum(1) / hours[tr].sum(), det[:, tr].mean(1)
    ok = np.flatnonzero(rate <= BUDGET)
    ok = ok if len(ok) else np.flatnonzero(rate == rate.min())
    return max(ok, key=lambda j: (round(d[j], 4), -rate[j]))


def main() -> None:
    L = {k: joblib.load(OUT / f"{k}s.pkl") for k in KS}
    classes = L[1]["classes"]
    ben = classes.index("benign")
    atk_names = np.array([c for c in classes if c != "benign"])
    data = {k: L[k]["df"] for k in KS}
    rows, stages, final = [], [], {}
    for mode in ("strict", "approx"):
        folds = [Fold(data, classes, f, mode == "approx") for f in range(N_FOLDS)]
        hours = np.array([F.T / 3600 for F in folds])
        SB, SS = [prepare(F.bg, ben) for F in folds], [prepare(F.sim, ben) for F in folds]
        # 기준선: 현재 단순 규칙 (§15.2c에서 확정한 0.90 / 0.60)
        def simple(S):
            p = np.nan_to_num(S[1][0], nan=-1.0)
            return (p >= .9) | two_of_three(p >= .6)
        e = pd.concat([F.ev.assign(hit=hits(simple(s), F.ev)) for F, s in zip(folds, SS)])
        plug = e.device.str.startswith("plug")
        rows.append({"mode": mode, "config": "단순 규칙(고정 기준)", "alarm_h": sum(n_incidents(simple(s)) for s in SB) / hours.sum(),
                     "detect": e.hit.mean(), "non_plug": e[~plug].hit.mean(), "plug": e[plug].hit.mean()})
        for name, kmax in (("계층형 1초만", 1), ("단계별 계층형 1~10초", 10)):
            pols = grid(kmax)
            fa = np.array([[n_incidents(run(s, **p)[0]) for s in SB] for p in pols])
            det = np.array([[hits(run(s, **p)[0], F.ev).mean() for F, s in zip(folds, SS)] for p in pols])
            parts, n_al, n_ring, n_ring_long, n_cau = [], 0, 0, 0, 0
            for f, F in enumerate(folds):
                P = pols[best_of(pols, fa, det, hours, [x for x in range(N_FOLDS) if x != f])]
                a, c, b, st = run(SB[f], **P, detail=True)
                n_al += n_incidents(a)
                n_ring += n_incidents(b >= RING_PROB)
                n_ring_long += n_incidents((b >= RING_PROB) & (st > 1))
                n_cau += n_incidents(c & ~dilate(a, QUIET))
                a, c, b, st = run(SS[f], **P, detail=True)
                ev = F.ev.assign(hit=hits(a, F.ev), ring=hits(b >= RING_PROB, F.ev), cau=hits(c, F.ev), stage=0, pred="")
                m = {k: np.delete(F.sim[k][1], ben, axis=2) for k in KS}
                for i, r in zip(np.flatnonzero(ev.hit), ev[ev.hit].itertuples()):
                    t = np.arange(r.start, r.start + r.dur)
                    t = t[a[r.row, t]]
                    k = st[r.row, t]
                    v = sum(np.nan_to_num(m[kk][r.row, tt - kk + 1]) for tt, kk in zip(t, k))
                    ev.iat[i, ev.columns.get_loc("stage")] = int(k[0])
                    ev.iat[i, ev.columns.get_loc("pred")] = atk_names[int(np.argmax(v))]
                parts.append(ev.assign(delay=[int(np.argmax(a[r, x:x + D])) + 1 if h else np.nan
                                              for r, x, D, h in zip(ev.row, ev.start, ev.dur, ev.hit)]))
            e = pd.concat(parts)
            plug, h = e.device.str.startswith("plug"), e[e.hit]
            rows.append({"mode": mode, "config": name, "alarm_h": n_al / hours.sum(), "ring_h": n_ring / hours.sum(),
                         "ring_k2_h": n_ring_long / hours.sum(), "caution_h": n_cau / hours.sum(), "detect": e.hit.mean(),
                         "non_plug": e[~plug].hit.mean(), "plug": e[plug].hit.mean(), "ring": e.ring.mean(),
                         "caution_only": (e.cau & ~e.hit).mean(), "type_acc": (h.pred == h.type).mean(),
                         "in_1s": (h.delay <= 1).mean(), "p95": h.delay.quantile(.95)})
            if kmax == 10:
                stages.append(h.stage.value_counts(normalize=True).sort_index().rename(mode))
            final[f"{mode}_{kmax}"] = pols[best_of(pols, fa, det, hours, list(range(N_FOLDS)))]
        del folds, SB, SS
    pd.set_option("display.width", 240)
    pd.set_option("display.max_columns", 30)
    res = pd.DataFrame(rows)
    res.to_csv(OUT / "staged_compare.csv", index=False, encoding="utf-8-sig")
    print(res.round(3).to_string(index=False))
    print("경보가 정해진 단계\n", pd.concat(stages, axis=1).round(4).to_string())
    print("전체 fold로 고른 기준값")
    for k, v in final.items():
        print(k, v)
    POLICY.write_text(json.dumps(final, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
