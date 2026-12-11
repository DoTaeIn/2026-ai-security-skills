"""Select operating thresholds on validation, then report the frozen test comparison."""

import argparse
from dataclasses import asdict, dataclass
from itertools import product
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, brier_score_loss, f1_score, roc_auc_score

from train import LABELS, WIDTHS, save_json

ATTACK_TYPES = LABELS[1:]
ACTIONS = {"NORMAL": "ALLOW", "CAUTION": "SIMULATED_TEMP_HOLD", "ATTACK": "SIMULATED_BLOCK_AND_ALERT"}
MISS_COST = 20
ATTACK_REVIEW_COST = 2
FALSE_URGENT_COST = 5
FALSE_REVIEW_COST = 1
POLICIES = ("binary_050", "binary_038", "multi", "example", "selected")


@dataclass(frozen=True)
class Rule:
    low: float = 0.15
    atk: float = 0.38
    benign_safe: float = 0.60
    strong_attack: float = 0.65
    benign_cap: float = 0.30
    type_min: float = 0.45
    type_gap: float = 0.15


def ratio(a, b):
    return float(a / b) if b else None


def read_scores(path):
    probability_columns = ("p_attack", *(f"p_{label}" for label in LABELS))
    data = pd.read_csv(path, converters=dict.fromkeys(probability_columns, float), parse_dates=["start", "end"])
    p = data[[f"p_{cls}" for cls in ATTACK_TYPES]].to_numpy()
    order = np.argsort(-p, axis=1, kind="stable")
    index = np.arange(len(p))
    data["candidate"] = np.array(ATTACK_TYPES)[order[:, 0]]
    data["best"] = p[index, order[:, 0]]
    data["gap"] = p[index, order[:, 0]] - p[index, order[:, 1]]
    data["multi_label"] = np.array(LABELS)[data[[f"p_{cls}" for cls in LABELS]].to_numpy().argmax(axis=1)]
    return data


def masks(binary, benign, peak, rule):
    middle = (binary >= rule.low) & (binary < rule.atk)
    clears = (benign >= rule.benign_safe) & (peak < rule.strong_attack)
    promotes = middle & (peak >= rule.strong_attack) & (benign < rule.benign_cap)
    return (binary >= rule.atk) | promotes, middle & ~clears & ~promotes


def decisions(data, policy, rule):
    score, benign, peak, gap = (data[c].to_numpy() for c in ("p_attack", "p_benign", "best", "gap"))
    candidate = data.candidate.to_numpy()
    no = np.zeros(len(data), dtype=bool)
    if policy in ("binary_050", "binary_038", "multi"):
        called = ~no if policy == "multi" else no
        alert = data.multi_label.ne("benign").to_numpy() if policy == "multi" else score >= float(policy[-3:]) / 100
        names = np.where(alert & called, candidate, "")
        caution, review = no, no
        reason = np.where(alert, "STANDALONE_ATTACK", "STANDALONE_NORMAL")
        route = np.full(len(data), policy.upper())
        type_status = np.where(alert & called, "RAW_ARGMAX", "")
    else:
        alert, caution = masks(score, benign, peak, rule)
        called = score >= rule.low
        high = score >= rule.atk
        review = called & ~high
        reliable = (peak >= rule.type_min) & (gap >= rule.type_gap)
        names = np.where(alert & (~high | reliable), candidate, "")
        reason = np.select(
            [~called, high & reliable, high, alert, caution],
            ["VERIFIED_NORMAL", "VERIFIED_ATTACK", "AMBIGUOUS_ATTACK_TYPE",
             "REVERIFIED_ATTACK", "CAUTION_PENDING_ADMIN_REVIEW"],
            default="REVERIFIED_NORMAL",
        )
        route = np.select([~called, high], ["B_CLEAR", "B_PRIMARY_ATTACK"], default="M_RECHECK")
        type_status = np.select(
            [alert & high & ~reliable, alert], ["AMBIGUOUS_ATTACK_TYPE", "VERIFIED_ATTACK"], default=""
        )
        candidate = np.where(alert | caution, candidate, "")
    verdict = np.select([alert, caution], ["ATTACK", "CAUTION"], default="NORMAL")
    return data.assign(
        urgent=alert, caution=caution, flagged=alert | caution, multi_called=called, rechecked=review,
        attack_type=names, candidate_attack_type=np.where(alert | caution, candidate, ""),
        verification=reason, type_status=type_status, verdict=verdict, route=route,
        action=pd.Series(verdict).map(ACTIONS).to_numpy(),
    )


def choose_thresholds(validation, destination):
    b, benign, peak = (validation[c].to_numpy() for c in ("p_attack", "p_benign", "best"))
    truth = validation.label2.ne("benign").to_numpy()
    clean = ~truth
    code, captures = pd.factorize(validation.loc[truth, "group"])
    capture_count = len(captures)

    def counts(rule):
        alert, caution = masks(b, benign, peak, rule)
        a, c = alert[truth], caution[truth]
        captured = int(np.count_nonzero(np.bincount(code[a | c], minlength=capture_count)))
        alerted = int(np.count_nonzero(np.bincount(code[a], minlength=capture_count)))
        stats = {
            "attack_normal": int(np.count_nonzero(~(a | c))), "attack_caution": int(c.sum()),
            "attack_attack": int(a.sum()), "benign_attack": int(alert[clean].sum()),
            "benign_caution": int(caution[clean].sum()), "capture_missed": capture_count - captured,
            "capture_without_urgent": capture_count - alerted, "all_caution": int(caution.sum()),
            "multi_called": int(np.count_nonzero(b >= rule.low)),
        }
        stats["loss"] = (MISS_COST * stats["attack_normal"] + ATTACK_REVIEW_COST * stats["attack_caution"]
                         + FALSE_URGENT_COST * stats["benign_attack"] + FALSE_REVIEW_COST * stats["benign_caution"])
        return stats

    base = Rule()
    base_stats = counts(base)
    step_grid = set(np.round(np.linspace(0, 1, 101), 3))
    lower = sorted(step_grid | set(np.round(np.arange(.025, .361, .01), 3)))
    upper = sorted(step_grid)
    protected = ("attack_normal", "capture_missed", "capture_without_urgent")
    candidates = []
    for low, atk in product(lower, upper):
        if low >= atk:
            continue
        rule = Rule(low, atk)
        row = counts(rule)
        feasible = all(row[key] <= base_stats[key] for key in protected)
        candidates.append(dict(low=float(low), atk=float(atk), feasible=feasible, **row))
    grid = pd.DataFrame(candidates)
    eligible = grid.loc[grid.feasible].copy()
    eligible["distance_to_example"] = (eligible.low - base.low).abs() + (eligible.atk - base.atk).abs()
    selected = eligible.sort_values(
        ["loss", "attack_normal", "benign_attack", "all_caution", "multi_called", "distance_to_example", "low", "atk"]
    ).iloc[0]
    grid["selected"] = grid.low.eq(selected.low) & grid.atk.eq(selected.atk)
    grid["is_example"] = grid.low.eq(base.low) & grid.atk.eq(base.atk)
    grid.to_csv(destination / "validation_grid.csv", index=False)
    limited = grid.loc[grid.feasible]
    loss_ties = limited.loc[limited.loss.eq(selected.loss)]
    alternatives = grid.set_index(["low", "atk"])
    example_pairs = [(0.05, 0.38), (0.10, 0.38), (0.15, 0.38), (0.16, 0.38), (0.15, 0.50), (0.25, 0.60)]
    study = dict(
        evaluated=len(grid), feasible=len(eligible), protected=protected,
        grid=dict(low_min=min(lower), low_max=max(lower), atk_min=min(upper), atk_max=max(upper),
                  universal_step=.01, extra_low_min=.025, extra_low_max=.355, extra_low_step=.01,
                  equality_allowed=False),
        minimum_loss_pairs=loss_ties[["low", "atk"]].to_dict("records"),
        nearby_selected_lower=[
            {"low": float(row.low), "atk": float(row.atk), "feasible": bool(row.feasible), "loss": int(row.loss)}
            for row in grid.loc[grid.atk.eq(selected.atk) & grid.low.between(selected.low - .025, selected.low + .025)]
            .itertuples(index=False)
        ],
        nearby_selected_upper=[
            {"low": float(row.low), "atk": float(row.atk), "feasible": bool(row.feasible), "loss": int(row.loss)}
            for row in grid.loc[grid.low.eq(selected.low) & grid.atk.between(selected.atk - .05, selected.atk + .05)]
            .itertuples(index=False)
        ],
        loss_weights=dict(attack_normal=MISS_COST, attack_caution=ATTACK_REVIEW_COST,
                          benign_attack=FALSE_URGENT_COST, benign_caution=FALSE_REVIEW_COST),
        objective="Validation window loss with no increase in attack-window misses, attack-capture misses, or attack captures without an urgent verdict, versus the example.",
        validation_example=base_stats,
        validation_selected=grid.loc[grid.selected].iloc[0].to_dict(),
        fixed_alternatives=[{"low": low, "atk": atk, **alternatives.loc[low, atk].to_dict()} for low, atk in example_pairs],
        alternate_cost_sensitivity={},
    )
    for name, costs in {"miss_40": (40, 2, 5, 1), "urgent_10": (20, 2, 10, 1),
                        "review_2": (20, 2, 5, 2), "equal_benign_2": (20, 2, 2, 2)}.items():
        alternate = limited.assign(alternate_loss=np.dot(limited[["attack_normal", "attack_caution", "benign_attack", "benign_caution"]], costs))
        winner = alternate.sort_values(["alternate_loss", "attack_normal", "benign_attack", "all_caution", "multi_called", "low", "atk"]).iloc[0]
        study["alternate_cost_sensitivity"][name] = dict(low=float(winner.low), atk=float(winner.atk),
                                                         validation_cost=int(winner.alternate_loss))
    return Rule(float(selected.low), float(selected.atk)), study


def window_metrics(data):
    attack = data.loc[data.label2.ne("benign")]
    benign = data.loc[data.label2.eq("benign")]
    a_urgent, a_caution, a_flag = (int(attack[k].sum()) for k in ("urgent", "caution", "flagged"))
    b_urgent, b_caution, b_flag = (int(benign[k].sum()) for k in ("urgent", "caution", "flagged"))
    exact = int(attack.attack_type.eq(attack.label2).sum())
    named = int(attack.attack_type.ne("").sum())
    candidates = int(attack.loc[attack.urgent, "candidate_attack_type"].eq(attack.loc[attack.urgent, "label2"]).sum())
    return dict(
        rows=len(data), attack_rows=len(attack), benign_rows=len(benign), missed=len(attack) - a_flag,
        attack_urgent=a_urgent, attack_caution=a_caution, attack_flagged=a_flag,
        benign_urgent=b_urgent, benign_caution=b_caution, benign_flagged=b_flag,
        attack_flagged_recall=ratio(a_flag, len(attack)), attack_urgent_recall=ratio(a_urgent, len(attack)),
        benign_urgent_rate=ratio(b_urgent, len(benign)), benign_flagged_rate=ratio(b_flag, len(benign)),
        urgent_precision=ratio(a_urgent, a_urgent + b_urgent), flagged_precision=ratio(a_flag, a_flag + b_flag),
        caution_windows=a_caution + b_caution, caution_rate=ratio(a_caution + b_caution, len(data)),
        benign_caution_rate=ratio(b_caution, len(benign)), review_benign_share=ratio(b_caution, a_caution + b_caution),
        multi_calls=int(data.multi_called.sum()), multi_call_rate=ratio(data.multi_called.sum(), len(data)),
        rechecked=int(data.rechecked.sum()), attack_type_named=named,
        attack_type_exact=exact, attack_urgent_candidate_exact=candidates,
        attack_type_precision_of_named=ratio(exact, named), attack_type_coverage=ratio(exact, len(attack)),
        attack_type_ambiguous=int(attack.type_status.eq("AMBIGUOUS_ATTACK_TYPE").sum()),
        loss=(MISS_COST * (len(attack) - a_flag) + ATTACK_REVIEW_COST * a_caution + FALSE_URGENT_COST * b_urgent
              + FALSE_REVIEW_COST * b_caution),
    )


def record_metrics(data, keys):
    groups = data.groupby(keys, sort=False)
    rows = groups.agg(truth=("label2", "first"), clear_start=("start", "min"), end=("end", "max"),
                      class_count=("label2", "nunique"))
    if not rows.class_count.eq(1).all():
        raise ValueError("Evaluation record spans multiple labels")
    rows["capture_duration_s"] = (rows.end - rows.clear_start).dt.total_seconds()
    for name in ("flagged", "urgent", "caution"):
        first = data.loc[data[name]].groupby(keys, sort=False).end.min()
        rows[f"{name}_first_s"] = (first - rows.clear_start).dt.total_seconds()
    attack = rows[rows.truth.ne("benign")]
    benign = rows[rows.truth.eq("benign")]
    result = dict(attack_records=len(attack), benign_records=len(benign))
    for name in ("flagged", "urgent", "caution"):
        elapsed = attack[f"{name}_first_s"].dropna()
        benign_count = int(benign[f"{name}_first_s"].notna().sum())
        result.update({
            f"attack_{name}": len(elapsed), f"attack_{name}_recall": ratio(len(elapsed), len(attack)),
            f"attack_{name}_within_10s": int(elapsed.le(10).sum()),
            f"attack_{name}_median_s": float(elapsed.median()) if len(elapsed) else None,
            f"attack_{name}_p95_s": float(elapsed.quantile(.95)) if len(elapsed) else None,
            f"benign_{name}": benign_count, f"benign_{name}_rate": ratio(benign_count, len(benign)),
        })
    result["missed"] = len(attack) - result["attack_flagged"]
    result["without_urgent"] = len(attack) - result["attack_urgent"]
    return result, rows.drop(columns="class_count")


def merged_count(data, mask):
    """Number of same-device intervals joined by overlap or edge contact within a capture."""
    keys = ["group", "device_id"]
    rows = data.loc[mask, [*keys, "start", "end"]].sort_values([*keys, "start", "end"])
    last_end = rows.groupby(keys, sort=False).end.cummax()
    previous = last_end.groupby([rows[k] for k in keys], sort=False).shift()
    return int((previous.isna() | rows.start.gt(previous)).sum())


def burdens(data):
    truth = data.label2.ne("benign")
    return {f"{label}_{status}_merged": merged_count(data, subset & data[status])
            for label, subset in (("attack", truth), ("benign", ~truth))
            for status in ("urgent", "caution", "flagged")}


def expected_calibration_error(p, correct):
    indices = np.minimum((p * 10).astype(int), 9)
    return float(sum(mask.mean() * abs(p[mask].mean() - correct[mask].mean())
                     for i in range(10) if (mask := indices == i).any()))


def confidence(data, rule, partition):
    rows = []
    for k in (0, *WIDTHS):
        subset = data if k == 0 else data.loc[data.k.eq(k)]
        binary = subset.p_attack.to_numpy()
        p = subset[[f"p_{cls}" for cls in LABELS]].to_numpy()
        attack = subset.label2.ne("benign").to_numpy()
        correct = subset.multi_label.eq(subset.label2).to_numpy()
        for condition, in_region in (
            ("all", np.ones(len(subset), dtype=bool)), ("example_middle", (binary >= .15) & (binary < .38)),
            ("selected_middle", (binary >= rule.low) & (binary < rule.atk)),
            ("selected_primary", binary >= rule.atk),
        ):
            for truth_label, truth_filter in (("all", np.ones(len(subset), dtype=bool)), ("benign", ~attack), ("attack", attack)):
                keep = in_region & truth_filter
                sample = subset.loc[keep]
                row = dict(partition=partition, k=k, condition=condition, truth=truth_label, rows=len(sample))
                if not len(sample):
                    rows.append(row)
                    continue
                row.update(
                    multi_argmax_accuracy=float(correct[keep].mean()),
                    multi_argmax_attack=int(sample.multi_label.ne("benign").sum()),
                    p_benign_ge_060=int(sample.p_benign.ge(.60).sum()),
                    best_attack_ge_065=int(sample.best.ge(.65).sum()),
                    promotion_eligible=int((sample.best.ge(.65) & sample.p_benign.lt(.30)).sum()),
                    ambiguous_type=int((sample.best.lt(.45) | sample.gap.lt(.15)).sum()),
                    benign_brier=float(brier_score_loss(~attack[keep], sample.p_benign)),
                    binary_brier=float(brier_score_loss(attack[keep], sample.p_attack)),
                    multi_top_ece10=expected_calibration_error(p[keep].max(axis=1), correct[keep]),
                    benign_ece10=expected_calibration_error(sample.p_benign.to_numpy(), ~attack[keep]),
                )
                for col in ("p_attack", "p_benign", "best", "gap"):
                    q05, q25, q50, q75, q95 = sample[col].quantile((.05, .25, .50, .75, .95))
                    row.update({f"{col}_{k}": float(v) for k, v in zip(("p05", "p25", "p50", "p75", "p95"),
                                                                    (q05, q25, q50, q75, q95))})
                rows.append(row)
    return rows


def model_metrics(data, partition):
    rows = []
    for k in WIDTHS:
        part = data.loc[data.k.eq(k)]
        y = part.label2.ne("benign").to_numpy()
        rows.append(dict(
            partition=partition, k=k, rows=len(part), attack_rows=int(y.sum()),
            binary_macro_f1=float(f1_score(y, part.p_attack.ge(.50), average="macro")),
            binary_roc_auc=float(roc_auc_score(y, part.p_attack)), binary_pr_auc=float(average_precision_score(y, part.p_attack)),
            binary_brier=float(brier_score_loss(y, part.p_attack)),
            multi_macro_f1=float(f1_score(part.label2, part.multi_label, average="macro")),
            benign_roc_auc=float(roc_auc_score(~y, part.p_benign)),
            multi_benign_brier=float(brier_score_loss(~y, part.p_benign)),
        ))
    return rows


def run_metrics(data, rule, destination, part):
    methods, by_k, by_class, by_class_k, by_record, routes = {}, [], [], [], [], []
    for policy in POLICIES:
        out = decisions(data, policy, Rule() if policy == "example" else rule)
        wm = window_metrics(out)
        capture, _ = record_metrics(out, ["group"])
        device, records = record_metrics(out, ["group", "device_id"])
        records["policy"] = policy
        by_record.append(records.reset_index())
        methods[policy] = dict(windows=wm, captures=capture, device_records=device, merged=burdens(out))
        routes.append(out.groupby(["k", "label2", "verdict", "route", "verification", "type_status"],
                                  observed=True, sort=True).size().rename("rows").reset_index().assign(policy=policy))
        for k in WIDTHS:
            sub = out.loc[out.k.eq(k)]
            k_record, _ = record_metrics(sub, ["group", "device_id"])
            by_k.append(dict(policy=policy, k=k, **window_metrics(sub), **burdens(sub),
                             **{f"device_{name}": value for name, value in k_record.items()}))
            for label, label_rows in sub.groupby("label2"):
                by_class_k.append(dict(policy=policy, k=k, label=label, **window_metrics(label_rows)))
        for label in LABELS:
            sub = out.loc[out.label2.eq(label)]
            class_captures, _ = record_metrics(sub, ["group"])
            by_class.append(dict(policy=policy, label=label, **window_metrics(sub),
                                 **{f"capture_{name}": value for name, value in class_captures.items()}))
    pd.DataFrame(by_k).to_csv(destination / f"{part}_by_k.csv", index=False)
    pd.DataFrame(by_class).to_csv(destination / f"{part}_by_class.csv", index=False)
    pd.DataFrame(by_class_k).to_csv(destination / f"{part}_by_k_and_class.csv", index=False)
    pd.concat(routes, ignore_index=True).to_csv(destination / f"{part}_routes.csv", index=False)
    pd.concat(by_record, ignore_index=True).to_csv(destination / f"{part}_by_device_record.csv.gz", index=False,
                                                    compression={"method": "gzip", "mtime": 0})
    return methods


def run(destination):
    validation = read_scores(destination / "validation_scores.csv.gz")
    rule, threshold = choose_thresholds(validation, destination)
    policy = {"example": asdict(Rule()), "selected": asdict(rule), "selection": threshold}
    save_json(destination / "locked_policy.json", policy)
    print(f"Locked policy before test metrics: {rule}. {threshold['evaluated']} candidates, "
          f"{threshold['feasible']} feasible.", flush=True)
    test = read_scores(destination / "test_scores.csv.gz")
    if set(validation.group) & set(test.group):
        raise ValueError("Validation and test overlap")
    results = {name: run_metrics(data, rule, destination, name)
               for name, data in (("validation", validation), ("test", test))}
    audit = pd.DataFrame(confidence(validation, rule, "validation") + confidence(test, rule, "test"))
    audit.to_csv(destination / "score_confidence.csv", index=False)
    pd.DataFrame(model_metrics(validation, "validation") + model_metrics(test, "test")).to_csv(
        destination / "model_metrics_by_k.csv", index=False
    )
    pd.crosstab([test.k, test.label2], test.multi_label).to_csv(destination / "test_multi_confusion.csv")
    save_json(destination / "summary.json", {"policies": policy, **results})
    print("Test metrics and score audit are ready.", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="Existing fresh train.py output directory")
    args = parser.parse_args()
    run(args.output)
