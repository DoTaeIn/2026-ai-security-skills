"""실시간 엔진이 기존 시스템과 같은 판정을 내리는지 확인한다.

정유 공장 시나리오 중 시연 구간(12분)에 들어간 공격을 같은 시각에 흘려 보내고, 한꺼번에 계산하는 기존 방식
(run_factory_staged.py와 같은 함수, 저장된 확률)의 경보·사건·소리·관찰 목록과 비교한다.

    python src/live_check.py      # artifacts/scenario/cv, artifacts/live 필요
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from alerting import QUIET, build_incidents, group, group_sounds  # noqa: E402
from cumulative import KS  # noqa: E402
from factory_scenario import DEVICES, OUT, T  # noqa: E402
from live_engine import Engine, Feed  # noqa: E402
from run_factory import cumulative_windows  # noqa: E402
from scenario_cv import OUT as CV  # noqa: E402
from staged import POLICY, dilate, prepare, run  # noqa: E402


def main() -> None:
    feed = Feed()
    lo, hi, devs = feed.t0, feed.t0 + feed.T, list(DEVICES)
    ev = pd.read_csv(OUT / "schedule.csv")
    ev = ev[(ev.start >= lo) & (ev.end <= hi)]
    # 기존 방식
    tl, data = pd.read_csv(OUT / "timeline.csv.gz"), {}
    for k in KS:
        o = joblib.load(CV / f"{k}s.pkl")
        data[k], classes = o["df"], o["classes"]
    pc = [f"p_{c}" for c in classes]
    Q = cumulative_windows(data, pc, tl.p_attack.values.reshape(len(devs), T), tl[pc].values.reshape(len(devs), T, -1),
                           pd.read_csv(OUT / "schedule.csv"), True)
    Q = {k: (q[:, lo:hi], m[:, lo:hi]) for k, (q, m) in Q.items()}
    alarm, caution, best, stage = run(prepare(Q, classes.index("benign")), **json.loads(POLICY.read_text(encoding="utf-8"))["approx_10"], detail=True)
    E = np.full(Q[1][1].shape, np.nan)
    for r, t in zip(*np.nonzero(alarm)):
        E[r, t] = Q[stage[r, t]][1][r, t - stage[r, t] + 1]
    inc = build_incidents(np.where(alarm, best, np.nan), E, devs, classes, 0, 0, trig=alarm)
    snd, _ = group_sounds([{"time": a["ring_at"], "device": a["device"], "zone": DEVICES[a["device"]][0], "type": a["ring_type"]}
                           for a in inc if a["ring_at"] is not None])
    c = caution & ~dilate(alarm, QUIET)
    cau = {(i, int(g[0])) for i in range(len(devs)) for g in group(np.flatnonzero(c[i])) if g[0] + QUIET < feed.T}

    # 실시간 엔진: 1초씩
    G, ms = Engine(feed), []
    for s in range(feed.T):
        for x in ev[ev.start == lo + s].itertuples():
            G.inject(x.type, x.device, x.dur, exact=(x.source, x.variant, x.source_sec))
        G.step()
        ms.append(G.ms)
    live = np.isfinite(G.best)
    print(f"공격 {len(ev)}회, {feed.T}초, 장비 {len(devs)}대")
    print("경보가 뜬 (장비, 초): 기존", int(alarm.sum()), "실시간", int(live.sum()), "다름", int((alarm != live).sum()))
    both = alarm & live
    print("경보 확률의 최대 차이", float(np.abs(best[both] - G.best[both]).max()), "단계가 다름", int((stage[both] != G.stage[both]).sum()))
    a = {(devs.index(x["device"]), x["start"], x["end"], x["type"], x["ring_at"], x["risk"]) for x in inc}
    b = {(x["d"], x["h"][0][0], x["h"][-1][0], x["h"][-1][1], x["ring"], x["h"][-1][2]) for x in G.incidents}
    print("사건: 기존", len(a), "실시간", len(b), "다름", len(a ^ b))
    a = [(x["time"], x["zone"], x["type"], x["reason"]) for x in snd]
    b = [(x["t"], x["zone"], x["type"], x["why"]) for x in G.sounds]
    print("소리: 기존", len(a), "실시간", len(b), "같음", a == b)
    b = {(x["d"], x["s"]) for x in G.caution}
    print("관찰 목록: 기존", len(cau), "실시간", len(b), "다름", len(cau ^ b))
    print("탐지", sum(x["det"] >= 0 for x in G.attacks), "/", len(G.attacks))
    print(f"1초 처리 시간(ms): 중앙값 {np.median(ms):.0f}, 95% {np.percentile(ms, 95):.0f}, 최대 {max(ms):.0f}")


if __name__ == "__main__":
    main()
