"""소리 알림 묶기의 효과와 부작용.

정유 공장 시나리오 1개(전체 시스템 실행 결과)와 대량 시나리오 300개(mass_eval.py의 known 조건)에서
묶는 기준과 시간을 바꿔 소리 횟수를 세고, 소리 없이 묶인 공격이 무엇인지 확인한다.
대량 시나리오는 탐지 시작 초를 소리 시각으로 쓰고 오경보는 넣지 않는다(정상 1시간의 소리 오경보는 0건).

    python src/alert_grouping.py
산출물: artifacts/scenario/factory/grouping.csv
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from alerting import CRITICAL, device_importance, group_sounds  # noqa: E402
from factory_scenario import DEVICES, OUT  # noqa: E402

CONFIGS = {  # 이름: (묶는 단위, 시간, 중요 장비 예외)
    "묶지 않음": (None, 0, None), "장비+종류 10분": ("device", 600, None), "구역+종류 5분": ("zone", 300, None),
    "구역+종류 10분": ("zone", 600, None), "구역+종류 10분 + 중요 장비 예외": ("zone", 600, CRITICAL),
    "구역+종류 20분 + 중요 장비 예외": ("zone", 1200, CRITICAL)}


def evaluate(r: pd.DataFrame) -> pd.DataFrame:
    """r: time, device, type(판정), truth. 한 시나리오."""
    rows = []
    for name, (unit, gap, crit) in CONFIGS.items():
        z = r.device.map(lambda d: DEVICES[d][0]) if unit == "zone" else r.device
        rec = [{"time": t, "device": d, "zone": x, "type": y} for t, d, x, y in zip(r.time, r.device, z, r.type)]
        g, on = group_sounds(rec, gap, crit)
        on = np.array(on) if unit else np.ones(len(r), bool)
        times = np.sort(r.time.values[on])
        # 부작용: 조용히 묶인 것 중 (a) 중요 장비가 묶음에 처음 들어온 것 (b) 실제 종류가 묶음의 종류와 다른 것
        first = np.zeros(len(r), bool)
        if unit:
            open_, seen = {}, {}
            for i in sorted(range(len(rec)), key=lambda j: (rec[j]["time"], -device_importance(rec[j]["device"]))):
                k = (rec[i]["zone"], rec[i]["type"])
                if on[i] and (k not in open_ or rec[i]["time"] - open_[k] >= gap):
                    seen[k] = set()
                if on[i]:
                    open_[k] = rec[i]["time"]
                first[i] = not on[i] and rec[i]["device"] not in seen[k]
                seen[k].add(rec[i]["device"])
        imp = r.device.map(device_importance).values >= CRITICAL
        rows.append({"config": name, "sounds": int(on.sum()), "max_per_min": int(np.bincount(times.astype(int) // 60).max()),
                     "quiet": int((~on).sum()), "quiet_new_device": int(first.sum()), "quiet_new_critical": int((first & imp).sum()),
                     "quiet_wrong_type": int((~on & (r.type != r.truth).values).sum())})
    return pd.DataFrame(rows)


def main() -> None:
    pd.set_option("display.width", 220)
    a = pd.read_csv(OUT / "staged_approx_alerts.csv")
    a = a[a.ring_at.notna()].rename(columns={"type": "final_type"}).rename(columns={"ring_at": "time", "ring_type": "type"})
    one = evaluate(a[["time", "device", "type", "truth"]].reset_index(drop=True))
    e = pd.read_csv(OUT.parent / "mass" / "events.csv.gz", low_memory=False)
    e = e[(e.cond == "known") & (e.ring == 1)]
    e = e.assign(time=e.start + e.delay - 1, truth=e.type, type=e.pred)
    m = pd.concat([evaluate(g[["time", "device", "type", "truth"]].reset_index(drop=True)) for _, g in e.groupby("scenario")])
    agg = m.groupby("config", sort=False).agg(["mean", "min", "max"]).round(1)
    one.merge(agg.xs("mean", axis=1, level=1).add_prefix("mass_").reset_index(), on="config").to_csv(
        OUT / "grouping.csv", index=False, encoding="utf-8-sig")
    print("정유 공장 시나리오 1개\n", one.to_string(index=False))
    print("시나리오 300개\n", agg[["sounds", "max_per_min", "quiet_new_device", "quiet_new_critical", "quiet_wrong_type"]].to_string())


if __name__ == "__main__":
    main()