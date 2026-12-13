"""관리자 부담 측정: 어떤 경보를 소리로 알릴 것인가.

scenario_cv.py의 교차 예측과 nested CV로 고른 1초 기준값(compare_configs.py, 예산 10/h)을 그대로 써서
  - 공격이 없는 정상 1시간의 오경보 수 (알림 조건별, 장비별 묶음 기준)
  - 공격 1회가 단독으로 들어왔을 때 알림까지 가는 비율 (같은 장비의 반복 가산점 제외)
를 함께 잰다.

    python src/alert_load.py
산출물: artifacts/scenario/cv/alert_load.csv, false_alarms.csv
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from alerting import build_incidents  # noqa: E402
from compare_configs import KS, Fold  # noqa: E402
from scenario_cv import N_FOLDS, OUT  # noqa: E402

CASE_SEC = 600  # 같은 장비에서 이 시간 안에 이어진 경보는 화면에서 한 줄로 묶는다

RULES = {
    "모든 경보": lambda d: d.n_sec > 0,
    "긴급 (위험도 80 이상)": lambda d: d.risk >= 80,
    "확률 0.99 이상": lambda d: d.p_max >= .99,
    "확률 0.999 이상": lambda d: d.p_max >= .999,
    "0.90 이상이 2초 이상": lambda d: d.n90 >= 2,
    "0.99 이상이 2초 이상": lambda d: d.n99 >= 2,
    "0.99 이상 + 위험도 60 이상": lambda d: (d.p_max >= .99) & (d.risk >= 60),
    "0.999 이상 + 위험도 60 이상": lambda d: (d.p_max >= .999) & (d.risk >= 60),
}


def cases(d: pd.DataFrame) -> int:
    d = d.sort_values(["device", "abs"])
    return int(((d.device != d.device.shift()) | (d["abs"].diff() > CASE_SEC)).sum())


def poisson_upper(n: int) -> float:
    """관측 n건일 때 기대 건수의 95% 단측 상한."""
    lo, hi = 0.0, 5.0 * n + 20
    for _ in range(60):
        m = (lo + hi) / 2
        term = total = np.exp(-m)
        for i in range(1, n + 1):
            term *= m / i
            total += term
        lo, hi = (m, hi) if total > .05 else (lo, m)
    return hi


def main() -> None:
    L = {k: joblib.load(OUT / f"{k}s.pkl") for k in KS}
    classes = L[1]["classes"]
    data = {k: L[k]["df"] for k in KS}
    ch = pd.read_csv(OUT / "chosen_policies.csv")
    ch = ch[(ch.config == "A_1s") & (ch.budget == 10)].set_index("fold").policy
    ben, atk, sec = [], [], 0
    for f in range(N_FOLDS):
        hi, mid = [float(x) for x in re.findall(r"(?<![\w.])\d*\.\d+", ch[f])]
        F = Fold(data, classes, f)
        p, pm = F.bg[1]
        for a in build_incidents(p, pm, F.devices, classes, hi, mid):
            q = p[F.devices.index(a["device"]), a.pop("_times")]
            ben.append({**a, "fold": f, "abs": sec + a["start"], "n90": int((q >= .9).sum()), "n99": int((q >= .99).sum())})
        sec += F.T
        # 공격 1회씩 따로 떼어 사건을 만든다 → 반복 가산점이 들어가지 않음
        P, PM = F.sim[1]
        for e in F.ev.itertuples():
            s = slice(e.start, e.start + e.dur)
            inc = build_incidents(P[e.row:e.row + 1, s], PM[e.row:e.row + 1, s], [e.device], classes, hi, mid)
            r = {"fold": f, "device": e.device, "dur": e.dur, "true": e.type, "n_sec": 0, "risk": 0.0, "p_max": 0.0, "n90": 0, "n99": 0}
            if inc:
                q = P[e.row, e.start + inc[0]["_times"]]
                r |= {"n_sec": inc[0]["n_sec"], "risk": inc[0]["risk"], "p_max": inc[0]["p_max"],
                      "n90": int((q >= .9).sum()), "n99": int((q >= .99).sum())}
            atk.append(r)
    ben, atk = pd.DataFrame(ben), pd.DataFrame(atk)
    ben.to_csv(OUT / "false_alarms.csv", index=False, encoding="utf-8-sig")
    hours, plug = sec / 3600, atk.device.str.startswith("plug")
    pd.set_option("display.width", 250)
    pd.set_option("display.max_columns", 30)
    print(f"정상 {hours * 60:.1f}분, 공격 {len(atk)}회")
    print(ben.drop(columns=["end", "type_first", "repeat"]).round(4).to_string(index=False))
    rows = []
    for name, rule in RULES.items():
        b, hit = ben[rule(ben)], rule(atk)
        rows.append({"rule": name, "false_per_hour": len(b) / hours, "false_n": len(b), "upper95_per_hour": poisson_upper(len(b)) / hours,
                     "cases": cases(b), "attack": hit.mean(), "non_plug": hit[~plug].mean(), "plug": hit[plug].mean(),
                     "d1": hit[atk.dur == 1].mean(), "d5_10": hit[atk.dur >= 5].mean(),
                     **{t: hit[atk.true == t].mean() for t in sorted(atk.true.unique())}})
    res = pd.DataFrame(rows)
    res.to_csv(OUT / "alert_load.csv", index=False, encoding="utf-8-sig")
    print(res.round(3).to_string(index=False))


if __name__ == "__main__":
    main()
