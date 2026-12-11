/* Compare the JS classifier and conditional M call with the recorded Python result for each frame. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const runtime = require("./model_runtime.js");
const dir = process.argv[2] || path.join(__dirname, "../experiment/results");
const read = name => JSON.parse(fs.readFileSync(path.join(dir, name), "utf8"));
const replay = read("replay.json");
const bundle = read("browser_bundle.json");
const near = (a, b) => assert.ok(Math.abs(a - b) <= 1e-12, `${a} differs from ${b}`);
assert.deepEqual(bundle.policy, replay.policies.selected);
const widths = new Set();
let frameCount = 0;
for (const panel of [...replay.traces, ...(replay.width_comparisons || [])]) {
  for (const frame of panel.frames) {
    const actual = runtime.evaluate(bundle, frame.csv_record, frame.k);
    widths.add(frame.k);
    ++frameCount;
    for (const key of ["action", "route", "verdict", "verification", "attack_type", "candidate_attack_type"]) {
      assert.equal(actual[key], frame[key] ?? "", `${frame.csv_record} / ${key}`);
    }
    near(actual.p_attack, frame.binary_prob);
    assert.equal(actual.multi_called, frame.multi_probs !== null);
    if (actual.multi_called) {
      for (const label of replay.label_order) near(actual.attack_scores[label], frame.multi_probs[label]);
    } else {
      assert.equal(actual.attack_scores, null);
    }
    const feature = bundle.features.indexOf("network_packets_all_count");
    assert.equal(bundle.rows[frame.csv_record][feature], frame.packet_count);
  }
}
console.log(`Verified ${frameCount} model decisions and conditional scores across ${widths.size} window widths.`);
