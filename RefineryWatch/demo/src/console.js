"use strict";

const byId = (id) => document.getElementById(id);
const setText = (id, value) => { byId(id).textContent = value; };
const escapeHtml = (value) => String(value).replace(/[&<>"']/g, (letter) => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
})[letter]);
const score = (value) => Number.isFinite(value) ? `${(value * 100).toFixed(2)}%` : "—";
const count = (value) => Number.isFinite(value) ? new Intl.NumberFormat("en").format(value) : "—";
const packetCount = (value) => `${count(value)} ${value === 1 ? "packet" : "packets"}`;
const upper = (value) => String(value || "").toUpperCase();
const label = (value) => value ? upper(value).replaceAll("_", " ") : "—";
const seconds = (value) => `${value} s`;

const verdicts = {
  NORMAL: { title: "Normal", short: "Normal", symbol: "✓", color: "#b5e796" },
  CAUTION: { title: "Hold for review", short: "Hold", symbol: "!", color: "#f9c975" },
  ATTACK: { title: "Urgent alert", short: "Urgent", symbol: "!", color: "#ffa19a" },
  ERROR: { title: "Telemetry unavailable", short: "No data", symbol: "–", color: "#a8cdf4" },
};
const assets = {
  crude: { x: 20, w: 160, name: "Crude receipt & storage", detail: "Receive crude by sea and pump it from tanks to CDU 1." },
  preheat: { x: 220, w: 150, name: "Preheat & desalting", detail: "Warm the crude, then remove salt and water." },
  heater: { x: 400, w: 150, name: "Fired heater", detail: "Heat the treated crude before it enters the column." },
  distill: { x: 580, w: 160, name: "Atmospheric distillation", detail: "Separate the heated crude into cuts by boiling range." },
  product: { x: 780, w: 200, name: "Product storage & shipping", detail: "Hold the cuts for downstream processing or transfer." },
  control: { x: 30, w: 310, name: "Control room", detail: "Operator HMI, DCS, engineering workstation and historian." },
  collector: { x: 370, w: 250, name: "Read-only collector", detail: "Feeds copied network features into the monitoring models." },
  safety: { x: 650, w: 320, name: "Independent safety systems", detail: "SIS, emergency shutdown and fire/gas remain independent." }
};
const processAssets = ["crude", "preheat", "heater", "distill", "product"];
const kindAssets = {
  normal: "crude", clear_normal: "crude", verified_normal: "crude", direct_normal: "crude",
  reverified_normal: "preheat", recheck_normal: "preheat",
  caution: "heater", hold: "heater", caution_benign: "heater", caution_attack: "heater",
  attack: "distill", primary_attack: "distill", ambiguous_attack_type: "distill",
  reverified_attack: "preheat", rescued_attack: "preheat",
  false_positive: "product", false_urgent: "product", false_alarm: "product",
  missed_attack: "product", missed: "product", miss: "product", false_negative: "product",
};
const outage = {
  id: "illustrated-outage", kind: "outage", title: "Telemetry unavailable (illustration)",
  synthetic: true, k: null, focus_index: 0, asset: "collector",
  frames: [{ status: "ERROR", synthetic: true }]
};

const nodes = [...document.querySelectorAll("[data-asset]")];
const canvas = byId("plant-drawing");
const motion = matchMedia("(prefers-reduced-motion: reduce)");
const dialogs = ["sources", "scores", "log"];
const state = {
  cases: [], models: null, policy: null, caseIndex: 0, position: 0,
  selected: "heater", timer: null, animation: 0, playStart: 0, actions: new Map(), events: [], showTruth: false,
};

function direction(route) {
  const angle = Math.atan2(route[1][1] - route[0][1], route[1][0] - route[0][0]);
  return [Math.cos(angle), Math.sin(angle)];
}

function drawPlant(phase = 0) {
  const scale = Math.min(devicePixelRatio || 1, 2);
  const width = canvas.clientWidth;
  const height = canvas.clientHeight;
  if (width === 0 || height === 0) return;
  if (canvas.width !== Math.round(width * scale) || canvas.height !== Math.round(height * scale)) {
    canvas.width = Math.round(width * scale);
    canvas.height = Math.round(height * scale);
  }
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  ctx.setTransform(canvas.width / 1000, 0, 0, canvas.height / 344, 0, 0);
  ctx.clearRect(0, 0, 1000, 344);
  ctx.lineCap = "round";
  ctx.lineJoin = "round";

  function path(points, stroke, size = 1, dash = []) {
    ctx.beginPath();
    ctx.moveTo(...points[0]);
    for (const point of points.slice(1)) ctx.lineTo(...point);
    ctx.strokeStyle = stroke;
    ctx.lineWidth = size;
    ctx.setLineDash(dash);
    ctx.stroke();
    ctx.setLineDash([]);
  }

  function box(x, y, w, h, fill, border, corner = 7) {
    ctx.beginPath();
    ctx.roundRect(x, y, w, h, corner);
    ctx.fillStyle = fill;
    ctx.fill();
    ctx.strokeStyle = border;
    ctx.lineWidth = 1;
    ctx.stroke();
  }

  function ellipse(x, y, rx, ry, fill, border) {
    ctx.beginPath();
    ctx.ellipse(x, y, rx, ry, 0, 0, Math.PI * 2);
    ctx.fillStyle = fill;
    ctx.fill();
    ctx.strokeStyle = border;
    ctx.lineWidth = 1.2;
    ctx.stroke();
  }

  function dot(x, y, radius, fill) {
    ctx.beginPath();
    ctx.arc(x, y, radius, 0, Math.PI * 2);
    ctx.fillStyle = fill;
    ctx.fill();
  }

  function arrow(x, y, dx, dy, color, size = 5) {
    path([[x - dx * size + dy * size * .65, y - dy * size - dx * size * .65],
      [x, y], [x - dx * size - dy * size * .65, y - dy * size + dx * size * .65]], color, 1.6);
  }

  function signal(paths, color, style, capacity = false) {
    path(paths, color, 1.35, style);
    if (!capacity) return;
    const [dx, dy] = direction(paths.slice(-2));
    arrow(...paths.at(-1), dx, dy, color);
  }

  function tank(x, y, w, h) {
    box(x, y, w, h, "#253331", "#aabbac", 3);
    ellipse(x + w / 2, y + h, w / 2, 4.8, "#253331", "#aabbac");
    ellipse(x + w / 2, y, w / 2, 4.8, "#44544a", "#aabbac");
    path([[x + 3, y + h - 8], [x + w - 3, y + h - 8]], "#718676", 1);
  }

  function tower(x, y, w, h) {
    ctx.beginPath();
    ctx.moveTo(x + 4, y + 8);
    ctx.quadraticCurveTo(x + w / 2, y - 6, x + w - 4, y + 8);
    ctx.lineTo(x + w, y + h);
    ctx.lineTo(x, y + h);
    ctx.closePath();
    ctx.fillStyle = "#283834";
    ctx.fill();
    ctx.lineWidth = 1.4;
    ctx.strokeStyle = "#a8c1a6";
    ctx.stroke();
    for (let level = y + 16; level < y + h; level += 10) path([[x + 4, level], [x + w - 4, level]], "#819d81");
    path([[x + w + 5, y + 17], [x + w + 5, y + h]], "#5f7569");
  }

  box(0, 0, 1000, 344, "#141d1e", "#141d1e", 0);
  for (let x = 0; x < 1000; x += 20) path([[x, 0], [x, 344]], "#1d2829");
  for (let y = 0; y < 344; y += 20) path([[0, y], [1000, y]], "#1d2829");
  box(203, 22, 553, 193, "#1b2725", "#6e9273", 10);

  processAssets.forEach((key) => {
    const { x, w } = assets[key];
    box(x, 50, w, 148, "#222f2e", key === "crude" || key === "product" ? "#8f7958" : "#526c5b");
  });

  const processY = 107;
  path([[18, processY], [980, processY]], "#614b33", 6);
  path([[18, processY], [980, processY]], "#d6a765", 2.1, [12, 3]);
  for (const x of [201, 388, 568, 761]) arrow(x + 5, processY, 1, 0, "#f2c789", 7);
  if (phase) for (let x = 18 + phase % 85; x < 978; x += 85) dot(x, processY, 2.7, "#f9d39b");

  tank(52, 91, 29, 35);
  tank(88, 85, 32, 41);
  ellipse(143, 109, 13, 13, "#293834", "#aabbac");
  path([[139, 104], [148, 109], [139, 114], [139, 104]], "#c0d1bd", 1.2);
  ellipse(270, 106, 20, 20, "#2e3e36", "#aabbac");
  path([[256, 92], [284, 120]], "#aabbac", 1.4);
  path([[256, 120], [284, 92]], "#aabbac", 1.4);
  box(303, 88, 38, 36, "#34453b", "#aabbac", 14);
  path([[312, 91], [312, 121]], "#7f947f", 1);
  path([[330, 91], [330, 121]], "#7f947f", 1);
  box(454, 82, 42, 49, "#473831", "#d0a178", 4);
  path([[490, 82], [490, 75], [483, 75], [483, 82]], "#bc917c", 1.2);
  ctx.beginPath();
  ctx.moveTo(476, 91);
  ctx.bezierCurveTo(472, 103, 463, 108, 472, 119);
  ctx.bezierCurveTo(484, 117, 485, 103, 476, 91);
  ctx.fillStyle = "#eb986b";
  ctx.fill();
  tower(619, 72, 29, 62);
  tower(665, 91, 19, 43);
  signal([[686, 104], [705, 104], [705, 93], [727, 93]], "#b89062", [], true);
  tank(806, 85, 31, 41);
  tank(843, 89, 31, 37);
  tank(880, 96, 28, 30);
  path([[923, 91], [955, 91], [955, 128], [923, 128]], "#b99d73", 1.1);
  for (const y of [92, 110, 128]) ellipse(939, y, 3.7, 3.7, "#574631", "#d6b883");

  const control = "#a6b99d";
  const safety = "#c98d83";
  const telemetry = "#7ccccc";
  signal([[285, 199], [285, 225], [180, 225], [180, 260]], control, [2, 4]);
  signal([[455, 199], [455, 225], [285, 225]], control, [2, 4]);
  signal([[633, 199], [633, 225], [455, 225]], control, [2, 4]);
  signal([[505, 199], [505, 236], [813, 236], [813, 260]], safety, [5, 3]);
  signal([[688, 199], [688, 236]], safety, [5, 3]);
  signal([[340, 286], [370, 286]], telemetry, [5, 3], true);
  processAssets.forEach((key) => {
    const { x, w } = assets[key];
    const sourceX = x + w / 2;
    signal([[sourceX, 199], [sourceX, 249], [497, 249]], "#426e6b", [2, 5]);
  });
  signal([[497, 249], [497, 260]], telemetry, [4, 3], true);

  for (const key of ["control", "collector", "safety"]) {
    const { x, w } = assets[key];
    box(x, 260, w, 59, "#202d2c", key === "collector" ? "#527a79" : "#4e645e");
    if (key === "control") {
      box(x + 10, 279, 16, 11, "#364944", "#b2c6ad", 2);
      path([[x + 18, 291], [x + 18, 295]], "#b2c6ad");
      path([[x + 14, 295], [x + 22, 295]], "#b2c6ad");
    } else if (key === "collector") {
      for (const y of [278, 285, 292]) {
        box(x + 10, y, 16, 5, "#365456", "#83c3c1", 1);
        dot(x + 23, y + 2.5, .9, telemetry);
      }
    } else {
      path([[x + 10, 279], [x + 18, 277], [x + 26, 279], [x + 25, 288],
        [x + 18, 296], [x + 11, 288], [x + 10, 279]], "#d5a299", 1.3);
      path([[x + 18, 282], [x + 18, 290]], "#d5a299", 1.3);
    }
  }

  const current = activeFrame();
  const key = activeAsset();
  const color = verdicts[current?.decision.verdict || "ERROR"].color;
  const { x, w } = assets[key];
  if (key === "collector") {
    path([[x + 8, 265], [x + w - 8, 265]], color);
    dot(x + w - 15, 275, 4, color);
    return;
  }

  const sourceX = x + w / 2;
  const route = [[sourceX, 198], [sourceX, 249], [497, 249], [497, 260]];
  signal(route, telemetry, [5, 3], true);
  dot(sourceX, 198, 4, color);
  dot(x + w - 15, 65, 6, color);
  ellipse(x + w - 15, 65, 10, 10, "#10171900", color);
  if (phase) {
    let position = phase % (62 + Math.abs(497 - sourceX));
    for (let index = 0; index < route.length - 1; index += 1) {
      const [ax, ay] = route[index];
      const [bx, by] = route[index + 1];
      const length = Math.hypot(bx - ax, by - ay);
      if (length > 0 && position <= length) {
        dot(ax + ((bx - ax) * position) / length, ay + ((by - ay) * position) / length, 3.1, "#bdf2e9");
        break;
      }
      position -= length;
    }
  }
}

function currentCase() { return state.cases[state.caseIndex]; }
function activeFrame() { return currentCase()?.frames[state.position]; }
function activeAsset() { return currentCase()?.asset || "heater"; }
function actionKey() { return `${currentCase().id}:${state.position}`; }

function chooseAsset(trace, index) {
  if (trace.asset && processAssets.includes(trace.asset)) return trace.asset;
  const kind = String(trace.kind || "").toLowerCase().replaceAll("-", "_");
  return kindAssets[kind] || processAssets[index % processAssets.length];
}

function getDecision(row, k) {
  try {
    return RefineryInference.evaluate(state.models, row.csv_record, k, state.policy);
  } catch (error) {
    console.error("Embedded inference failed", row.csv_record, error);
    return { verdict: "ERROR", browserError: true };
  }
}

function prepareDataset() {
  const payload = window.REFINERY_TRACES;
  if (!payload?.traces?.length || typeof RefineryInference === "undefined") return false;
  try {
    state.models = JSON.parse(byId("embedded-models").textContent);
  } catch (error) {
    console.error("Embedded model bundle is unreadable", error);
    return false;
  }
  state.policy = payload.policies?.selected || state.models.policy;
  if (!state.policy) return false;
  const comparisons = (payload.width_comparisons || []).map((trace) => ({
    ...trace, title: "Same-start windows · Compare 1–10 s",
    comparison: true, kind: "comparison", asset: "distill", focus_index: 0
  }));
  state.cases = [...payload.traces, ...comparisons].map((trace, index) => {
    const k = Number(trace.k || trace.frames?.[0]?.k);
    const frames = trace.frames.map((row) => ({ ...row, k: Number(row.k || k), decision: getDecision(row, Number(row.k || k)) }));
    return { ...trace, k, asset: chooseAsset(trace, index), frames };
  }).filter((trace) => trace.frames.length);
  if (state.cases.length === 0) return false;
  state.cases.push({
    ...outage,
    frames: [{ ...outage.frames[0], decision: { verdict: "ERROR" } }]
  });
  return true;
}

function renderCaseList() {
  const picker = byId("scenario");
  state.cases.forEach((trace, index) => {
    const option = document.createElement("option");
    option.value = index;
    option.textContent = trace.title || label(trace.kind);
    picker.append(option);
  });
  picker.disabled = false;
  const hold = state.cases.findIndex((trace) => trace.frames[trace.focus_index]?.decision.verdict === "CAUTION");
  chooseCase(hold === -1 ? 0 : hold);
}

function chooseCase(index) {
  pause();
  state.caseIndex = index;
  const trace = currentCase();
  state.position = Math.max(0, Math.min(Number(trace.focus_index) || 0, trace.frames.length - 1));
  state.selected = activeAsset();
  state.showTruth = false;
  byId("scenario").value = index;
  renderTimeline();
  render();
  const viewport = document.querySelector(".map-scroll");
  const location = nodes.find((node) => node.dataset.asset === activeAsset());
  if (location && viewport.scrollWidth > viewport.clientWidth) {
    viewport.scrollLeft = Math.max(0, location.offsetLeft + (location.offsetWidth - viewport.clientWidth) / 2);
  }
}

function jump(index) {
  state.position = Math.min(Math.max(0, index), currentCase().frames.length - 1);
  render();
}

function renderTimeline() {
  const timeline = byId("timeline");
  timeline.replaceChildren();
  const trace = currentCase();
  setText("timeline-description", trace.synthetic ? "Illustrated collector outage."
    : trace.comparison ? "Same recorded start · Overlapping windows at different lengths."
      : "Consecutive records at the same window length.");
  trace.frames.forEach((frame, index) => {
    const status = verdicts[frame.decision.verdict] || verdicts.ERROR;
    const tick = document.createElement("button");
    tick.type = "button";
    tick.className = "tick";
    tick.dataset.state = frame.decision.verdict;
    tick.dataset.index = index;
    const position = trace.comparison ? `${frame.k} s window` : `Window ${index + 1}`;
    tick.setAttribute("aria-label", `${position}, ${status.title}`);
    tick.title = `${position} · ${status.title}`;
    const timeLabel = trace.comparison ? `${frame.k} s` : String(index + 1).padStart(2, "0");
    tick.innerHTML = `<span>${timeLabel}</span><span class="mini">${status.short}</span>`;
    timeline.append(tick);
  });
}

function verdictNote(decision) {
  if (decision.verdict === "ERROR") {
    return decision.browserError ? "The embedded model could not evaluate this row." : "Illustrated feed outage · Inference skipped";
  }
  if (decision.verdict === "NORMAL") return "Monitoring log only · No operator action";
  if (decision.verdict === "CAUTION") return "Simulated temporary hold · Review required";
  return "Simulated urgent notification · Acknowledge";
}

function binaryRoute(decision) {
  if (decision.verdict === "ERROR") return "No binary output for this window.";
  const policy = state.policy;
  if (decision.p_attack < policy.low) return `Below ${score(policy.low)} · Multiclass skipped`;
  if (decision.p_attack >= policy.atk) return `At or above ${score(policy.atk)} · Attack branch`;
  return `${score(policy.low)} to below ${score(policy.atk)} · Send for recheck`;
}

function multiRoute(decision) {
  if (!decision.multi_called) return "No multiclass inference for this window.";
  if (decision.verdict === "CAUTION") return `Candidate type · ${label(decision.candidate_attack_type)}`;
  if (decision.verdict === "NORMAL") return "Normal after multiclass recheck.";
  if (decision.verification === "AMBIGUOUS_ATTACK_TYPE") return `Type uncertain · ${label(decision.candidate_attack_type)}`;
  return `Model type estimate · ${label(decision.attack_type || decision.candidate_attack_type)}`;
}

function modelError(trace, decision) {
  const { true_label } = trace;
  if (decision.verdict === "ATTACK" && true_label === "benign") return "False urgent alert";
  if (decision.verdict === "NORMAL" && true_label !== "benign") return "Missed attack window";
  if (decision.attack_type && decision.attack_type !== true_label) return "Incorrect type estimate";
  return "";
}

function renderTruth() {
  const trace = currentCase();
  const toggle = byId("truth-toggle");
  const reference = byId("reference-label");
  toggle.hidden = Boolean(trace.synthetic);
  toggle.setAttribute("aria-expanded", String(state.showTruth));
  toggle.textContent = state.showTruth ? "Hide label" : "Reveal label";
  reference.hidden = !state.showTruth && !trace.synthetic;
  if (trace.synthetic) {
    reference.textContent = "Illustrated failure state";
  } else if (state.showTruth) {
    const error = modelError(trace, activeFrame().decision);
    reference.innerHTML = `Dataset label <strong>${escapeHtml(label(trace.true_label))}</strong>${error ? ` · <strong class="model-error">${escapeHtml(error)}</strong>` : ""}`;
  } else {
    reference.textContent = "";
  }
}

function render() {
  const trace = currentCase();
  const frame = activeFrame();
  const decision = frame.decision;
  const status = verdicts[decision.verdict] || verdicts.ERROR;
  byId("workspace").dataset.state = decision.verdict;
  const description = trace.synthetic ? "Illustrated outage · No measured window" : trace.comparison
    ? `${seconds(frame.k)} duration · Same recorded start`
    : `Window ${state.position + 1} of ${trace.frames.length} · ${seconds(frame.k)} duration`;
  setText("window-description", description);
  setText("verdict-symbol", status.symbol);
  setText("verdict-title", status.title);
  setText("verdict-note", verdictNote(decision));
  setText("binary-model", trace.synthetic ? "Binary gate" : `binary_${frame.k}s`);
  setText("binary-score", score(decision.p_attack));
  setText("binary-route", binaryRoute(decision));
  byId("binary-step").dataset.idle = String(decision.verdict === "ERROR");

  setText("multi-model", trace.synthetic ? "Multiclass check" : `multi_${frame.k}s`);
  byId("multi-step").dataset.idle = String(!decision.multi_called);
  setText("multi-score", decision.multi_called ? "8 classes" : "Skipped");
  setText("multi-route", multiRoute(decision));
  byId("multi-summary").hidden = !decision.multi_called;
  if (decision.multi_called) {
    const rankedAttacks = Object.entries(decision.attack_scores).filter(([name]) => name !== "benign");
    const [topAttack] = rankedAttacks.reduce((top, candidate) => candidate[1] > top[1] ? candidate : top);
    const candidate = label(decision.candidate_attack_type || decision.attack_type || topAttack);
    setText("multi-summary", `BENIGN ${score(decision.p_benign)} · ${candidate} ${score(decision.best)}`);
  }

  const selected = assets[state.selected];
  byId("asset-note").innerHTML = `<strong>${escapeHtml(selected.name)}</strong> · ${escapeHtml(selected.detail)}`;
  for (const node of nodes) {
    const active = node.dataset.asset === activeAsset();
    const inspected = node.dataset.asset === state.selected;
    node.dataset.active = String(active);
    node.dataset.selected = String(inspected);
    node.setAttribute("aria-pressed", String(inspected));
    node.title = active ? `Replay location · ${status.title}` : assets[node.dataset.asset].detail;
  }
  [...byId("timeline").children].forEach((tick, index) => {
    if (index === state.position) tick.setAttribute("aria-current", "step");
    else tick.removeAttribute("aria-current");
  });
  byId("previous").disabled = state.position === 0;
  byId("next").disabled = state.position === trace.frames.length - 1;
  byId("restart").disabled = trace.frames.length < 2;
  byId("play").disabled = trace.frames.length < 2;
  byId("speed").disabled = trace.frames.length < 2;
  setText("trace-meta", trace.synthetic ? "No DataSense record used" :
    `Test row ${frame.csv_record} · ${packetCount(frame.packet_count)}`);
  renderTruth();
  renderOperator();
  drawPlant();
}

function renderOperator() {
  const { decision } = activeFrame();
  const action = state.actions.get(actionKey()) || {};
  let summary = "No action required for this window.";
  let tag = "Simulation";
  if (decision.verdict === "CAUTION") summary = "Review this simulated hold before choosing a disposition.";
  if (decision.verdict === "ATTACK") summary = "Acknowledge the urgent notification after reviewing the evidence.";
  if (decision.verdict === "ERROR") summary = "Check the replay feed and acknowledge the missing data.";
  if (action.acknowledged) {
    tag = "Acknowledged";
    summary = decision.verdict === "CAUTION"
      ? "Alert acknowledged. Choose whether to release or escalate the hold."
      : "Notification acknowledged in this replay.";
  }
  if (action.disposition === "release") { summary = "Operator released the simulated hold."; tag = "Released"; }
  if (action.disposition === "escalate") { summary = "Operator escalated the simulated hold to the security team."; tag = "Escalated"; }

  byId("operator-actions").hidden = decision.verdict === "NORMAL";
  byId("ack").disabled = decision.verdict === "NORMAL" || Boolean(action.acknowledged) || Boolean(action.disposition);
  const canResolve = decision.verdict === "CAUTION" && !action.disposition;
  byId("release").hidden = decision.verdict !== "CAUTION";
  byId("escalate").hidden = decision.verdict !== "CAUTION";
  byId("release").disabled = !canResolve;
  byId("escalate").disabled = !canResolve;
  setText("operator-summary", summary);
  setText("operator-tag", tag);
  setText("log-count", `(${state.events.length})`);
}

function recordAction(kind) {
  const trace = currentCase();
  const key = actionKey();
  const action = state.actions.get(key) || {};
  if (kind === "ack") action.acknowledged = true;
  else action.disposition = kind;
  state.actions.set(key, action);
  state.events.push({
    title: trace.title,
    position: state.position + 1,
    text: {
      ack: "Acknowledged notification",
      release: "Released simulated hold",
      escalate: "Escalated simulated hold"
    }[kind]
  });
  renderOperator();
}

function renderScores() {
  const trace = currentCase();
  const row = activeFrame();
  const decision = row.decision;
  if (decision.verdict === "ERROR") {
    setText("scores-content", verdictNote(decision));
    return;
  }
  const policy = state.policy;
  const data = [
    ["CSV record", row.csv_record],
    ["Window length", seconds(row.k)], ["Packet count", count(row.packet_count)],
    ["Binary attack score", score(decision.p_attack)], ["Gate low / attack cutoffs", `${score(policy.low)} / ${score(policy.atk)}`],
    ["Verification", label(decision.verification)], ["Policy action", label(decision.action)]
  ];
  if (state.showTruth) {
    data.push(["Dataset label", label(trace.true_label)]);
    const error = modelError(trace, decision);
    if (error) data.push(["Dataset comparison", error]);
  }
  const hasCapture = trace.capture_id !== undefined && trace.capture_id !== "";
  if (hasCapture) data.push(["Capture ID", trace.capture_id]);
  if (trace.device) data.push(["Dataset device", trace.device]);
  if (trace.fold !== undefined) data.push(["Test fold", trace.fold]);
  if (row.timestamp_start !== undefined && row.timestamp_end !== undefined) {
    data.push(["Recorded start", row.timestamp_start], ["Recorded end", row.timestamp_end]);
  }
  if (decision.multi_called) {
    data.push(["Top attack gap", score(decision.gap)]);
  }

  const metrics = `<dl class="evidence-summary">${data.map(([name, value]) =>
    `<div><dt>${escapeHtml(name)}</dt><dd>${escapeHtml(value)}</dd></div>`).join("")}</dl>`;
  let multi = "<p>Multiclass inference was skipped for this window.</p>";
  if (decision.multi_called && decision.attack_scores && typeof decision.attack_scores === "object") {
    const entries = [["BENIGN", decision.p_benign], ...Object.entries(decision.attack_scores)
      .filter(([name]) => upper(name) !== "BENIGN")
      .sort((left, right) => right[1] - left[1])];
    const bars = entries.map(([name, probability]) =>
      `<div class="bar-row"><span>${escapeHtml(label(name))}</span><meter min="0" max="1" value="${Number(probability)}" aria-label="${escapeHtml(label(name))} score"></meter><b>${score(probability)}</b></div>`).join("");
    multi = `<h3>Multiclass scores</h3>${bars}<p>Recheck uses a benign floor of ${score(policy.benign_safe)} and a strong attack score of ${score(policy.strong_attack)} with BENIGN below ${score(policy.benign_cap)}. Primary alerts also use the minimum attack score and type gap of ${score(policy.type_min)} and ${score(policy.type_gap)}.</p>`;
  }
  byId("scores-content").innerHTML = metrics + multi;
}

function renderLog() {
  if (state.events.length === 0) {
    setText("log-content", "No operator actions have been logged in this session.");
    return;
  }
  byId("log-content").innerHTML = `<ol class="log">${state.events.map((event) =>
    `<li><strong>${escapeHtml(event.text)}</strong> · ${escapeHtml(event.title)} · window ${event.position}</li>`).join("")}</ol>`;
}

function animate(now) {
  if (!state.timer) return;
  drawPlant((now - state.playStart) / 12);
  state.animation = requestAnimationFrame(animate);
}

function pause() {
  if (state.timer !== null) clearInterval(state.timer);
  state.timer = null;
  if (state.animation) cancelAnimationFrame(state.animation);
  state.animation = 0;
  setText("play", "▶  Play");
  if (!byId("ready").hidden) drawPlant();
}

function play() {
  const trace = currentCase();
  if (state.position >= trace.frames.length - 1) jump(0);
  const speed = Number(byId("speed").value);
  state.timer = setInterval(() => {
    jump(state.position + 1);
    if (state.position >= trace.frames.length - 1) pause();
  }, 1200 / speed);
  state.playStart = performance.now();
  if (!motion.matches) state.animation = requestAnimationFrame(animate);
  setText("play", "Ⅱ  Pause");
}

function attach() {
  for (const name of dialogs) {
    const dialog = byId(name);
    byId(`${name}-open`).addEventListener("click", () => {
      pause();
      if (name === "scores") renderScores();
      if (name === "log") renderLog();
      dialog.showModal();
    });
    dialog.querySelector("[data-close]").addEventListener("click", () => dialog.close());
  }
  if (!prepareDataset()) {
    byId("empty").hidden = false;
    return;
  }
  byId("ready").hidden = false;
  byId("scenario").addEventListener("change", (event) => chooseCase(Number(event.target.value)));
  byId("truth-toggle").addEventListener("click", () => {
    pause();
    state.showTruth = !state.showTruth;
    renderTruth();
  });
  byId("timeline").addEventListener("click", (event) => {
    const tick = event.target.closest(".tick");
    if (!tick) return;
    pause();
    jump(Number(tick.dataset.index));
  });
  for (const node of nodes) {
    node.addEventListener("click", () => {
      state.selected = node.dataset.asset;
      render();
    });
  }
  [["ack", "ack"], ["release", "release"], ["escalate", "escalate"]].forEach(([button, action]) => {
    byId(button).addEventListener("click", () => {
      pause();
      recordAction(action);
    });
  });
  byId("play").addEventListener("click", () => state.timer ? pause() : play());
  byId("speed").addEventListener("change", () => {
    if (state.timer) { pause(); play(); }
  });
  [["previous", -1], ["next", 1]].forEach(([button, offset]) => byId(button).addEventListener("click", () => { pause(); jump(state.position + offset); }));
  byId("restart").addEventListener("click", () => { pause(); jump(0); });
  new ResizeObserver(() => drawPlant()).observe(byId("diagram"));
  renderCaseList();
}
attach();
