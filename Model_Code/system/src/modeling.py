"""공통 모델 정의와 평가 지표."""
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import (
    accuracy_score, average_precision_score, balanced_accuracy_score, f1_score,
    fbeta_score, precision_recall_fscore_support, precision_score, recall_score, roc_auc_score,
)

# 기존 베이스라인 파라미터 (binary 및 기존 multi)
BASE_PARAMS = dict(
    n_estimators=3000, learning_rate=0.05, num_leaves=31, max_depth=-1, min_child_samples=50,
    subsample=0.8, subsample_freq=1, colsample_bytree=0.8, reg_lambda=1.0,
)
BINARY_PARAMS = dict(BASE_PARAMS)
# multi 확정 파라미터 — src/tune_multi.py (k=1, 시나리오 홀드아웃 CV) 결과:
#   base 0.891 / reg_mid 0.889 / reg_strong 0.889 / reg_mid+extra_trees 0.880 / 지문 피처 제거 0.838~0.843
#   → 정규화 강화는 Train−Val 차이만 줄이고 일반화 성능은 개선하지 못함, 지문 피처(TTL·window) 제거는 악화.
#   따라서 베이스 설정 유지 (artifacts/reports/tune_multi/1s/).
MULTI_PARAMS = dict(BASE_PARAMS)
MULTI_DROP_FINGERPRINT = False


def lgbm(objective: str, seed: int = 42, **params) -> lgb.LGBMClassifier:
    import lightgbm as lgb
    p = dict(BASE_PARAMS)
    p.update(params)
    return lgb.LGBMClassifier(objective=objective, class_weight="balanced",
                              random_state=seed, n_jobs=-1, verbose=-1, **p)


def fit_es(model, Xtr, ytr, Xva, yva, rounds: int = 100):
    import lightgbm as lgb
    model.fit(Xtr, ytr, eval_set=[(Xva, yva)], callbacks=[lgb.early_stopping(rounds, verbose=False)])
    return model


def bin_metrics(y, p, thr: float = 0.5) -> dict:
    yhat = (p >= thr).astype(int)
    return {
        "precision": precision_score(y, yhat, zero_division=0), "recall": recall_score(y, yhat),
        "f1": f1_score(y, yhat), "f2": fbeta_score(y, yhat, beta=2),
        "roc_auc": roc_auc_score(y, p) if len(set(y)) > 1 else float("nan"),
        "pr_auc": average_precision_score(y, p),
        "fpr_benign": float(((yhat == 1) & (y == 0)).sum() / max((y == 0).sum(), 1)),
    }


def multi_metrics(y, yhat, classes) -> tuple[dict, pd.DataFrame]:
    """classes: 지표 계산 대상 클래스 (Val에 없는 클래스는 호출 측에서 제외)."""
    attacks = [c for c in classes if c != "benign"]
    p, r, f, s = precision_recall_fscore_support(y, yhat, labels=classes, zero_division=0)
    per = pd.DataFrame({"precision": p, "recall": r, "f1": f, "support": s}, index=classes)
    per.loc[per["support"] == 0, ["precision", "recall", "f1"]] = np.nan
    return {
        "accuracy": accuracy_score(y, yhat),
        "balanced_acc": balanced_accuracy_score(y, yhat),
        "macro_f1": f1_score(y, yhat, labels=classes, average="macro", zero_division=0),
        "attack_macro_f1": f1_score(y, yhat, labels=attacks, average="macro", zero_division=0),
    }, per
