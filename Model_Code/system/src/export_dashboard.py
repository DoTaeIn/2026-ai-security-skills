"""관리자 화면(dashboard/index.html)이 재생할 데이터를 만든다.

모두 run_factory_staged.py의 실제 실행 결과(근사 평가)이며 새로 판정하지 않는다.
사건은 발령 초마다의 종류·확률·위험도(history)를 담아, 화면이 그 시점까지 알 수 있는 값만 보여 주게 한다.
관찰 목록(CAUTION)은 10초를 다 보고 주변 경보와 겹치는지 확인한 시점(끝 초 + 10)에 나타난다.

    python src/run_factory_staged.py ; python src/export_dashboard.py
산출물: dashboard/data.js
"""
from __future__ import annotations

import base64
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from alerting import CRITICAL, QUIET, SEVERITY, WEIGHTS, device_importance  # noqa: E402
from factory_scenario import DEVICES, OUT, PHASES, T  # noqa: E402
from preprocess import ROOT  # noqa: E402

# 화면의 짧은 이름. 카메라는 구역(영상 감시)과 별개로 실제 놓인 장소에 그린다.
SHORT = {
    "gas-sensor": "가스", "flame-sensor": "화염", "ultrasonic-sensor": "탱크 액위", "water-sensor": "배수", "soil-sensor": "토양",
    "weather-sensor": "기상", "steam-sensor": "스팀", "vibration-sensor": "펌프 진동", "sound-sensor": "소음",
    "accelerometer-sensor": "배관 흔들림", "rfid-sensor": "출입 카드", "motion-sensor": "움직임", "proximity-collision-sensor": "충돌 방지",
    "light-sensor": "조도", "wisenet-camera": "정문 카메라", "blurams-camera": "탱크 카메라", "dekco-camera": "출하장 카메라",
    "geeni-camera": "보일러실 카메라", "myq-camera": "창고 카메라", "yi-camera": "관제실 카메라", "router": "라우터", "switch": "스위치",
    "ap": "무선 AP", "edge1": "현장 서버", "mqtt-broker": "메시지 서버", "plug-all-cameras": "카메라 전체", "plug-all-sensors": "센서 전체",
    "plug-all-rpb": "소형 컴퓨터", "plug-cameras-dekco-blurams": "카메라 2대", "plug-cameras-geeni": "보일러실 카메라",
    "plug-cameras-yi": "관제실 카메라", "plug-edge1": "현장 서버", "plug-mqtt": "메시지 서버", "plug-flame": "화염 센서",
    "plug-motion": "움직임 센서", "plug-proximity": "근접 센서", "plug-rfid": "출입 카드기", "plug-vibration": "진동 센서"}
PLACE = {"wisenet-camera": "출입·출하장", "dekco-camera": "출입·출하장", "myq-camera": "출입·출하장", "blurams-camera": "탱크 저장",
         "geeni-camera": "펌프·보일러실", "yi-camera": "통신·관제실"}


def main() -> None:
    R = json.loads((OUT / "staged_approx_replay.json").read_text(encoding="utf-8"))
    ev = pd.read_csv(OUT / "staged_approx_attacks.csv")
    tl = pd.read_csv(OUT / "timeline.csv.gz", usecols=["device", "sec", "state"])
    devs = list(DEVICES)
    ix = {d: i for i, d in enumerate(devs)}
    on = tl.state.isin(["normal", "attack"]).values.reshape(len(devs), T)
    assert (tl.device.values.reshape(len(devs), T)[:, 0] == devs).all()
    data = {
        "T": T, "severity": SEVERITY, "weights": WEIGHTS,
        "phases": [[p[0][2:], p[1], p[2]] for p in PHASES],
        "devices": [{"id": d, "name": SHORT[d], "zone": z, "place": PLACE.get(d, z), "role": r, "imp": device_importance(d),
                     "critical": device_importance(d) >= CRITICAL} for d, (z, r) in DEVICES.items()],
        # 초마다 트래픽이 있었는지 (1비트). fold 경계의 평가 제외 20초는 없음으로 표시된다
        "traffic": [base64.b64encode(np.packbits(r).tobytes()).decode() for r in on],
        # [장비, 시작, 끝(미포함), 종류, 탐지 초 또는 -1]
        "attacks": [[ix[r.device], int(r.start), int(r.end), r.type, int(r.start + r.delay - 1) if r.detected else -1] for r in ev.itertuples()],
        "incidents": [{"d": ix[a["device"]], "h": a["history"], "ring": a["ring_at"], "g": a["sound_id"], "stage": a["stage"],
                       "rep": a["repeat"], "real": bool(a["attack_ids"])} for a in R["incidents"]],
        "sounds": [{"t": g["time"], "zone": g["zone"], "type": g["type"], "why": g["reason"], "first": ix[g["first_device"]]} for g in R["sounds"]],
        "caution": [{"d": ix[c["device"]], "s": c["start"], "t": min(c["end"] + QUIET, T - 1), "real": bool(c["attack_ids"])} for c in R["caution"]],
    }
    assert sum(a[4] >= 0 for a in data["attacks"]) == int(ev.detected.sum())
    assert all(i["g"] is not None for i in data["incidents"] if i["ring"] is not None)
    n = np.zeros(T, int)
    for _, s, e, *_ in data["attacks"]:
        n[s:e] += 1
    # 처음 보여 줄 시각: 장악·확산 단계에서 동시에 공격받는 장비가 가장 많은 순간
    data["open"] = int(PHASES[3][1] + n[PHASES[3][1]:PHASES[3][2]].argmax())
    dst = ROOT / "dashboard" / "data.js"
    dst.parent.mkdir(exist_ok=True)
    dst.write_text("const DATA=" + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n", encoding="utf-8")
    print(dst, f"{dst.stat().st_size / 1024:.0f}KB", {k: len(v) for k, v in data.items() if isinstance(v, list)}, "open", data["open"])


if __name__ == "__main__":
    main()
