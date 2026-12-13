"""정유 공장 시나리오(SCENARIO.md)에 단계별 계층형(staged.py)을 실행.

  소리      : 공격으로 판정됐고 그 단계의 확률 >= RING_PROB
              같은 구역·종류는 10분 동안 소리 한 번으로 묶음 (alerting.group_sounds)
  목록      : 공격으로 판정됐지만 확률이 그보다 낮음
  관찰 목록 : 10단계까지 의심으로 남은 CAUTION (같은 장비의 경보와 10초 이상 떨어진 것만)
기준값은 이 실행 전에 교차 검증으로 정한 값(policy_staged.json)이다.

    python src/run_factory_staged.py
산출물: artifacts/scenario/factory/staged_{strict,approx}_{alerts,sounds,caution,attacks}.csv, staged_result.json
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
from factory_scenario import DEVICES, OUT, PHASES, T  # noqa: E402
from run_factory import cumulative_windows, match  # noqa: E402
from scenario_cv import OUT as CV  # noqa: E402
from staged import POLICY, dilate, prepare, run  # noqa: E402


def main() -> None:
    ev0 = pd.read_csv(OUT / "schedule.csv")
    tl = pd.read_csv(OUT / "timeline.csv.gz")
    data = {}
    for k in KS:
        o = joblib.load(CV / f"{k}s.pkl")
        data[k], classes = o["df"], o["classes"]
    pc, devs, ben = [f"p_{c}" for c in classes], list(DEVICES), classes.index("benign")
    p = tl.p_attack.values.reshape(len(devs), T)
    pm = tl[pc].values.reshape(len(devs), T, -1)
    P, res = json.loads(POLICY.read_text(encoding="utf-8"))["approx_10"], {}
    res["policy"] = P
    for mode in ("strict", "approx"):
        ev = ev0.copy()
        Q = cumulative_windows(data, pc, p, pm, ev, mode == "approx")
        alarm, caution, best, stage = run(prepare(Q, ben), **P, detail=True)
        # 경보가 뜬 초마다 판정을 내린 단계의 multi 확률을 사용
        E = np.full(pm.shape, np.nan)
        for r, t in zip(*np.nonzero(alarm)):
            k = stage[r, t]
            E[r, t] = Q[k][1][r, t - k + 1]
        inc = build_incidents(np.where(alarm, best, np.nan), E, devs, classes, 0, 0, trig=alarm)
        match(ev, inc)
        ev["detected"] = ev["rang"] = False
        for a in inc:
            a["stage"] = int(stage[devs.index(a["device"]), a["start"]])
            for i in a["attack_ids"]:
                x = ev.loc[ev.id == i].iloc[0]
                h = a["_times"][(a["_times"] >= x.start) & (a["_times"] < x.end)]
                ev.loc[ev.id == i, ["detected", "rang"]] = True, a["notify"] == "소리"
                ev.loc[ev.id == i, ["delay", "pred", "stage"]] = int(h[0]) - x.start + 1, a["type"], a["stage"]
        c = caution & ~dilate(alarm, QUIET)
        cau = [{"device": devs[i], "start": int(g[0]), "end": int(g[-1]), "n_sec": len(g), "_times": g}
               for i in range(len(devs)) for g in group(np.flatnonzero(c[i]))]
        match(ev, cau)
        ev["caution"] = ev.id.isin({i for a in cau for i in a["attack_ids"]}) & ~ev.detected
        one = run(prepare(Q, ben), **{**P, "kmax": 1})
        c1 = one[1] & ~dilate(one[0], QUIET)
        det, plug = ev[ev.detected], ev.device.str.startswith("plug")
        ring = [a for a in inc if a["ring_at"] is not None]
        snd, on = group_sounds([{"time": a["ring_at"], "device": a["device"], "zone": DEVICES[a["device"]][0],
                                 "type": a["ring_type"], "risk": a["risk"]} for a in ring])
        for a, s in zip(ring, on):
            a["sounded"] = s
        for j, g in enumerate(snd):
            for i in g["_ids"]:
                ring[i]["sound_id"] = j
        pd.DataFrame(snd).drop(columns=["_seen", "_ids"]).assign(devices=[", ".join(g["devices"]) for g in snd]).to_csv(
            OUT / f"staged_{mode}_sounds.csv", index=False, encoding="utf-8-sig")
        false = [a for a in inc if not a["attack_ids"]]
        res[mode] = {
            "detected": int(len(det)), "detect": ev.detected.mean(), "rang": ev.rang.mean(), "non_plug": ev[~plug].detected.mean(),
            "plug": ev[plug].detected.mean(), "type_acc": (det.pred == det.type).mean(), "in_1s": (det.delay <= 1).mean(),
            "alerts": len(inc), "sound": sum(a["notify"] == "소리" for a in inc), "false": len(false),
            "sound_grouped": len(snd), "sound_critical": sum(g["reason"] != "새 알림" for g in snd),
            "false_sound": sum(a["notify"] == "소리" for a in false), "false_by_stage": pd.Series([a["stage"] for a in false]).value_counts().to_dict(),
            "caution_entries": len(cau), "caution_false": sum(not a["attack_ids"] for a in cau), "caution_attacks": int(ev.caution.sum()),
            "stage_of_detected": det.stage.astype(int).value_counts().sort_index().to_dict(),
            "caution_entries_if_1s_only": sum(len(group(np.flatnonzero(r))) for r in c1)}
        if mode == "approx":
            def plain(rows):
                return [{k.lstrip("_"): (sorted(v) if isinstance(v, set) else v) for k, v in r.items() if k != "_times"} for r in rows]
            replay = {"incidents": [{"sound_id": None, **r} for r in plain(inc)], "sounds": plain(snd), "caution": plain(cau)}
            (OUT / "staged_approx_replay.json").write_text(json.dumps(replay, ensure_ascii=False, default=int), encoding="utf-8")
        pd.DataFrame(inc).drop(columns=["_times", "_history", "sound_id"], errors="ignore").to_csv(OUT / f"staged_{mode}_alerts.csv", index=False, encoding="utf-8-sig")
        pd.DataFrame(cau).drop(columns="_times", errors="ignore").to_csv(OUT / f"staged_{mode}_caution.csv", index=False, encoding="utf-8-sig")
        ev.to_csv(OUT / f"staged_{mode}_attacks.csv", index=False, encoding="utf-8-sig")
        if mode == "approx":
            ev["ok"] = np.where(ev.detected, (ev.pred == ev.type).astype(float), np.nan)
            for by in ("phase", "type"):
                print(ev.groupby(by).agg(n=("id", "size"), detected=("detected", "sum"), rate=("detected", "mean"), type_acc=("ok", "mean")).round(3).to_string())
            al = pd.DataFrame(inc)
            print(al[al.truth == "오경보"][["device", "start", "type", "p_max", "stage", "notify"]].to_string(index=False))
            print("마지막 6분 경보", int((al.start >= PHASES[-1][1]).sum()))
    (OUT / "staged_result.json").write_text(json.dumps(res, indent=1, ensure_ascii=False, default=float), encoding="utf-8")
    print(json.dumps(res, indent=1, ensure_ascii=False, default=float))


if __name__ == "__main__":
    main()
