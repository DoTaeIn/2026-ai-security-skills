"""Phase 5: 계층형 판정 임계값 튜닝과 평가 (OOF 확률 기반, Test 격리).

1. 블록 CV OOF(k별)에서 임계값 격자 탐색
   목표: 미탐률(공격 → NORMAL) 최소화
   제약: 정상 차단률(정상 → ATTACK) <= --max-benign-block, CAUTION 비율(전체) <= --max-caution
2. 선택 임계값의 fold별 안정성(평균 ± 표준편차)
3. 같은 임계값을 시나리오 홀드아웃 OOF에 적용 (처음 보는 시나리오에서 CAUTION 폭증/미탐 증가 여부)
4. 비교 기준: binary 단독(0.5), PLAN 기본 임계값
5. 확률 보정 점검: binary ECE·Brier, multi 최상위 확률 ECE
6. 임계값 저장: artifacts/models/{k}s/thresholds.json (inference.py가 사용)

NO_TRAFFIC(0행)은 OOF에 없다(학습·평가 제외). 0행 공격 윈도우는 별도로 집계한다(REPORT §12).
    python src/evaluate_pipeline.py --k 1
    python src/evaluate_pipeline.py            # OOF가 있는 모든 k
"""
from __future__ import annotations

import argparse
import itertools
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hierarchy import Thresholds, decide  # noqa: E402
from preprocess import ROOT  # noqa: E402

OOF = ROOT / "artifacts" / "oof"
REP = ROOT / "artifacts" / "reports" / "pipeline"
GRID = {
    "RECHECK_LOW": [0.02, 0.05, 0.10, 0.15, 0.20, 0.30],
    "ATK_THRESH": [0.30, 0.38, 0.45, 0.50, 0.60, 0.70, 0.80],
    "BENIGN_SAFE_PROB": [0.50, 0.60, 0.70, 0.80, 0.90],
    "STRONG_ATTACK_PROB": [0.50, 0.65, 0.80],
}
N, C, A = 0, 1, 2  # NORMAL, CAUTION, ATTACK


# ------------------------------------------------------------------ 빠른 판정 (격자 탐색용)
def precompute(df: pd.DataFrame) -> dict:
    classes = [c[2:] for c in df.columns if c.startswith("p_") and c != "p_attack"]
    probs = df[[f"p_{c}" for c in classes]].values
    bi = classes.index("benign")
    ai = [i for i in range(len(classes)) if i != bi]
    pa = probs[:, ai]
    srt = np.sort(pa, axis=1)
    return {
        "classes": classes, "probs": probs, "p_attack": df["p_attack"].values,
        "p_benign": probs[:, bi], "best": srt[:, -1], "second": srt[:, -2],
        "best_type": np.array([classes[i] for i in ai])[pa.argmax(1)],
        "is_attack": (df["label1"] != "benign").values, "label2": df["label2"].values,
        "fold": df["fold"].values,
    }


def fast_codes(pre: dict, th: Thresholds) -> np.ndarray:
    p, pb, best = pre["p_attack"], pre["p_benign"], pre["best"]
    code = np.full(len(p), A, dtype=np.int8)
    b1 = p < th.RECHECK_LOW
    b2 = ~b1 & (p < th.ATK_THRESH)
    safe = b2 & (pb >= th.BENIGN_SAFE_PROB) & (best < th.STRONG_ATTACK_PROB)
    promote = b2 & ~safe & (best >= th.STRONG_ATTACK_PROB) & (pb < th.PROMOTE_MAX_BENIGN)
    code[b1 | safe] = N
    code[b2 & ~safe & ~promote] = C
    return code


def metrics(pre: dict, code: np.ndarray, mask: np.ndarray | None = None) -> dict:
    if mask is None:
        mask = np.ones(len(code), dtype=bool)
    atk, ben = pre["is_attack"] & mask, ~pre["is_attack"] & mask
    na, nb = max(atk.sum(), 1), max(ben.sum(), 1)
    a_att = atk & (code == A)
    typed = (pre["best_type"] == pre["label2"])
    return {
        "fn_rate": float((atk & (code == N)).sum() / na),
        "attack_caution_rate": float((atk & (code == C)).sum() / na),
        "attack_block_rate": float(a_att.sum() / na),
        "benign_block_rate": float((ben & (code == A)).sum() / nb),
        "benign_caution_rate": float((ben & (code == C)).sum() / nb),
        "caution_rate": float(((code == C) & mask).sum() / max(mask.sum(), 1)),
        "type_acc_on_attack": float((a_att & typed).sum() / max(a_att.sum(), 1)),
    }


def grid_search(pre: dict) -> pd.DataFrame:
    rows = []
    for lo, hi, safe, strong in itertools.product(*GRID.values()):
        if lo >= hi:
            continue
        th = Thresholds(RECHECK_LOW=lo, ATK_THRESH=hi, BENIGN_SAFE_PROB=safe, STRONG_ATTACK_PROB=strong)
        rows.append({"RECHECK_LOW": lo, "ATK_THRESH": hi, "BENIGN_SAFE_PROB": safe,
                     "STRONG_ATTACK_PROB": strong, **metrics(pre, fast_codes(pre, th))})
    return pd.DataFrame(rows)


def select(grid: pd.DataFrame, max_bb: float, max_caution: float) -> tuple[pd.Series, bool]:
    ok = grid[(grid.benign_block_rate <= max_bb) & (grid.caution_rate <= max_caution)]
    if len(ok):
        return ok.sort_values(["fn_rate", "caution_rate", "benign_block_rate"]).iloc[0], True
    g = grid.assign(_s=grid.fn_rate + grid.caution_rate + grid.benign_block_rate)
    return g.sort_values("_s").iloc[0], False


def ece(p: np.ndarray, y: np.ndarray, bins: int = 10) -> float:
    edges = np.linspace(0, 1, bins + 1)
    idx = np.clip(np.digitize(p, edges) - 1, 0, bins - 1)
    e = 0.0
    for b in range(bins):
        m = idx == b
        if m.any():
            e += m.mean() * abs(p[m].mean() - y[m].mean())
    return float(e)


def calibration(pre: dict) -> dict:
    y = pre["is_attack"].astype(float)
    p = pre["p_attack"]
    top = pre["probs"].max(1)
    correct = (np.array(pre["classes"])[pre["probs"].argmax(1)] == pre["label2"]).astype(float)
    return {"binary_ece": ece(p, y), "binary_brier": float(np.mean((p - y) ** 2)),
            "multi_top1_ece": ece(top, correct), "multi_top1_mean_conf": float(top.mean()),
            "multi_top1_acc": float(correct.mean())}


def per_class(pre: dict, code: np.ndarray) -> pd.DataFrame:
    rows = []
    for c in sorted(set(pre["label2"])):
        m = pre["label2"] == c
        a = m & (code == A)
        rows.append({"label2": c, "n": int(m.sum()),
                     "NORMAL": float((code[m] == N).mean()), "CAUTION": float((code[m] == C).mean()),
                     "ATTACK": float((code[m] == A).mean()),
                     "type_acc_on_ATTACK": float((pre["best_type"][a] == c).mean()) if a.any() and c != "benign" else np.nan})
    return pd.DataFrame(rows).set_index("label2")


def evaluate_k(k: int, max_bb: float, max_caution: float) -> dict | None:
    fb, fs = OOF / "block" / f"{k}s.csv.gz", OOF / "scenario" / f"{k}s.csv.gz"
    if not fb.exists():
        return None
    out = REP / f"{k}s"
    out.mkdir(parents=True, exist_ok=True)
    blk = pd.read_csv(fb)
    pre = precompute(blk)

    # 구현 일치 확인: 빠른 판정 == hierarchy.decide
    th0 = Thresholds()
    slow = decide(pre["p_attack"], pre["probs"], pre["classes"], th0)["verdict"].map({"NORMAL": N, "CAUTION": C, "ATTACK": A}).values
    assert (slow == fast_codes(pre, th0)).all(), "fast_codes와 decide 불일치"

    grid = grid_search(pre)
    grid.to_csv(out / "grid.csv", index=False)
    best, feasible = select(grid, max_bb, max_caution)
    th = Thresholds(**{c: float(best[c]) for c in GRID})

    # 기준선
    bin_only = np.where(pre["p_attack"] >= 0.5, A, N).astype(np.int8)
    comp = pd.DataFrame({
        "binary@0.5": metrics(pre, bin_only),
        "PLAN default": metrics(pre, fast_codes(pre, th0)),
        "selected": metrics(pre, fast_codes(pre, th)),
    }).T

    # fold 안정성
    code = fast_codes(pre, th)
    folds = pd.DataFrame([metrics(pre, code, pre["fold"] == f) for f in sorted(set(pre["fold"]))])
    stab = folds.agg(["mean", "std"]).T

    # CAUTION 예산별 최소 미탐 (정상 차단 <= max_bb)
    budgets = []
    for b in (0.005, 0.01, 0.02, 0.03, 0.05):
        r, ok = select(grid, max_bb, b)
        budgets.append({"caution_budget": b, "feasible": ok, "fn_rate": r.fn_rate, "caution_rate": r.caution_rate,
                        "benign_block_rate": r.benign_block_rate,
                        **{c: r[c] for c in GRID}})
    budgets = pd.DataFrame(budgets)

    res = {"k": k, "feasible": feasible, "constraints": {"max_benign_block": max_bb, "max_caution": max_caution},
           "thresholds": th.to_dict(), "comparison_block": comp.to_dict("index"),
           "fold_stability": stab.to_dict("index"), "calibration_block": calibration(pre),
           "rows_block": len(blk)}
    pcls = per_class(pre, code)
    pcls.to_csv(out / "per_class_block.csv")
    budgets.to_csv(out / "caution_budget.csv", index=False)

    if fs.exists():
        scn = pd.read_csv(fs)
        ps = precompute(scn)
        cs = fast_codes(ps, th)
        res["scenario"] = {
            "selected": metrics(ps, cs), "PLAN default": metrics(ps, fast_codes(ps, th0)),
            "binary@0.5": metrics(ps, np.where(ps["p_attack"] >= 0.5, A, N).astype(np.int8)),
            "fold_std": pd.DataFrame([metrics(ps, cs, ps["fold"] == f) for f in sorted(set(ps["fold"]))]).std().to_dict(),
            "calibration": calibration(ps)}
        per_class(ps, cs).to_csv(out / "per_class_scenario.csv")

    (out / "result.json").write_text(json.dumps(res, indent=2, default=float), encoding="utf-8")
    mdir = ROOT / "artifacts" / "models" / f"{k}s"
    mdir.mkdir(parents=True, exist_ok=True)
    (mdir / "thresholds.json").write_text(json.dumps(th.to_dict(), indent=2), encoding="utf-8")
    return res


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--k", type=int, nargs="*", default=list(range(1, 11)))
    ap.add_argument("--max-benign-block", type=float, default=0.005)
    ap.add_argument("--max-caution", type=float, default=0.02)
    a = ap.parse_args()
    REP.mkdir(parents=True, exist_ok=True)
    rows = []
    for k in a.k:
        r = evaluate_k(k, a.max_benign_block, a.max_caution)
        if r is None:
            continue
        s, t = r["comparison_block"]["selected"], r["thresholds"]
        row = {"k": k, "feasible": r["feasible"], **{c: t[c] for c in GRID},
               "fn": s["fn_rate"], "fn_std": r["fold_stability"]["fn_rate"]["std"],
               "caution": s["caution_rate"], "benign_block": s["benign_block_rate"],
               "benign_caution": s["benign_caution_rate"], "type_acc": s["type_acc_on_attack"],
               "fn_bin05": r["comparison_block"]["binary@0.5"]["fn_rate"],
               "fn_plan": r["comparison_block"]["PLAN default"]["fn_rate"],
               "bin_ece": r["calibration_block"]["binary_ece"]}
        if "scenario" in r:
            sc = r["scenario"]["selected"]
            row.update({"scn_fn": sc["fn_rate"], "scn_caution": sc["caution_rate"],
                        "scn_benign_block": sc["benign_block_rate"], "scn_type_acc": sc["type_acc_on_attack"]})
        rows.append(row)
        print(f"[k={k}] feasible={r['feasible']} th={ {c: t[c] for c in GRID} } "
              f"FN={s['fn_rate']:.4f} CAUTION={s['caution_rate']:.4f} benignBlock={s['benign_block_rate']:.4f}", flush=True)
    if rows:
        summ = pd.DataFrame(rows)
        summ.to_csv(REP / "pipeline_summary.csv", index=False)
        pd.set_option("display.width", 250)
        print(summ.round(4).to_string(index=False))


if __name__ == "__main__":
    main()
