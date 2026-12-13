"""운영 추론 진입점 — 0행(NO_TRAFFIC) 규칙 + binary_k / multi_k 확률 산출.

0행 처리 규칙
-------------
* 정의: 모델 입력 수치 피처(71개)가 모두 0 또는 NaN인 윈도우 (= 해당 구간 패킷/로그 없음).
  학습 데이터 1s 기준 34.7%(정상 50.6%, 공격 4~22%)가 0행이며, 8개 클래스 모두에 동일 벡터로
  존재하므로 모델로는 구분이 불가능하다 → 학습·평가에서 제외하고 운영에서는 모델을 호출하지 않는다.
* 판정: verdict = "NO_TRAFFIC", action = "ALLOW_LOG" (통과 + 로그 기록), 확률 필드는 None.
* 입력 정리: ±inf → NaN 변환 후 판정 (학습 데이터에는 inf/NaN 0건, LightGBM은 NaN을 결측으로 처리).
* 주의: 공격 라벨 윈도우의 일부도 0행이다(bruteforce 22%, recon 17%). 단일 무트래픽 윈도우는
  탐지 대상이 아니며, 장치의 "지속적 침묵"(DoS로 인한 통신 단절 등)은 장치별 연속 NO_TRAFFIC
  카운터로 별도 감시해야 한다 → SILENCE_ALERT_WINDOWS 이상 연속이면 silence_alert=True.
* Phase 5의 계층형 판정(binary_k → multi_k → NORMAL/CAUTION/ATTACK, hierarchy.py)은 NO_TRAFFIC이 아닌
  행에만 적용하며, 임계값은 artifacts/models/{k}s/thresholds.json (evaluate_pipeline.py 산출)을 사용한다.

    python src/inference.py --k 1 --csv attack_data/attack_samples_1sec.csv --nrows 2000
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hierarchy import Thresholds, decide  # noqa: E402
from preprocess import NO_TRAFFIC, ROOT, add_ratio_features, clean_numeric, is_zero_row  # noqa: E402

SILENCE_ALERT_WINDOWS = 30  # 같은 장치에서 연속 NO_TRAFFIC 윈도우 수 임계값 (운영 환경에 맞게 조정)


def model_dir(k: int) -> Path:
    """프로젝트의 artifacts/models. 없으면 공유 zip의 구성대로 system 옆의 models 폴더."""
    d = ROOT / "artifacts" / "models" / f"{k}s"
    return d if d.exists() else ROOT.parent / "models" / f"{k}s"


def load_models(k: int) -> tuple[dict, dict]:
    d = model_dir(k)
    return joblib.load(d / f"binary_{k}s.joblib"), joblib.load(d / f"multi_{k}s.joblib")


def load_thresholds(k: int) -> Thresholds:
    """evaluate_pipeline.py가 저장한 k별 임계값. 없으면 PLAN 기본값."""
    f = model_dir(k) / "thresholds.json"
    return Thresholds.from_dict(json.loads(f.read_text(encoding="utf-8"))) if f.exists() else Thresholds()


def model_input(raw: pd.DataFrame, features: list[str]) -> pd.DataFrame:
    base = [c for c in features if not c.startswith("fe_")]
    X = clean_numeric(raw[base].astype("float32"))
    X = add_ratio_features(X)
    return X[features]


def predict(raw: pd.DataFrame, k: int, binary: dict | None = None, multi: dict | None = None,
            th: Thresholds | None = None) -> pd.DataFrame:
    """raw: 원본 CSV 컬럼을 가진 k초 윈도우들.
    반환: 행별 NO_TRAFFIC 여부, 모델 확률, 계층형 최종 판정(verdict/action/attack_type/verification)."""
    if binary is None or multi is None:
        binary, multi = load_models(k)
    th = th or load_thresholds(k)
    base = [c for c in binary["features"] if not c.startswith("fe_")]
    zero = is_zero_row(raw[base].astype("float32"))

    out = pd.DataFrame(index=raw.index)
    out["no_traffic"] = zero
    out["verdict"] = np.where(zero, NO_TRAFFIC, None)
    out["action"] = np.where(zero, "ALLOW_LOG", None)
    out["binary_prob"] = np.nan
    classes = multi["classes"]
    for c in classes:
        out[f"p_{c}"] = np.nan

    live = ~zero
    if live.any():
        Xb = model_input(raw.loc[live], binary["features"])
        out.loc[live, "binary_prob"] = binary["model"].predict_proba(Xb)[:, 1]
        Xm = model_input(raw.loc[live], multi["features"])
        out.loc[live, [f"p_{c}" for c in classes]] = multi["model"].predict_proba(Xm)
        dec = decide(out.loc[live, "binary_prob"].values, out.loc[live, [f"p_{c}" for c in classes]].values,
                     classes, th)
        dec.index = out.index[live]
        for c in ("verdict", "action", "attack_type", "candidate_attack_type", "verification"):
            out.loc[live, c] = dec[c].values
    out.loc[zero, "verification"] = NO_TRAFFIC

    # 장치별 연속 NO_TRAFFIC 감시 (입력이 시간순일 때만 의미 있음)
    if "device_name" in raw:
        run = zero.astype(int)
        grp = (raw["device_name"] != raw["device_name"].shift()).cumsum().values
        brk = np.r_[True, (np.diff(run) != 0) | (grp[1:] != grp[:-1])]
        streak = pd.Series(run).groupby(np.cumsum(brk)).cumsum().values
        out["silence_streak"] = np.where(zero, streak, 0)
        out["silence_alert"] = out["silence_streak"] >= SILENCE_ALERT_WINDOWS
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--k", type=int, default=1)
    ap.add_argument("--csv", type=Path, required=True)
    ap.add_argument("--nrows", type=int, default=2000)
    a = ap.parse_args()
    raw = pd.read_csv(a.csv, nrows=a.nrows)
    res = predict(raw, a.k)
    n0 = int(res["no_traffic"].sum())
    print(f"rows={len(res)} NO_TRAFFIC={n0} ({n0 / len(res):.1%}) model_scored={len(res) - n0}")
    print("verdict:", res["verdict"].value_counts().to_dict())
    print("verification:", res["verification"].value_counts().to_dict())
    if (res["verdict"] == "ATTACK").any():
        print("attack_type:", res.loc[res["verdict"] == "ATTACK", "attack_type"].value_counts().to_dict())
    if "silence_alert" in res:
        print("silence alerts:", int(res["silence_alert"].sum()))


if __name__ == "__main__":
    main()
