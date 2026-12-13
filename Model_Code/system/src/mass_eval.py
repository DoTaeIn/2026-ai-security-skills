"""대량 검증: 최종 시스템(staged.py, policy_staged.json의 approx_10)을 세 조건에서 평가.

  known   : 학습하지 않은 공격 실행 (scenario_cv.py 기본 분할)
  variant : 학습에서 완전히 뺀 공격 변형
  device  : 학습에서 완전히 뺀 장비 (정상 트래픽도 처음 봄)

공격은 정유 공장 시나리오 생성기로 시드만 바꿔 N개를 만들고, 세 조건에 똑같은 일정을 넣는다.
판정은 공격 구간 안의 트래픽에만 의존하므로 사건마다 해당 구간만 잘라 계산한다(공장 전체 실행과 같은 결과).
신뢰구간은 시나리오 수가 아니라 실제 공격 실행(label_full)을 단위로 한 부트스트랩으로 구한다.
시나리오를 아무리 늘려도 원본 실행 수는 늘지 않기 때문이다.

    python src/mass_eval.py --n 300
산출물: artifacts/scenario/mass/{summary.csv, by_*.csv, events.csv.gz}
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from alert_load import poisson_upper  # noqa: E402
from alerting import QUIET, RING_PROB, group  # noqa: E402
from compare_configs import n_incidents  # noqa: E402
from cumulative import KS, Source, mask_silent  # noqa: E402
from factory_scenario import DEVICES, T, load_pool, make_schedule  # noqa: E402
from scenario_cv import OUT as CV  # noqa: E402
from staged import POLICY, dilate, prepare, run  # noqa: E402

OUT = CV.parent / "mass"
DIRS = {"known": CV, "variant": CV.parent / "cv_variant", "device": CV.parent / "cv_device"}


def schedules(n: int) -> pd.DataFrame:
    pool = load_pool()
    out = []
    for s in range(n):
        ev = make_schedule(np.random.RandomState(10_000 + s), *pool)
        out.append(ev.assign(scenario=s))
    return pd.concat(out, ignore_index=True)


def score_attacks(data: dict, pc: list[str], ben: int, ev: pd.DataFrame, approx: bool, P: dict) -> pd.DataFrame:
    """ev의 (device, source, source_sec, dur)마다 판정. 같은 구간은 한 번만 계산한다."""
    key = ["device", "source", "source_sec", "dur"]
    u = ev[key].drop_duplicates().reset_index(drop=True)
    fr = {k: dict(list(data[k][data[k].label1 != "benign"].groupby(["device_name", "label_full"]))) for k in KS}
    names = np.array([c[2:] for i, c in enumerate(pc) if i != ben])
    res = {c: np.zeros(len(u), dtype=object if c == "pred" else float) for c in ("hit", "ring", "caution", "delay", "stage", "pred")}
    for (dev, lf), g in u.groupby(["device", "source"]):
        S = Source({k: fr[k][(dev, lf)] for k in KS if (dev, lf) in fr[k]}, pc)
        for D, h in g.groupby("dur"):
            st = h.source_sec.values[:, None] + np.arange(D)
            Q = {}
            for k in KS:
                q, m = np.full(st.shape, np.nan, np.float32), np.full((*st.shape, len(pc)), np.nan, np.float32)
                if k <= D and k in S.w:
                    v, w = S.get(k, st[:, :D - k + 1].ravel(), approx)
                    q[:, :D - k + 1], m[:, :D - k + 1] = v.reshape(len(h), -1), w.reshape(len(h), D - k + 1, -1)
                Q[k] = (q, m)
            mask_silent(Q)
            a, c, b, sg = run(prepare(Q, ben), **{**P, "kmax": int(min(P["kmax"], D))}, detail=True)
            i, hit = h.index.values, a.any(1)
            res["hit"][i], res["ring"][i] = hit, (b >= RING_PROB).any(1)
            res["caution"][i] = c.any(1) & ~hit
            first = a.argmax(1)
            res["delay"][i] = np.where(hit, first + 1, np.nan)
            res["stage"][i] = np.where(hit, sg[np.arange(len(h)), first], 0)
            for r in np.flatnonzero(hit):
                t = np.flatnonzero(a[r])
                v = sum(np.nan_to_num(Q[sg[r, x]][1][r, x - sg[r, x] + 1]) for x in t)
                res["pred"][i[r]] = names[int(np.delete(v, ben).argmax())]
    u = u.assign(**res)
    return ev.merge(u, on=key, how="left", validate="m:1")


def benign_load(data: dict, pc: list[str], ben: int, approx: bool, P: dict) -> dict:
    devs = list(DEVICES)
    B = {k: data[k][data[k].label1 == "benign"] for k in KS}
    Q = {k: (np.full((len(devs), T), np.nan), np.full((len(devs), T, len(pc)), np.nan)) for k in KS}
    for i, d in enumerate(devs):
        g = {k: B[k][B[k].device_name == d] for k in KS}
        for f in g[1].fold.unique():
            S = Source({k: g[k][g[k].fold == f] for k in KS}, pc)
            s = np.sort(g[1].sec.values[g[1].fold.values == f])
            for k in KS:
                x = s[s + k - 1 <= s.max()]
                Q[k][0][i, x], Q[k][1][i, x] = S.get(k, x, approx)
    mask_silent(Q)
    a, c, b, sg = run(prepare(Q, ben), **P, detail=True)
    c = c & ~dilate(a, QUIET)
    by = pd.Series({d: len(group(np.flatnonzero(a[i]))) for i, d in enumerate(devs)})
    rg = pd.Series({d: len(group(np.flatnonzero(b[i] >= RING_PROB))) for i, d in enumerate(devs)})
    return {"alarm": n_incidents(a), "ring": n_incidents(b >= RING_PROB), "caution": n_incidents(c), "by": by, "by_ring": rg}


def boot(e: pd.DataFrame, col: str, n: int = 2000, seed: int = 0) -> tuple[float, float]:
    """종류별로 공격 실행(label_full)을 복원 추출한 95% 구간."""
    rng = np.random.RandomState(seed)
    g = e.groupby(["type", "source"])[col].agg(["sum", "count"]).reset_index()
    num, den = np.zeros(n), np.zeros(n)
    for _, x in g.groupby("type"):
        j = rng.randint(len(x), size=(n, len(x)))
        num += x["sum"].values.astype(float)[j].sum(1)
        den += x["count"].values[j].sum(1)
    return tuple(np.percentile(num / den, [2.5, 97.5]))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=300)
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    P = json.loads(POLICY.read_text(encoding="utf-8"))["approx_10"]
    ev = schedules(a.n)
    u = ev.drop_duplicates(["device", "source", "source_sec", "dur"])
    print(f"시나리오 {a.n}개, 공격 {len(ev)}회, 서로 다른 공격 구간 {len(u)}개, 공격 실행 {ev.source.nunique()}개, "
          f"변형 {ev.variant.nunique()}개 ({time.time() - t0:.0f}s)", flush=True)
    rows, evs, hours = [], [], T / 3600
    for cond, d in DIRS.items():
        data = {}
        for k in KS:
            o = joblib.load(d / f"{k}s.pkl")
            data[k], classes = o["df"], o["classes"]
        pc, ben = [f"p_{c}" for c in classes], classes.index("benign")
        for mode in ("strict", "approx"):
            e = score_attacks(data, pc, ben, ev, mode == "approx", P)
            b = benign_load(data, pc, ben, mode == "approx", P)
            h = e[e.hit == 1]
            e["plug"], ok = e.device.str.startswith("plug"), (h.pred == h.type)
            per = e.groupby("scenario").hit.mean()
            lo, hi = boot(e, "hit")
            tl, th = boot(h.assign(ok=ok.astype(float)), "ok")
            rows.append({"cond": cond, "mode": mode, "detect": e.hit.mean(), "ci_lo": lo, "ci_hi": hi, "scen_min": per.min(),
                         "scen_max": per.max(), "non_plug": e[~e["plug"]].hit.mean(), "plug": e[e["plug"]].hit.mean(),
                         "ring": e.ring.mean(), "caution_only": e.caution.mean(), "type_acc": ok.mean(), "type_lo": tl, "type_hi": th,
                         "in_1s": (h.delay <= 1).mean(), "fa_h": b["alarm"] / hours, "fa_up": poisson_upper(b["alarm"]) / hours,
                         "ring_fa_h": b["ring"] / hours, "ring_fa_up": poisson_upper(b["ring"]) / hours, "caution_h": b["caution"] / hours})
            print(cond, mode, f"{time.time() - t0:.0f}s", "오경보 장비:", b["by"][b["by"] > 0].sort_values(ascending=False).head(6).to_dict(),
                  "소리:", b["by_ring"][b["by_ring"] > 0].to_dict(), flush=True)
            if mode == "approx":
                evs.append(e.assign(cond=cond))
        del data
    res, e = pd.DataFrame(rows), pd.concat(evs, ignore_index=True)
    res.to_csv(OUT / "summary.csv", index=False)
    e.to_csv(OUT / "events.csv.gz", index=False)
    pd.set_option("display.width", 260)
    pd.set_option("display.max_columns", 40)
    print(res.round(3).to_string(index=False))
    e["ok"] = np.where(e.hit == 1, (e.pred == e.type).astype(float), np.nan)
    for by in ("type", "dur"):
        t = e.pivot_table(index=by, columns="cond", values=["hit", "ok"], aggfunc="mean")
        t.insert(0, "n", e[e.cond == "known"].groupby(by).size())
        t.to_csv(OUT / f"by_{by}.csv")
        print(t.round(3).to_string())
    print("종류별 실행 수", e[e.cond == "known"].groupby("type").source.nunique().to_dict())
    for c in ("variant", "device"):
        x = e[(e.cond == c) & (e.hit == 1)]
        print(c, "\n", pd.crosstab(x.type, x.pred, normalize="index").round(2).to_string())
    k = e[e.cond == "known"].groupby("scenario").hit.mean()
    print("시나리오 수에 따른 누적 평균", {n: round(k.iloc[:n].mean(), 4) for n in (1, 10, 30, 100, 200, a.n) if n <= a.n})
    dv = e.pivot_table(index="device", columns="cond", values="hit").round(3)
    dv.to_csv(OUT / "by_device.csv")
    print(dv.to_string())


if __name__ == "__main__":
    main()
