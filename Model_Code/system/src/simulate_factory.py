"""공장 재생 시뮬레이션: 정상 배경 위에 장비별 1~10초 공격을 여러 번 넣고 사건 단위로 평가.

  - 배경: 38개 장비가 같은 시각에 관측된 실제 정상 윈도우
  - 공격: 같은 장비가 실제로 공격받은 연속 구간 → 장비별로 데이터에 존재하는 종류만 들어간다
  - 장비마다 10~20회(--attacks), 1~10초 길이를 모두 한 번 이상 포함하고 간격은 15초 이상
    (10회 미만이면 길이가 겹치지 않게 뽑고 1~3초와 7~10초를 최소 1회씩 포함)
  - 0행(무트래픽)도 그대로 재생한다

    python src/simulate_factory.py --part dev    # 경보 기준 튜닝
    python src/simulate_factory.py --part eval   # 확정된 기준으로 1회 평가
"""
from __future__ import annotations

import argparse
import itertools
import json
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from alerting import build_incidents, group, triggers  # noqa: E402
from preprocess import ROOT  # noqa: E402

OUT = ROOT / "artifacts" / "scenario"
MIN_GAP = 15  # alerting.QUIET(10초)보다 길어야 서로 다른 공격이 한 사건으로 묶이지 않음
N_SEEDS = {"dev": 20, "eval": 50}
MAX_FA_PER_HOUR = 6.5  # dev 정상 10분에서 허용하는 오경보 1건에 해당


class Pool:
    def __init__(self, df: pd.DataFrame, classes: list[str]):
        self.classes, pc = classes, [f"p_{c}" for c in classes]
        ben = df[df.label1 == "benign"]
        self.devices = sorted(ben.device_name.unique())
        t0, self.T = ben.sec.min(), ben.sec.max() - ben.sec.min() + 1
        self.p = np.full((len(self.devices), self.T), np.nan)
        self.pm = np.full((len(self.devices), self.T, len(classes)), np.nan)
        for i, d in enumerate(self.devices):
            b = ben[ben.device_name == d]
            self.p[i, b.sec - t0], self.pm[i, b.sec - t0] = b.p_attack, b[pc]
        self.runs: dict = {}
        for (dev, cls, lf), g in df[df.label1 != "benign"].groupby(["device_name", "label2", "label_full"]):
            g = g.sort_values("sec")
            for c in np.split(np.arange(len(g)), np.flatnonzero(np.diff(g.sec) != 1) + 1):
                if len(c) >= 10:
                    s = g.iloc[c]
                    self.runs.setdefault(dev, {}).setdefault(cls, []).append(
                        (lf, s.label4.iloc[0], s.holdout.iloc[0], s.p_attack.values, s[pc].values))

    def scenario(self, seed: int, lo: int = 10, hi: int = 20):
        rng = np.random.RandomState(seed)
        p, pm, events = self.p.copy(), self.pm.copy(), []
        for i, dev in enumerate(self.devices):
            types = sorted(self.runs.get(dev, {}))
            if not types:
                continue
            n = rng.randint(lo, hi + 1)
            while True:
                if n >= 10:
                    dur = rng.permutation(np.r_[np.arange(1, 11), rng.randint(1, 11, n - 10)])
                else:
                    dur = rng.choice(np.arange(1, 11), n, replace=False)
                if dur.min() <= 3 and dur.max() >= 7 and dur.sum() + MIN_GAP * (n + 1) <= self.T:
                    break
            slack = self.T - dur.sum() - MIN_GAP * (n + 1)
            extra = np.diff(np.r_[0, np.sort(rng.randint(0, slack + 1, n))])
            t = 0
            for D, e in zip(dur, extra):
                t += MIN_GAP + e
                cls = types[rng.randint(len(types))]
                runs = self.runs[dev][cls]
                lf, l4, hold, rp, rpm = runs[rng.randint(len(runs))]
                o = rng.randint(0, len(rp) - D + 1)
                p[i, t:t + D], pm[i, t:t + D] = rp[o:o + D], rpm[o:o + D]
                events.append({"device": dev, "d": i, "start": t, "dur": int(D), "type": cls, "variant": l4,
                               "holdout": hold, "zero_sec": int(np.isnan(rp[o:o + D]).sum())})
                t += D
        return p, pm, events


def fa_per_hour(pool: Pool, hi: float, mid: float) -> tuple[int, float]:
    """공격이 없는 정상 구간 전체에서 뜬 사건 수."""
    tr = triggers(pool.p, hi, mid)
    n = sum(len(group(np.flatnonzero(r))) for r in tr)
    return n, n * 3600 / pool.T


def detection(scs, hi, mid) -> float:
    hit = tot = 0
    for p, _, ev in scs:
        tr = triggers(p, hi, mid)
        hit += sum(tr[e["d"], e["start"]:e["start"] + e["dur"]].any() for e in ev)
        tot += len(ev)
    return hit / tot


def evaluate(pool: Pool, scs, hi, mid):
    rows, n_false, n_inc, demo = [], [], [], None
    for s, (p, pm, ev) in enumerate(scs):
        inc = build_incidents(p, pm, pool.devices, pool.classes, hi, mid)
        by = {}
        for a in inc:
            a["truth"] = "오경보"
            by.setdefault(a["device"], []).append(a)
        for e in ev:
            end, r = e["start"] + e["dur"], {"seed": s, **e, "detected": False}
            for a in by.get(e["device"], []):
                h = a["_times"][(a["_times"] >= e["start"]) & (a["_times"] < end)]
                if len(h):
                    a["truth"] = e["type"]
                    r.update(detected=True, delay=int(h[0]) - e["start"] + 1, pred=a["type"], pred_first=a["type_first"],
                             risk=a["risk"], tier=a["tier"], type_status=a["type_status"])
                    break
            rows.append(r)
        n_false.append(sum(a["truth"] == "오경보" for a in inc))
        n_inc.append(len(inc))
        demo = demo or (ev, inc)
    return pd.DataFrame(rows), n_false, n_inc, demo


def summary(r: pd.DataFrame, by: str) -> pd.DataFrame:
    g = r.groupby(by)
    det = r[r.detected]
    return pd.DataFrame({"n": g.size(), "detect": g.detected.mean(), "all_zero": (r.zero_sec == r.dur).groupby(r[by]).mean(),
                         "type_acc": (det.pred == det.type).groupby(det[by]).mean(),
                         "delay_mean": det.groupby(by).delay.mean()}).round(3)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--part", choices=("dev", "eval"), required=True)
    ap.add_argument("--attacks", type=int, nargs=2, default=(10, 20), metavar=("MIN", "MAX"), help="장비당 공격 횟수")
    ap.add_argument("--retune", action="store_true", help="dev에서 경보 기준을 다시 정함 (policy.json이 없으면 자동)")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    tag = f"{a.part}_{a.attacks[0]}-{a.attacks[1]}"
    lock = OUT / f"EVAL_LOCK_{a.attacks[0]}-{a.attacks[1]}"
    if a.part == "eval" and lock.exists() and not a.force:
        raise SystemExit("eval은 이미 평가했습니다 (--force로만 재실행)")
    pools = joblib.load(OUT / "pools.pkl")
    pool = Pool(pools[a.part], pools["classes"])
    scs = [pool.scenario(s, *a.attacks) for s in range(N_SEEDS[a.part])]
    pol = OUT / "policy.json"

    if a.part == "dev" and (a.retune or not pol.exists()):
        g = []
        for hi, mid in itertools.product((.5, .55, .6, .65, .7, .75, .8, .85, .9, .95), (.1, .15, .2, .25, .3, .35, .4, .5, .6, .7)):
            if mid <= hi:
                n, f = fa_per_hour(pool, hi, mid)
                g.append((hi, mid, n, f, detection(scs, hi, mid)))
        g = pd.DataFrame(g, columns=["hi", "mid", "fa_n", "fa_per_hour", "detect"])
        g.to_csv(OUT / "policy_grid_dev.csv", index=False)
        print(g.sort_values("detect", ascending=False).drop_duplicates("fa_n").sort_values("fa_n").head(12).round(3).to_string(index=False))
        ok = g[g.fa_per_hour <= MAX_FA_PER_HOUR].sort_values(["detect", "fa_n", "hi"], ascending=[False, True, False])
        pol.write_text(json.dumps({"hi": float(ok.iloc[0].hi), "mid": float(ok.iloc[0].mid)}), encoding="utf-8")
    P = json.loads(pol.read_text(encoding="utf-8"))
    print("policy", P)

    r, n_false, n_inc, (ev, inc) = evaluate(pool, scs, P["hi"], P["mid"])
    n, f = fa_per_hour(pool, P["hi"], P["mid"])
    naive = int((np.nan_to_num(pool.p) >= 0.45).sum())
    det = r[r.detected]
    live = r[r.zero_sec < r.dur]
    res = {"part": a.part, "policy": P, "minutes": pool.T / 60, "scenarios": len(scs), "attacks": len(r),
           "attacks_per_device": [int(x) for x in r.groupby(["seed", "device"]).size().agg(["min", "max"])],
           "detect": r.detected.mean(), "detect_excluding_all_zero": live.detected.mean(),
           "all_zero_attacks": (r.zero_sec == r.dur).mean(), "type_acc_final": (det.pred == det.type).mean(),
           "type_acc_first_alert": (det.pred_first == det.type).mean(),
           "delay_median": det.delay.median(), "delay_p95": det.delay.quantile(.95),
           "benign_false_incidents": n, "false_incidents_per_hour": f,
           "naive_window_alerts_per_hour": naive * 3600 / pool.T,
           "scenario_incidents_mean": float(np.mean(n_inc)), "scenario_false_mean": float(np.mean(n_false))}
    print(json.dumps(res, indent=1, default=float, ensure_ascii=False))
    for by in ("dur", "type", "holdout"):
        t = summary(r, by)
        t.to_csv(OUT / f"{tag}_by_{by}.csv")
        print(t.to_string())
    r["device_types"] = r.device.map({d: len(v) for d, v in pool.runs.items()})
    summary(r, "device").to_csv(OUT / f"{tag}_by_device.csv")
    print(pd.crosstab(det.type, det.pred).to_string())
    print("tier:", det.tier.value_counts(normalize=True).round(3).to_dict())
    r.to_csv(OUT / f"{tag}_events.csv", index=False, encoding="utf-8-sig")
    (OUT / f"{tag}_summary.json").write_text(json.dumps(res, indent=1, default=float, ensure_ascii=False), encoding="utf-8")
    pd.DataFrame(ev).drop(columns="d").sort_values("start").to_csv(OUT / f"{tag}_demo_schedule.csv", index=False, encoding="utf-8-sig")
    q = pd.DataFrame(inc).drop(columns="_times")
    q.to_csv(OUT / f"{tag}_demo_alerts.csv", index=False, encoding="utf-8-sig")
    print(q.head(10).to_string(index=False))
    if a.part == "eval":
        lock.write_text("evaluated once\n", encoding="utf-8")


if __name__ == "__main__":
    main()
