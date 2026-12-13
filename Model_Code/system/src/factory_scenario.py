"""정유 공장 1시간 시나리오 생성 (38개 장비, 6단계).

트래픽은 모두 DataSense 실제 윈도우이고, 공장 설정·장비 역할·공격 일정만 가상이다.
  - 정상/무트래픽 : 38개 장비가 동시에 관측된 실제 1시간을 순서 그대로 재생
  - 공격          : 같은 장비가 실제로 받은 공격 구간(1~10초)으로 교체
  - 확률          : scenario_cv.py의 교차 예측값. 각 시각의 정상·공격 모두 그 구간을 학습하지 않은 모델이 채점했다
탐지 결과를 보고 일정을 고르지 않도록 시드는 하나로 고정하고, 이 스크립트는 탐지 성능을 출력하지 않는다.

    python src/factory_scenario.py
산출물: artifacts/scenario/factory/{devices.csv, schedule.csv, timeline.csv.gz}
"""
from __future__ import annotations

import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from preprocess import ROOT  # noqa: E402
from scenario_cv import OUT as CV  # noqa: E402

SEED, T, MIN_GAP = 42, 3600, 15
OUT = ROOT / "artifacts" / "scenario" / "factory"

# (구역, 가상 역할)
DEVICES = {
    "gas-sensor": ("탱크 저장", "가연성 가스 누출 감지"), "flame-sensor": ("탱크 저장", "화염 감지"),
    "ultrasonic-sensor": ("탱크 저장", "탱크 액위 측정"), "water-sensor": ("탱크 저장", "배수·침수 감지"),
    "soil-sensor": ("탱크 저장", "방유제 토양 상태 감지"), "weather-sensor": ("탱크 저장", "옥외 기상 측정"),
    "steam-sensor": ("펌프·보일러실", "스팀 누출 감지"), "vibration-sensor": ("펌프·보일러실", "펌프 진동 감시"),
    "sound-sensor": ("펌프·보일러실", "이상 소음 감지"), "accelerometer-sensor": ("펌프·보일러실", "배관 흔들림 감시"),
    "rfid-sensor": ("출입·출하장", "출입 카드 인식"), "motion-sensor": ("출입·출하장", "침입 움직임 감지"),
    "proximity-collision-sensor": ("출입·출하장", "탱크로리 충돌 방지"), "light-sensor": ("출입·출하장", "조도 감지"),
    "wisenet-camera": ("영상 감시", "정문 카메라"), "blurams-camera": ("영상 감시", "탱크 구역 카메라"),
    "dekco-camera": ("영상 감시", "출하장 카메라"), "geeni-camera": ("영상 감시", "보일러실 카메라"),
    "myq-camera": ("영상 감시", "차고·창고 카메라"), "yi-camera": ("영상 감시", "관제실 카메라"),
    "router": ("통신·관제실", "외부망 연결"), "switch": ("통신·관제실", "내부망 연결"), "ap": ("통신·관제실", "무선 장비 연결"),
    "edge1": ("통신·관제실", "현장 데이터 처리 서버"), "mqtt-broker": ("통신·관제실", "센서 메시지 중계 서버"),
    "plug-all-cameras": ("전원 관리", "카메라 전체 전원"), "plug-all-sensors": ("전원 관리", "센서 전체 전원"),
    "plug-all-rpb": ("전원 관리", "소형 컴퓨터 전원"), "plug-cameras-dekco-blurams": ("전원 관리", "카메라 2대 전원"),
    "plug-cameras-geeni": ("전원 관리", "보일러실 카메라 전원"), "plug-cameras-yi": ("전원 관리", "관제실 카메라 전원"),
    "plug-edge1": ("전원 관리", "현장 서버 전원"), "plug-mqtt": ("전원 관리", "메시지 서버 전원"),
    "plug-flame": ("전원 관리", "화염 센서 전원"), "plug-motion": ("전원 관리", "움직임 센서 전원"),
    "plug-proximity": ("전원 관리", "근접 센서 전원"), "plug-rfid": ("전원 관리", "출입 카드기 전원"),
    "plug-vibration": ("전원 관리", "진동 센서 전원"),
}
# (이름, 시작, 끝, 공격 종류별 비중). 장비에 데이터가 없는 종류는 빼고 남은 비중으로 뽑는다.
PHASES = [
    ("1 평상시", 0, 360, {}),
    ("2 정찰", 360, 1080, {"recon": 1.0}),
    ("3 침입 시도", 1080, 1800, {"bruteforce": .45, "web": .30, "recon": .15, "mitm": .10}),
    ("4 장악·확산", 1800, 2520, {"malware": .45, "mitm": .40, "recon": .10, "web": .05}),
    ("5 운영 방해", 2520, 3240, {"ddos": .45, "dos": .45, "recon": .05, "malware": .05}),
    ("6 복구 후 관찰", 3240, 3600, {}),
]

# 시나리오의 핵심 경로: (단계 번호, 종류, 최소 횟수). 나머지 횟수는 단계별 비중으로 뽑는다.
CORE = {
    "edge1": [(2, "web", 5), (2, "bruteforce", 3), (3, "malware", 3)],
    "mqtt-broker": [(2, "bruteforce", 4), (3, "malware", 3), (3, "mitm", 3)],
    "router": [(2, "bruteforce", 4), (3, "mitm", 3)],
    "switch": [(2, "bruteforce", 4)],
    "ap": [(2, "bruteforce", 4), (3, "malware", 2)],
}


def load_pool(df: pd.DataFrame | None = None) -> tuple[dict, np.ndarray]:
    """재생할 수 있는 실제 공격 구간과, 시각별 fold(그 시각의 정상을 학습하지 않은 모델 번호)."""
    df = joblib.load(CV / "1s.pkl")["df"] if df is None else df
    ben, atk = df[df.label1 == "benign"], df[df.label1 != "benign"]
    fold_at = np.full(T, -1)
    fold_at[ben.sec.values] = ben.fold.values
    runs: dict = {}
    for (dev, f, cls, lf), g in atk.groupby(["device_name", "fold", "label2", "label_full"]):
        g = g.sort_values("sec")
        sec, zero = g.sec.values, g.zero.values
        for c in np.split(np.arange(len(g)), np.flatnonzero(np.diff(sec) != 1) + 1):
            if len(c) >= 10:
                runs.setdefault((dev, f), {}).setdefault(cls, []).append((lf, g.label4.iloc[0], sec[c], zero[c]))
    return runs, fold_at


def make_schedule(rng: np.random.RandomState, runs: dict, fold_at: np.ndarray) -> pd.DataFrame:
    events = []
    for i, dev in enumerate(DEVICES):
        # 단계별 비중 = 그 단계 공격 중 이 장비에 데이터가 있는 종류의 비중 합
        have = {c for (d, _), v in runs.items() if d == dev for c in v}
        w = np.array([sum(v for c, v in ph[3].items() if c in have) for ph in PHASES])
        k = rng.randint(10, 21)
        used: list[tuple[int, int]] = []
        plan = [(j, c) for j, c, m in CORE.get(dev, []) for _ in range(m)]
        k = max(k, min(20, len(plan) + 6))  # 정찰·운영 방해 단계에도 공격이 남도록
        dur = rng.permutation(np.r_[np.arange(1, 11), rng.randint(1, 11, k - 10)])
        for x, D in enumerate(dur):
            want = plan[x] if x < len(plan) else None
            for _ in range(5000):
                j = want[0] if want else rng.choice(len(PHASES), p=w / w.sum())
                name, lo, hi, mix = PHASES[j]
                t = rng.randint(lo, hi - D + 1)
                f = fold_at[t]
                if f < 0 or (fold_at[t:t + D] != f).any() or any(t < e + MIN_GAP and s < t + D + MIN_GAP for s, e in used):
                    continue
                av = runs.get((dev, f), {})
                types = [c for c in mix if c in av and (want is None or c == want[1])]
                if not types:
                    continue
                m = np.array([mix[c] for c in types])
                cls = types[rng.choice(len(types), p=m / m.sum())]
                lf, variant, sec, zero = av[cls][rng.randint(len(av[cls]))]
                o = rng.randint(0, len(sec) - D + 1)
                used.append((t, t + D))
                events.append({"phase": name, "start": t, "end": t + D, "dur": int(D), "device": dev, "zone": DEVICES[dev][0],
                               "role": DEVICES[dev][1], "type": cls, "variant": variant,
                               "quiet_sec": int(zero[o:o + D].sum()), "row": i, "source": lf, "source_sec": int(sec[o])})
                break
            else:
                raise RuntimeError(f"{dev}: 배치 실패")
    ev = pd.DataFrame(events).sort_values(["start", "row"]).reset_index(drop=True)
    ev.insert(0, "id", np.arange(1, len(ev) + 1))
    return ev


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    src = joblib.load(CV / "1s.pkl")
    df, pc = src["df"], [f"p_{c}" for c in src["classes"]]
    ben, atk = df[df.label1 == "benign"], df[df.label1 != "benign"]
    assert set(DEVICES) == set(ben.device_name)
    devs = list(DEVICES)
    # 배경
    n = len(devs)
    state = np.full((n, T), "excluded", dtype=object)  # fold 경계의 완충 구간(총 20초)
    prob = np.full((n, T, 1 + len(pc)), np.nan)
    for i, d in enumerate(devs):
        b = ben[ben.device_name == d]
        state[i, b.sec] = np.where(b.zero, "quiet", "normal")
        prob[i, b.sec] = b[["p_attack", *pc]].values
    ev = make_schedule(np.random.RandomState(SEED), *load_pool(df))
    look = {key: g.set_index("sec") for key, g in atk.groupby(["device_name", "label_full"])}
    for r in ev.itertuples():
        g = look[(r.device, r.source)].loc[r.source_sec:r.source_sec + r.dur - 1]
        state[r.row, r.start:r.end] = np.where(g.zero, "attack_quiet", "attack")
        prob[r.row, r.start:r.end] = g[["p_attack", *pc]].values

    # 검증
    per = ev.groupby("device")
    assert per.size().between(10, 20).all() and len(per) == n
    assert (per.dur.nunique() == 10).all()
    gap = ev.sort_values(["device", "start"])
    gap = (gap.start - gap.groupby("device").end.shift()).dropna()
    assert gap.min() >= MIN_GAP
    allowed = set(map(tuple, atk[["device_name", "label4"]].drop_duplicates().values))
    assert set(map(tuple, ev[["device", "variant"]].values)) <= allowed
    is_atk = np.isin(state, ["attack", "attack_quiet"])
    assert is_atk.sum() == ev.dur.sum() and not is_atk[:, :360].any() and not is_atk[:, 3240:].any()

    tl = pd.DataFrame({"device": np.repeat(devs, T), "sec": np.tile(np.arange(T), n), "state": state.ravel()})
    tl[["p_attack", *pc]] = prob.reshape(n * T, -1)
    tl.to_csv(OUT / "timeline.csv.gz", index=False)
    ev.drop(columns="row").to_csv(OUT / "schedule.csv", index=False, encoding="utf-8-sig")
    share = pd.crosstab(tl.device, tl.state, normalize="index").reindex(devs)
    info = pd.DataFrame([(d, *DEVICES[d]) for d in devs], columns=["device", "zone", "role"]).set_index("device")
    info = info.join(share.round(4)).join(per.size().rename("attacks")).join(pd.crosstab(ev.device, ev.type))
    info.to_csv(OUT / "devices.csv", encoding="utf-8-sig")

    pd.set_option("display.width", 250)
    pd.set_option("display.max_columns", 30)
    print("공격", len(ev), "총 공격 초", ev.dur.sum(), "간격 중앙값/최소/최대", gap.median(), gap.min(), gap.max())
    print(pd.crosstab(ev.phase, ev.type, margins=True).to_string())
    print(pd.crosstab(ev.zone, ev.type, margins=True).to_string())
    print(info.drop(columns="role").round(3).to_string())
    print("전체 시간 비중", tl.state.value_counts(normalize=True).round(4).to_dict())
    print("길이", ev.dur.value_counts().sort_index().to_dict())
    secs = ev.apply(lambda r: range(r.start, r.end), axis=1).explode().value_counts()
    print("동시 공격 장비 수 최대", secs.max(), "평균(공격 구간)", round(ev.dur.sum() / 2880, 2))
    for d in ("edge1", "gas-sensor", "plug-flame"):
        print(d, ev[ev.device == d][["phase", "start", "dur", "type", "variant", "quiet_sec"]].to_string(index=False))


if __name__ == "__main__":
    main()
