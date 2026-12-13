"""사건 단위 경보: 1초 판정 → 사건으로 묶기 → 위험도 점수.

발령 조건 (장비별, 1초마다)
  즉시 : p_attack >= hi
  반복 : p_attack >= mid 가 최근 3초 중 2초 이상이고 현재 초도 해당
발령 간격이 QUIET초 이하이면 같은 사건으로 묶어 경보를 한 번만 띄운다.
알림과 정렬은 따로 정한다 (근거: alert_load.py)
  notify = "소리" : 사건의 최고 확률이 RING_PROB 이상 → 관리자에게 즉시 알림
  notify = "목록" : 그보다 낮으면 화면 목록에만 표시
  소리는 (구역, 공격 종류)마다 묶는다 (group_sounds, 근거: alert_grouping.py)
    마지막 소리 후 GROUP_SEC 안의 같은 묶음 → 소리 없이 기존 알림에 추가
    단, 중요 장비(CRITICAL 이상)가 그 묶음에 처음 들어오면 다시 울림
  risk            : 목록을 정렬하는 순서 (공격일 가능성이 아니라 피해 크기를 주로 반영)
심각도·장비 중요도·가중치·등급 경계는 모두 임시값이다 (현장에 맞게 조정).
"""
from __future__ import annotations

import numpy as np

QUIET = 10
TYPE_CONFIRM = 0.60  # 종류 확률이 이보다 낮으면 "추정"으로 표시
SEVERITY = {"malware": 1.0, "bruteforce": 0.9, "web": 0.85, "mitm": 0.85, "ddos": 0.8, "dos": 0.7, "recon": 0.4}
WEIGHTS = {"severity": 0.35, "device": 0.30, "confidence": 0.15, "duration": 0.10, "repeat": 0.10}
REPEAT_SEC = 300
GROUP_SEC = 600  # 같은 묶음의 소리 간격 (임시값)
CRITICAL = 0.8   # 이 중요도 이상인 장비는 묶음에 처음 들어올 때 다시 울림 (임시값)
RING_PROB = 0.998  # ring_sweep.py 참고. 현장의 정상 트래픽으로 다시 맞춰야 함


def device_importance(name: str) -> float:
    if name in ("edge1", "mqtt-broker", "router"):
        return 1.0
    if name in ("ap", "switch"):
        return 0.9
    if name in ("gas-sensor", "flame-sensor", "steam-sensor", "water-sensor"):
        return 0.8
    if name.startswith("plug-"):
        return 0.4
    return 0.6


def triggers(p: np.ndarray, hi: float, mid: float) -> np.ndarray:
    """p: (장비, 초). 0행은 NaN이며 의심하지 않은 것으로 본다. 현재와 과거 값만 사용한다."""
    q = np.nan_to_num(p, nan=0.0)
    s = (q >= mid).astype(int)
    cnt = s.copy()
    cnt[:, 1:] += s[:, :-1]
    cnt[:, 2:] += s[:, :-2]
    return (q >= hi) | ((s == 1) & (cnt >= 2))


def group(times: np.ndarray) -> list[np.ndarray]:
    return np.split(times, np.flatnonzero(np.diff(times) > QUIET) + 1) if len(times) else []


def tier(score: float) -> str:
    return "긴급" if score >= 80 else "높음" if score >= 60 else "보통"


def build_incidents(p: np.ndarray, pm: np.ndarray, devices: list[str], classes: list[str],
                    hi: float, mid: float, trig: np.ndarray | None = None) -> list[dict]:
    """위험도 내림차순 사건 목록. pm: (장비, 초, 클래스). trig를 주면 hi/mid 대신 그 발령을 쓴다."""
    atk = [i for i, c in enumerate(classes) if c != "benign"]
    names = [classes[i] for i in atk]
    trig, out = triggers(p, hi, mid) if trig is None else trig, []
    for d, dev in enumerate(devices):
        starts: list[int] = []
        for g in group(np.flatnonzero(trig[d])):
            def vote(ts):
                v = np.nan_to_num(pm[d][ts][:, atk]).sum(0)
                return names[int(v.argmax())], float(v.max() / max(v.sum(), 1e-9))
            kind, share = vote(g)
            repeat = sum(g[0] - s <= REPEAT_SEC for s in starts)

            def risk(ts):
                part = {"severity": SEVERITY[vote(ts)[0]], "device": device_importance(dev), "confidence": float(np.nanmax(p[d][ts])),
                        "duration": min(len(ts) / 5, 1.0), "repeat": min(repeat / 3, 1.0)}
                return 100 * sum(WEIGHTS[k] * v for k, v in part.items()), part["confidence"]
            score, conf = risk(g)
            # 소리는 확률이 RING_PROB에 처음 닿은 초에, 그때까지의 종류 판정으로 울린다
            hot = np.flatnonzero(p[d][g] >= RING_PROB)
            ring_at = int(g[hot[0]]) if len(hot) else None
            out.append({"device": dev, "start": int(g[0]), "end": int(g[-1]), "n_sec": len(g), "type": kind,
                        "type_first": vote(g[:1])[0], "type_status": "확정" if share >= TYPE_CONFIRM else "추정",
                        "p_max": conf, "repeat": repeat, "risk": round(score, 1), "tier": tier(score),
                        "notify": "소리" if conf >= RING_PROB else "목록",
                        "ring_at": ring_at, "ring_type": vote(g[:hot[0] + 1])[0] if len(hot) else None,
                        # 발령 초마다 그때까지의 [초, 종류, 위험도, 최고 확률] (화면 재생용)
                        "_history": [[int(g[i]), vote(g[:i + 1])[0], round(risk(g[:i + 1])[0], 1), round(risk(g[:i + 1])[1], 4)]
                                     for i in range(len(g))],
                        "_times": g})
            starts.append(int(g[0]))
    return sorted(out, key=lambda r: -r["risk"])


def group_sounds(rings: list[dict], gap: float = GROUP_SEC, critical: float | None = CRITICAL) -> tuple[list[dict], list[bool]]:
    """소리 알림을 묶는다. rings: time, device, zone, type (risk는 있으면 사용). 현재와 과거 정보만 쓴다.

    반환: (알림 묶음 목록, 입력 순서대로 실제로 소리가 울렸는지). 묶음 하나가 소리 한 번이며,
    그 뒤 조용히 추가된 사건의 장비와 건수가 함께 기록된다. critical=None이면 중요 장비 예외를 끈다.
    """
    out, last, sounded = [], {}, [False] * len(rings)
    for i in sorted(range(len(rings)), key=lambda j: (rings[j]["time"], -device_importance(rings[j]["device"]))):
        r = rings[i]
        key = (r["zone"], r["type"])
        g = last.get(key)
        fresh = g is None or r["time"] - g["time"] >= gap
        urgent = (not fresh and critical is not None and device_importance(r["device"]) >= critical
                  and r["device"] not in g["_seen"])
        if fresh or urgent:
            g = {"time": r["time"], "zone": r["zone"], "type": r["type"], "reason": "중요 장비 추가" if urgent else "새 알림",
                 "first_device": r["device"], "devices": [], "n_incidents": 0, "last": r["time"], "risk": 0.0,
                 "_seen": set(g["_seen"]) if urgent else set(), "_ids": []}
            out.append(g)
            last[key] = g
            sounded[i] = True
        g["_seen"].add(r["device"])
        if r["device"] not in g["devices"]:
            g["devices"].append(r["device"])
        g["n_incidents"] += 1
        g["_ids"].append(i)
        g["last"], g["risk"] = r["time"], max(g["risk"], r.get("risk", 0.0))
    return out, sounded
