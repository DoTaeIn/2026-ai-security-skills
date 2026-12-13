"""최종 Test 1회 평가 (PLAN Phase 3 'Test Set 격리 원칙').

배포 모델(artifacts/models/{k}s, Train으로 학습·Val로 early stopping)과
확정 임계값(thresholds.json, OOF로 튜닝)을 그대로 Test 셋에 한 번만 적용한다.
재실행 방지: artifacts/reports/test/{k}s/LOCK 이 있으면 실행하지 않는다 (--force로만 덮어씀).

    python src/final_test.py --k 1
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from evaluate_pipeline import A, C, N, fast_codes, metrics, per_class, precompute  # noqa: E402
from hierarchy import decide  # noqa: E402
from inference import load_models, load_thresholds  # noqa: E402
from modeling import bin_metrics, multi_metrics  # noqa: E402
from preprocess import ROOT, build_dataset, make_features  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--k", type=int, default=1)
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    k = a.k
    out = ROOT / "artifacts" / "reports" / "test" / f"{k}s"
    lock = out / "LOCK"
    if lock.exists() and not a.force:
        sys.exit(f"Test for k={k} already evaluated at {lock.read_text().strip()} — refusing to re-run.")
    out.mkdir(parents=True, exist_ok=True)

    df, feats, log = build_dataset(k, 30.0, 42)
    test = df[df["split"] == "test"].reset_index(drop=True)
    del df
    binary, multi = load_models(k)
    th = load_thresholds(k)
    classes = multi["classes"]

    X = make_features(test, feats)  # 저장된 피처 목록으로 선택 (지문 피처 제외 모델도 그대로 대응)
    Xb, Xm = X[binary["features"]], X[multi["features"]]
    p_attack = binary["model"].predict_proba(Xb)[:, 1]
    pm = multi["model"].predict_proba(Xm)

    yb = (test["label1"] != "benign").astype(int).values
    res = {"k": k, "evaluated_at": dt.datetime.now().isoformat(timespec="seconds"),
           "test_rows": len(test), "thresholds": th.to_dict(),
           "preprocess": {kk: v for kk, v in log.items() if not kk.startswith("_")}}
    res["binary"] = bin_metrics(yb, p_attack)
    yhat = np.array(classes)[pm.argmax(1)]
    res["multi"], per = multi_metrics(test["label2"].values, yhat, classes)
    per.to_csv(out / "multi_per_class.csv")

    frame = test[["label1", "label2"]].copy()
    frame["fold"] = 0
    frame["p_attack"] = p_attack
    for i, c in enumerate(classes):
        frame[f"p_{c}"] = pm[:, i]
    pre = precompute(frame)
    code = fast_codes(pre, th)
    dec = decide(p_attack, pm, classes, th)
    assert (dec["verdict"].map({"NORMAL": N, "CAUTION": C, "ATTACK": A}).values == code).all()
    res["pipeline"] = {
        "selected": metrics(pre, code),
        "binary@0.5": metrics(pre, np.where(p_attack >= 0.5, A, N).astype(np.int8)),
    }
    res["verification_counts"] = dec["verification"].value_counts().to_dict()
    per_class(pre, code).to_csv(out / "pipeline_per_class.csv")
    pd.crosstab(test["label2"], yhat).to_csv(out / "multi_confusion.csv")

    (out / "result.json").write_text(json.dumps(res, indent=2, default=float), encoding="utf-8")
    lock.write_text(res["evaluated_at"])

    pd.set_option("display.width", 220)
    print(f"[TEST k={k}] rows={len(test)}  binary AUC={res['binary']['roc_auc']:.4f} F2={res['binary']['f2']:.4f} "
          f"FPR={res['binary']['fpr_benign']:.4f}")
    print(f"multi: acc={res['multi']['accuracy']:.4f} macroF1={res['multi']['macro_f1']:.4f} "
          f"attackF1={res['multi']['attack_macro_f1']:.4f}")
    print(pd.DataFrame(res["pipeline"]).T.round(4).to_string())
    print(per.round(3).to_string())
    print(pd.read_csv(out / "pipeline_per_class.csv").round(3).to_string(index=False))


if __name__ == "__main__":
    main()
