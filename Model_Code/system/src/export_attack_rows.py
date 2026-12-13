"""시나리오에 들어간 공격의 DataSense 원본 행(1초 윈도우, 71개 값)을 화면용으로 내보낸다.

schedule.csv의 (장비, source, source_sec, dur)로 attack_samples_1sec.csv의 행을 그대로 찾는다. 값을 바꾸지 않고 유효숫자 4자리로만 줄인다.
비교용 정상 범위는 같은 장비의 정상 1시간 중 트래픽이 있는 초의 1%, 50%, 99% 지점이다.

    python src/export_attack_rows.py
산출물: dashboard/attack_rows.js
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from factory_scenario import DEVICES, OUT  # noqa: E402
from preprocess import ROOT, is_zero_row  # noqa: E402
from scenario_cv import OUT as CV, load  # noqa: E402


def short(v: np.ndarray) -> list[float]:
    # 4자리 이상의 정수(패킷 수 등)는 줄이지 않는다
    return [int(x) if float(x).is_integer() else float(f"{x:.4g}") for x in v.astype(float)]


def main() -> None:
    df, feats = load(1)
    meta = joblib.load(CV / "meta.pkl")
    df["sec"] = ((df.timestamp_start - df.label_full.map(meta["t0"])) / 1e9).round().astype(int)
    ev = pd.read_csv(OUT / "staged_approx_attacks.csv")
    atk = df[df.label1 == "attack"].set_index(["label_full", "device_name", "sec"])
    assert atk.index.is_unique
    atk = atk.sort_index()
    rows, n_quiet = [], 0
    for r in ev.itertuples():
        g = atk.loc[[(r.source, r.device, s) for s in range(r.source_sec, r.source_sec + r.dur)]]
        assert len(g) == r.dur and (g.label2 == r.type).all() and (g.label4 == r.variant).all()
        zero = is_zero_row(g[feats])
        assert int(np.sum(zero)) == r.quiet_sec  # 시나리오가 무트래픽으로 센 초와 같은 행인지 확인
        n_quiet += r.quiet_sec
        rows.append([0 if z else short(v) for z, v in zip(np.asarray(zero), g[feats].values)])
    ben = df[df.label1 == "benign"]
    ben = ben[~np.asarray(is_zero_row(ben[feats]))]
    q = {d: np.percentile(g[feats].values.astype(float), [1, 50, 99], axis=0) for d, g in ben.groupby("device_name")}
    data = {"feats": feats, "variant": list(ev.variant), "source": list(ev.source), "source_sec": [int(x) for x in ev.source_sec],
            "rows": rows, "normal": [[short(v) for v in q[d]] for d in DEVICES]}
    dst = ROOT / "dashboard" / "attack_rows.js"
    dst.write_text("const ROWS=" + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n", encoding="utf-8")
    print(dst, f"{dst.stat().st_size / 1024:.0f}KB", "공격", len(rows), "행", sum(map(len, rows)), "무트래픽", n_quiet)
    # 놓친 공격은 정상 범위를 벗어난 값이 적은지 확인
    lo, hi = ({d: q[d][i] for d in q} for i in (0, 2))
    out = [max((int(((np.array(v) < lo[d] * (1 - 1e-3) - 1e-9) | (np.array(v) > hi[d] * (1 + 1e-3) + 1e-9)).sum()) for v in rs if v), default=0)
           for rs, d in zip(rows, ev.device)]
    print(ev.assign(out=out).groupby("detected").out.describe().round(1).to_string())


if __name__ == "__main__":
    main()
