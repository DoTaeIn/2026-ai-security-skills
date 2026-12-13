"""확정된 정유 공장 시나리오(SCENARIO.md)에 경보 시스템을 실행.

  소리      : 1초 모델 경보 중 최고 확률 >= RING_PROB
  목록      : 나머지 1초 모델 경보
  관찰 목록 : 1초 경보가 없는 곳에서 누적 계층(2~10초)만 의심한 사건. 소리 없음
기준값은 모두 이 실행 전에 정해진 값이다. 누적 윈도우는 cumulative.py처럼 strict/approx 두 가지로 조회한다.

    python src/run_factory.py
산출물: artifacts/scenario/factory/{alerts.csv, watchlist_{strict,approx}.csv, attack_results.csv, result.json}
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from alerting import QUIET, build_incidents, device_importance, group  # noqa: E402
from cumulative import ALWAYS, KS, Source, fire_cumulative, mask_silent  # noqa: E402
from factory_scenario import DEVICES, OUT, PHASES, T  # noqa: E402
from scenario_cv import OUT as CV  # noqa: E402

# 누적 계층: 매초 시작해 어느 단계든 0.99 이상이면 의심 (cumulative.py 교차 검증에서 가장 자주 선택된 값)
WATCH = dict(hi=2.0, low=ALWAYS, acc=.99, close=0.0, need=1)  # hi=2 → 1초 단계의 즉시 경보는 끔


def cumulative_windows(data: dict, pc: list[str], p1: np.ndarray, pm1: np.ndarray, ev: pd.DataFrame, approx: bool) -> dict:
    """Q[k][장비, 시작 초]. 정상·공격 경계나 fold 경계에 걸친 윈도우는 값 없음."""
    devs = list(DEVICES)
    ben = {k: data[k][data[k].label1 == "benign"] for k in KS}
    fold_at = np.full(T, -1)
    fold_at[ben[1].sec.values] = ben[1].fold.values
    Q = {1: (p1.copy(), pm1.copy())}
    for k in KS[1:]:
        q, m = np.full((len(devs), T), np.nan), np.full((len(devs), T, len(pc)), np.nan)
        for i, d in enumerate(devs):
            for f in range(5):
                g = ben[k][(ben[k].device_name == d) & (ben[k].fold == f)]
                s = np.flatnonzero(fold_at == f)
                s = s[s + k - 1 <= s.max()]
                q[i, s], m[i, s] = Source({k: g}, pc).get(k, s, approx)
        for e in ev.itertuples():
            i = devs.index(e.device)
            a = max(e.start - k + 1, 0)
            q[i, a:e.end], m[i, a:e.end] = np.nan, np.nan
            g = data[k][(data[k].label_full == e.source) & (data[k].device_name == e.device) & (data[k].fold == fold_at[e.start])]
            if k <= e.dur and len(g):
                j = np.arange(e.dur - k + 1)
                q[i, e.start + j], m[i, e.start + j] = Source({k: g}, pc).get(k, e.source_sec + j, approx)
        Q[k] = (q, m)
    mask_silent(Q)
    return Q


def match(ev: pd.DataFrame, items: list[dict]) -> None:
    """사건마다 겹친 공격 번호를 붙인다. 겹치는 공격이 없으면 오경보."""
    for a in items:
        e = ev[(ev.device == a["device"])]
        hit = [x.id for x in e.itertuples() if ((a["_times"] >= x.start) & (a["_times"] < x.end)).any()]
        a["attack_ids"] = hit
        a["truth"] = "/".join(e.set_index("id").loc[hit].type) if hit else "오경보"


def main() -> None:
    ev = pd.read_csv(OUT / "schedule.csv")
    tl = pd.read_csv(OUT / "timeline.csv.gz")
    data = {}
    for k in KS:
        o = joblib.load(CV / f"{k}s.pkl")
        data[k], classes = o["df"], o["classes"]
    pc, devs = [f"p_{c}" for c in classes], list(DEVICES)
    p = tl.p_attack.values.reshape(len(devs), T)
    pm = tl[pc].values.reshape(len(devs), T, -1)
    pol = json.loads((OUT.parent / "policy.json").read_text(encoding="utf-8"))
    inc = build_incidents(p, pm, devs, classes, pol["hi"], pol["mid"])
    match(ev, inc)

    ev["detected"] = ev["rang"] = False
    for a in inc:
        for i in a["attack_ids"]:
            r = ev.index[ev.id == i][0]
            x = ev.loc[r]
            h = a["_times"][(a["_times"] >= x.start) & (a["_times"] < x.end)]
            q = np.nanmax(p[devs.index(x.device), x.start:x.end])
            ev.loc[r, ["detected", "rang"]] = True, a["notify"] == "소리"
            ev.loc[r, ["delay", "pred", "risk", "p_max"]] = int(h[0]) - x.start + 1, a["type"], a["risk"], q
    det = ev[ev.detected]
    plug = ev.device.str.startswith("plug")
    false = [a for a in inc if not a["attack_ids"]]
    res = {"attacks": len(ev), "detected": len(det), "detect": ev.detected.mean(), "rang": ev.rang.mean(),
           "undetectable_all_quiet": int((ev.quiet_sec == ev.dur).sum()), "non_plug": ev[~plug].detected.mean(),
           "plug": ev[plug].detected.mean(), "type_acc": (det.pred == det.type).mean(),
           "in_1s_of_detected": (det.delay <= 1).mean(), "delay_p95": det.delay.quantile(.95),
           "alerts": len(inc), "alerts_sound": sum(a["notify"] == "소리" for a in inc),
           "false_alerts": len(false), "false_sound": sum(a["notify"] == "소리" for a in false)}

    near = np.zeros((len(devs), T), bool)
    for a in inc:
        near[devs.index(a["device"]), max(a["start"] - QUIET, 0):a["end"] + QUIET + 1] = True
    for mode in ("strict", "approx"):
        Q = cumulative_windows(data, pc, p, pm, ev, mode == "approx")
        t = fire_cumulative(Q, **WATCH) & ~near
        w = [{"device": devs[i], "start": int(g[0]), "end": int(g[-1]), "n_sec": len(g), "_times": g}
             for i in range(len(devs)) for g in group(np.flatnonzero(t[i]))]
        match(ev, w)
        got = {i for a in w for i in a["attack_ids"]}
        ev[f"watch_{mode}"] = ev.id.isin(got)
        new = ev[ev.id.isin(got) & ~ev.detected]
        res[f"watch_{mode}"] = {"entries": len(w), "attacks": len(new), "false": sum(not a["attack_ids"] for a in w),
                                "types": new.type.value_counts().to_dict(), "plug": int(new.device.str.startswith("plug").sum()),
                                "total_detect": float((ev.detected | ev.id.isin(got)).mean())}
        pd.DataFrame(w).drop(columns=["_times"], errors="ignore").to_csv(OUT / f"watchlist_{mode}.csv", index=False, encoding="utf-8-sig")

    al = pd.DataFrame(inc).drop(columns="_times")
    al.insert(1, "zone", al.device.map(lambda d: DEVICES[d][0]))
    al.insert(2, "role", al.device.map(lambda d: DEVICES[d][1]))
    al.to_csv(OUT / "alerts.csv", index=False, encoding="utf-8-sig")
    ev.to_csv(OUT / "attack_results.csv", index=False, encoding="utf-8-sig")
    (OUT / "result.json").write_text(json.dumps(res, indent=1, ensure_ascii=False, default=float), encoding="utf-8")

    pd.set_option("display.width", 240)
    pd.set_option("display.max_columns", 30)
    print(json.dumps(res, indent=1, ensure_ascii=False, default=float))
    ev["ok"] = np.where(ev.detected, (ev.pred == ev.type).astype(float), np.nan)
    for by in ("phase", "type", "zone"):
        print(ev.groupby(by).agg(n=("id", "size"), detected=("detected", "sum"), rate=("detected", "mean"), sound=("rang", "mean"),
                                 type_acc=("ok", "mean")).round(3).to_string())
    print(pd.crosstab(det.type, det.pred).to_string())
    print("오경보\n", al[al.truth == "오경보"][["device", "start", "n_sec", "type", "p_max", "risk", "notify"]].to_string(index=False))
    al["phase"] = pd.cut(al.start, [x[1] for x in PHASES] + [T], right=False, labels=[x[0] for x in PHASES])
    print("단계별 경보\n", pd.crosstab(al.phase, al.notify).to_string())
    print("소리 알림: 분당 최대", al[al.notify == "소리"].start.floordiv(60).value_counts().max())
    al["w10"] = al.start // 600
    print("장비×10분 묶음 줄 수", al.groupby("w10").device.nunique().to_dict())
    print(al.head(10)[["device", "role", "start", "type", "p_max", "risk", "notify", "truth"]].to_string(index=False))
    print("중요도 확인", {d: device_importance(d) for d in ("edge1", "gas-sensor", "plug-flame")})


if __name__ == "__main__":
    main()
