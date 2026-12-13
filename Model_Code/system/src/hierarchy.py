"""계층형 판정 (PLAN.md §4): binary_k → multi_k → NORMAL / CAUTION / ATTACK (벡터화).

입력: p_attack (n,), multi 확률 (n, C), classes (C,)
분기:
  1. p_attack <  RECHECK_LOW                     → NORMAL  (VERIFIED_NORMAL)
  2. RECHECK_LOW <= p_attack < ATK_THRESH        → multi 재검증
       p_benign >= BENIGN_SAFE_PROB and top_atk < STRONG_ATTACK_PROB  → NORMAL (REVERIFIED_NORMAL)
       top_atk >= STRONG_ATTACK_PROB and p_benign < PROMOTE_MAX_BENIGN → ATTACK (REVERIFIED_ATTACK)
       그 외                                                         → CAUTION (CAUTION_PENDING_ADMIN_REVIEW)
  3. p_attack >= ATK_THRESH                      → ATTACK, 유형 신뢰도
       (top1-top2 < MIN_TYPE_GAP) or top_atk < MIN_TYPE_PROB or 유형 ∈ LOW_CONF_TYPES → AMBIGUOUS_ATTACK_TYPE
       그 외 → VERIFIED_ATTACK
LOW_CONF_TYPES: 처음 보는 시나리오에서 일반화가 검증되지 않은 유형(bruteforce, web, REPORT §9.4).
NO_TRAFFIC(0행)은 이 함수 이전에 inference.py에서 분리된다.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

import numpy as np
import pandas as pd

ACTIONS = {"NORMAL": "ALLOW", "CAUTION": "TEMP_BLOCK_AND_HOLD", "ATTACK": "BLOCK_AND_ALERT"}


@dataclass
class Thresholds:
    RECHECK_LOW: float = 0.15
    ATK_THRESH: float = 0.38
    BENIGN_SAFE_PROB: float = 0.60
    STRONG_ATTACK_PROB: float = 0.65
    PROMOTE_MAX_BENIGN: float = 0.30
    MIN_TYPE_GAP: float = 0.15
    MIN_TYPE_PROB: float = 0.45
    LOW_CONF_TYPES: tuple = field(default_factory=lambda: ("bruteforce", "web"))

    def to_dict(self) -> dict:
        d = asdict(self)
        d["LOW_CONF_TYPES"] = list(self.LOW_CONF_TYPES)
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Thresholds":
        d = dict(d)
        if "LOW_CONF_TYPES" in d:
            d["LOW_CONF_TYPES"] = tuple(d["LOW_CONF_TYPES"])
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})


def decide(p_attack: np.ndarray, probs: np.ndarray, classes: list[str], th: Thresholds) -> pd.DataFrame:
    p_attack = np.asarray(p_attack, dtype=float)
    probs = np.asarray(probs, dtype=float)
    classes = list(classes)
    bi = classes.index("benign")
    atk_idx = [i for i in range(len(classes)) if i != bi]
    atk_names = np.array([classes[i] for i in atk_idx])
    pa = probs[:, atk_idx]
    order = np.argsort(-pa, axis=1)
    best = pa[np.arange(len(pa)), order[:, 0]]
    second = pa[np.arange(len(pa)), order[:, 1]] if pa.shape[1] > 1 else np.zeros(len(pa))
    best_type = atk_names[order[:, 0]]
    p_benign = probs[:, bi]
    gap = best - second

    n = len(p_attack)
    verdict = np.empty(n, dtype=object)
    verif = np.empty(n, dtype=object)

    b1 = p_attack < th.RECHECK_LOW
    b2 = (~b1) & (p_attack < th.ATK_THRESH)
    b3 = p_attack >= th.ATK_THRESH

    verdict[b1], verif[b1] = "NORMAL", "VERIFIED_NORMAL"
    safe = b2 & (p_benign >= th.BENIGN_SAFE_PROB) & (best < th.STRONG_ATTACK_PROB)
    promote = b2 & ~safe & (best >= th.STRONG_ATTACK_PROB) & (p_benign < th.PROMOTE_MAX_BENIGN)
    caution = b2 & ~safe & ~promote
    verdict[safe], verif[safe] = "NORMAL", "REVERIFIED_NORMAL"
    verdict[promote], verif[promote] = "ATTACK", "REVERIFIED_ATTACK"
    verdict[caution], verif[caution] = "CAUTION", "CAUTION_PENDING_ADMIN_REVIEW"

    ambiguous = (gap < th.MIN_TYPE_GAP) | (best < th.MIN_TYPE_PROB) | np.isin(best_type, list(th.LOW_CONF_TYPES))
    verdict[b3] = "ATTACK"
    verif[b3 & ambiguous] = "AMBIGUOUS_ATTACK_TYPE"
    verif[b3 & ~ambiguous] = "VERIFIED_ATTACK"

    is_atk = verdict == "ATTACK"
    out = pd.DataFrame({
        "verdict": verdict,
        "action": pd.Series(verdict).map(ACTIONS).values,
        "attack_type": np.where(is_atk, best_type, None),
        "candidate_attack_type": np.where(b1 | safe, None, best_type),
        "binary_prob": p_attack.round(4),
        "benign_prob": np.where(b1, np.nan, p_benign).round(4),
        "multi_top_prob": np.where(b1, np.nan, best).round(4),
        "verification": verif,
    })
    return out
