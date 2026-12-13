"""1~10초 파일이 같은 트래픽을 길이만 바꿔 요약한 것인지 확인한다.

k초 행의 패킷 수를, 같은 장비·같은 기록에서 그 구간에 든 1초 행 k개의 합과 비교한다.

    python src/check_windows.py
산출물: artifacts/reports/window_check.csv
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from preprocess import ROOT  # noqa: E402

P = "network_packets_all_count"
KEY = ["label_full", "device_name"]


def main() -> None:
    rows = []
    for kind in ("benign", "attack"):
        for k in range(1, 11):
            d = pd.read_csv(ROOT / f"{kind}_data" / f"{kind}_samples_{k}sec.csv", usecols=[*KEY, "timestamp_start", P])
            t = d.timestamp_start if d.timestamp_start.dtype != object else pd.to_datetime(d.timestamp_start, utc=True).astype("int64")
            if k == 1:
                t0, runs = t.groupby(d.label_full).min(), set(d.label_full)
            d["s"] = ((t - d.label_full.map(t0)) / 1e9).round().astype(int)
            if k == 1:
                one = d.drop_duplicates([*KEY, "s"]).set_index([*KEY, "s"])[P]
            parts = np.stack([one.reindex(pd.MultiIndex.from_arrays([d.label_full, d.device_name, d.s + j])).values for j in range(k)])
            x, total = d[P].values, parts.sum(0)
            m = (x > 0) | (total > 0)  # 둘 다 무트래픽인 행은 비교에서 뺀다
            err = np.abs(x - total)[m] / np.maximum(x, total)[m]
            step = d.sort_values("s").groupby(KEY).s.diff().dropna()
            rows.append({"kind": kind, "k": k, "rows": len(d), "runs": d.label_full.nunique(), "same_runs": set(d.label_full) == runs,
                         "all_1s_found": bool(~np.isnan(parts).any()), "exact": (err == 0).mean(), "within_10pct": (err <= .1).mean(),
                         "packet_ratio": x.sum() / total.sum(), "median_step": step.median(), "overlap": (step < k).mean()})
    r = pd.DataFrame(rows)
    r.to_csv(ROOT / "artifacts" / "reports" / "window_check.csv", index=False)
    print(r.round(4).to_string(index=False))


if __name__ == "__main__":
    main()
