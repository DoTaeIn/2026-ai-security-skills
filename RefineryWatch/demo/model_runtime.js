/* Portable inference for the scikit-learn decision trees bundled with this replay. */
const RefineryInference = (() => {
  function probabilities(tree, features) {
    let index = 0;
    while (tree.nodes[index].length === 4) {
      const [feature, threshold, left, right] = tree.nodes[index];
      const value = Math.fround(features[feature] ?? tree.medians[feature]);
      index = value <= threshold ? left : right;
    }
    return Object.fromEntries(tree.classes.map((label, i) => [label, tree.nodes[index][0][i]]));
  }

  function evaluate(bundle, record, k, policy = bundle.policy) {
    const features = bundle.rows[record];
    if (!features || bundle.widths[record] !== k) {
      throw new Error("The observation is missing or its model width is incorrect.");
    }
    const score = probabilities(bundle.models["B" + k], features).attack;
    const result = {
      p_attack: score, p_benign: null, best: null, gap: null, multi_called: false,
      attack_type: "", candidate_attack_type: "", attack_scores: null,
      verdict: "NORMAL", verification: "VERIFIED_NORMAL", route: "B_CLEAR", action: "ALLOW"
    };
    if (score < policy.low) return result;

    const multi = probabilities(bundle.models["M" + k], features);
    const attacks = Object.entries(multi)
      .filter(([label]) => label !== "benign")
      .sort((a, b) => b[1] - a[1]);
    const [label, best] = attacks[0];
    const gap = best - attacks[1][1];
    Object.assign(result, {
      p_benign: multi.benign, best, gap, multi_called: true, attack_scores: multi,
      route: score >= policy.atk ? "B_PRIMARY_ATTACK" : "M_RECHECK"
    });
    if (score >= policy.atk) {
      result.verification = best < policy.type_min || gap < policy.type_gap
        ? "AMBIGUOUS_ATTACK_TYPE" : "VERIFIED_ATTACK";
    } else if (multi.benign >= policy.benign_safe && best < policy.strong_attack) {
      result.verification = "REVERIFIED_NORMAL";
      return result;
    } else if (best >= policy.strong_attack && multi.benign < policy.benign_cap) {
      result.verification = "REVERIFIED_ATTACK";
    } else {
      return Object.assign(result, {
        verdict: "CAUTION", candidate_attack_type: label,
        verification: "CAUTION_PENDING_ADMIN_REVIEW", action: "SIMULATED_TEMP_HOLD"
      });
    }
    return Object.assign(result, {
      verdict: "ATTACK", candidate_attack_type: label,
      attack_type: result.verification === "AMBIGUOUS_ATTACK_TYPE" ? "" : label,
      action: "SIMULATED_BLOCK_AND_ALERT"
    });
  }
  return { evaluate, probabilities };
})();
if (typeof module !== "undefined" && module.exports) module.exports = RefineryInference;
