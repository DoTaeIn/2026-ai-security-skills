"use strict";

const byId = (id) => document.getElementById(id);
const setText = (id, value) => { byId(id).textContent = value; };
const escapeHtml = (value) => String(value).replace(/[&<>"']/g, (character) => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
})[character]);
const score = (value) => Number.isFinite(value) ? `${(value * 100).toFixed(2)}%` : "—";
const currentCase = () => state.cases[state.caseIndex];
const activeFrame = () => currentCase()?.frames[state.position];
const activeAsset = () => currentCase()?.asset || "heater";
const actionKey = () => `${currentCase().id}:${state.position}`;

const verdicts = {
  NORMAL: { title: "normalVerdict", note: "normalNote", symbol: "✓" },
  CAUTION: { title: "cautionVerdict", note: "cautionNote", symbol: "!" },
  ATTACK: { title: "attackVerdict", note: "attackNote", symbol: "!" },
  ERROR: { title: "outageTitle", note: "outageNote", symbol: "–" },
};
const assets = ["crude", "preheat", "heater", "distill", "product", "control", "collector", "safety"];
const cases = {
  "verified-normal": ["verifiedNormal", "crude"],
  "reverified-normal": ["reverifiedNormal", "preheat"],
  "caution": ["cautionCase", "heater"],
  "primary-attack": ["primaryAttack", "distill"],
  "rescued-attack": ["rescuedAttack", "preheat"],
  "false-alarm": ["falseAlarm", "product"],
  "missed-attack": ["missedAttack", "product"],
  "widths-attack": ["comparisonTitle", "distill"],
};
const outage = {
  id: "illustrated-outage", kind: "outage", titleKey: "outageTitle",
  synthetic: true, k: null, focus_index: 0, asset: "collector",
  frames: [{ status: "ERROR", synthetic: true, decision: { verdict: "ERROR" } }]
};
const storageKey = "refinerywatch-language";
const dialogs = ["sources", "scores", "log"];
const state = {
  lang: openLanguage(), cases: [], models: null, policy: null, caseIndex: 0,
  position: 0, selected: "heater", timer: null, actions: new Map(), events: [],
  showTruth: false, plant: null, charts: null,
};
const t = (key, values) => RefineryLocale.translate(state.lang, key, values);
const count = (value) => Number.isFinite(value) ? new Intl.NumberFormat(state.lang).format(value) : "—";
const seconds = (value) => t("duration", { value });
const classLabel = (value) => value ? t(`class.${String(value).toLowerCase()}`) : "—";
const caseTitle = (trace) => trace.titleKey ? t(trace.titleKey) : String(trace.title || trace.id);
const packetCount = (value) => value === 1 ? t("singlePacket") : t("packetCount", { count: count(value) });

function openLanguage() {
  try {
    return localStorage.getItem(storageKey) === "ko" ? "ko" : "en";
  } catch {
    return "en";
  }
}

function setLanguage(lang) {
  state.lang = lang === "ko" ? "ko" : "en";
  try { localStorage.setItem(storageKey, state.lang); } catch { /* The file can still run in this session. */ }
  renderLanguage();
  if (state.cases.length) {
    renderCaseOptions();
    render();
  }
}

function renderLanguage() {
  document.documentElement.lang = state.lang;
  document.title = t("browserTitle");
  byId("language").value = state.lang;
  for (const element of document.querySelectorAll("[data-i18n]")) {
    element.textContent = t(element.dataset.i18n);
  }
  const attributes = { "aria-label": "i18nAria", title: "i18nTitle" };
  for (const [attribute, key] of Object.entries(attributes)) {
    const selector = `[data-i18n-${key.slice(4).toLowerCase()}]`;
    for (const element of document.querySelectorAll(selector)) {
      element.setAttribute(attribute, t(element.dataset[key]));
    }
  }
}

function decisionFor(row, k) {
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

  const comparison = (payload.width_comparisons || []).map((trace) => ({
    ...trace, comparison: true, sameStart: true, widthComparison: true, focus_index: 0,
  }));
  state.cases = [...payload.traces, ...comparison].map((trace, index) => {
    const [titleKey, asset] = cases[trace.id] || [null, assets[index % 5]];
    const k = Number(trace.k || trace.frames?.[0]?.k);
    const frames = trace.frames.map((row) => {
      const width = Number(row.k || k);
      return { ...row, k: width, decision: decisionFor(row, width) };
    });
    return { ...trace, titleKey, k, asset, frames };
  }).filter((trace) => trace.frames.length);
  if (!state.cases.length) return false;
  state.cases.push(outage);
  return true;
}

function renderCaseOptions() {
  const picker = byId("scenario");
  const options = state.cases.map((trace, index) => {
    const option = document.createElement("option");
    option.value = index;
    option.textContent = caseTitle(trace);
    return option;
  });
  picker.replaceChildren(...options);
  picker.value = state.caseIndex;
  picker.disabled = false;
}

function chooseCase(index) {
  if (!state.cases[index]) return;
  pause(false);
  state.caseIndex = index;
  const trace = currentCase();
  state.position = Math.max(0, Math.min(Number(trace.focus_index) || 0, trace.frames.length - 1));
  state.selected = activeAsset();
  state.showTruth = false;
  byId("scenario").value = index;
  render();
}

function jump(index) {
  state.position = Math.min(Math.max(0, index), currentCase().frames.length - 1);
  render();
}

function seek(index) {
  if (!Number.isInteger(index)) return;
  pause(false);
  jump(index);
}

function verdictNote(decision) {
  return t(decision.browserError ? "runtimeError" : verdicts[decision.verdict].note);
}

function binaryRoute(decision) {
  if (decision.verdict === "ERROR") return t("noBinary");
  const policy = state.policy;
  const values = { low: score(policy.low), atk: score(policy.atk) };
  if (decision.p_attack < policy.low) return t("gateClear", values);
  if (decision.p_attack >= policy.atk) return t("gateAttack", values);
  return t("gateBorder", values);
}

function multiRoute(decision) {
  if (!decision.multi_called) return t("noMulti");
  const values = { type: classLabel(decision.candidate_attack_type || decision.attack_type) };
  if (decision.verdict === "CAUTION") return t("multiCandidate", values);
  if (decision.verdict === "NORMAL") return t("multiNormal");
  if (decision.verification === "AMBIGUOUS_ATTACK_TYPE") return t("multiUncertain", values);
  return t("multiType", values);
}

function modelError(trace, decision) {
  const truth = trace.true_label;
  if (decision.verdict === "ATTACK" && truth === "benign") return t("errorFalse");
  if (decision.verdict === "NORMAL" && truth !== "benign") return t("errorMissed");
  if (decision.attack_type && decision.attack_type !== truth) return t("errorType");
  return "";
}

function renderTruth() {
  const trace = currentCase();
  const toggle = byId("truth-toggle");
  const reference = byId("reference-label");
  toggle.hidden = Boolean(trace.synthetic);
  toggle.setAttribute("aria-expanded", String(state.showTruth));
  toggle.textContent = t(state.showTruth ? "hide" : "reveal");
  reference.hidden = !state.showTruth;
  if (!state.showTruth) { reference.textContent = ""; return; }
  const error = modelError(trace, activeFrame().decision);
  reference.innerHTML = `${t("trueLabel")} <strong>${escapeHtml(classLabel(trace.true_label))}</strong>${error ? ` · <strong class="model-error">${escapeHtml(error)}</strong>` : ""}`;
}

function renderEvidence(trace, frame, decision) {
  const status = verdicts[decision.verdict] || verdicts.ERROR;
  byId("workspace").dataset.state = decision.verdict;
  const description = trace.synthetic ? t("noWindow") : trace.comparison
    ? t("sameWindow", { duration: seconds(frame.k) })
    : t("windowPosition", { i: state.position + 1, n: trace.frames.length, duration: seconds(frame.k) });
  setText("window-description", description);
  setText("verdict-symbol", status.symbol);
  setText("verdict-title", t(status.title));
  setText("verdict-note", verdictNote(decision));
  const duration = seconds(frame.k);
  setText("binary-model", trace.synthetic ? t("binaryName") : t("binaryModelWidth", { duration }));
  setText("binary-score", score(decision.p_attack));
  setText("binary-route", binaryRoute(decision));
  byId("binary-step").dataset.idle = String(decision.verdict === "ERROR");
  const hasScore = Number.isFinite(decision.p_attack);
  const track = byId("gate-track");
  track.hidden = !hasScore;
  if (hasScore) {
    track.style.setProperty("--low", `${state.policy.low * 100}%`);
    track.style.setProperty("--atk", `${state.policy.atk * 100}%`);
    byId("gate-low").style.left = `${state.policy.low * 100}%`;
    byId("gate-atk").style.left = `${state.policy.atk * 100}%`;
    byId("gate-marker").style.left = `${decision.p_attack * 100}%`;
  }

  setText("multi-model", trace.synthetic ? t("multiName") : t("multiModelWidth", { duration }));
  byId("multi-step").dataset.idle = String(!decision.multi_called);
  setText("multi-score", t(decision.multi_called ? "multiCount" : "multiSkipped"));
  setText("multi-route", multiRoute(decision));
  byId("multi-summary").hidden = !decision.multi_called;
  if (decision.multi_called) {
    const rankedAttacks = Object.entries(decision.attack_scores).filter(([name]) => name !== "benign");
    const [topAttack] = rankedAttacks.reduce((top, candidate) => candidate[1] > top[1] ? candidate : top);
    setText("benign-class", classLabel("benign"));
    setText("benign-value", score(decision.p_benign));
    setText("attack-class", classLabel(topAttack));
    setText("attack-value", score(decision.best));
  }
}

function renderLocation() {
  const asset = t(`asset.${state.selected}`);
  const description = t(`detail.${state.selected}`);
  byId("asset-note").innerHTML = `<strong>${escapeHtml(asset)}</strong> · ${escapeHtml(description)}`;
  const isOtherAsset = state.selected !== activeAsset();
  byId("map-location").hidden = !isOtherAsset;
  setText("map-location", t("positionOnMap", { asset: t(`asset.${activeAsset()}`) }));
}

function renderControls(trace, frame) {
  setText("timeline-description", trace.synthetic ? t("outageTimeline")
    : trace.comparison ? t("sameTimeline")
      : t("regularTimeline", { n: trace.frames.length, duration: seconds(frame.k) }));
  const last = state.position === trace.frames.length - 1;
  const cannotPlay = trace.frames.length < 2;
  byId("previous").disabled = state.position === 0;
  byId("next").disabled = last;
  for (const id of ["restart", "play", "speed"]) byId(id).disabled = cannotPlay;
  const playing = state.timer !== null;
  setText("play-icon", playing ? "Ⅱ" : "▶");
  setText("play-text", t(playing ? "pause" : "play"));
  setText("trace-meta", trace.synthetic ? t("noRow") : t("rowMeta", {
    row: frame.csv_record, packets: packetCount(frame.packet_count)
  }));
}

function render() {
  const trace = currentCase();
  const frame = activeFrame();
  if (!trace || !frame) return;
  const { decision } = frame;
  renderEvidence(trace, frame, decision);
  renderLocation();
  renderControls(trace, frame);
  renderTruth();
  renderOperator();
  updateVisuals();
}

function updateVisuals() {
  const frame = activeFrame();
  if (!frame) return;
  const view = {
    asset: activeAsset(), selected: state.selected, lang: state.lang, playing: state.timer !== null
  };
  state.plant?.update({ ...view, verdict: frame.decision.verdict });
  state.charts?.update({ ...view, trace: currentCase(), index: state.position });
  for (const element of document.querySelectorAll("[data-module-error]")) {
    element.textContent = t("moduleError");
  }
}

function renderOperator() {
  const { decision } = activeFrame();
  const action = state.actions.get(actionKey()) || {};
  const instructions = { NORMAL: "operatorNormal", CAUTION: "operatorCaution", ATTACK: "operatorAttack", ERROR: "operatorError" };
  let summary = instructions[decision.verdict];
  let tag = "simulation";
  if (action.acknowledged) {
    tag = "statusAck";
    summary = decision.verdict === "CAUTION" ? "operatorAckHold" : "operatorAck";
  }
  if (action.disposition === "release") { summary = "operatorReleased"; tag = "statusRelease"; }
  if (action.disposition === "escalate") { summary = "operatorEscalated"; tag = "statusEscalate"; }

  byId("operator-actions").hidden = decision.verdict === "NORMAL";
  byId("ack").disabled = decision.verdict === "NORMAL" || Boolean(action.acknowledged) || Boolean(action.disposition);
  const canResolve = decision.verdict === "CAUTION" && !action.disposition;
  for (const id of ["release", "escalate"]) {
    byId(id).hidden = decision.verdict !== "CAUTION";
    byId(id).disabled = !canResolve;
  }
  setText("operator-summary", t(summary));
  setText("operator-tag", t(tag));
  setText("log-count", `(${state.events.length})`);
}

function recordAction(kind) {
  const trace = currentCase();
  const key = actionKey();
  const action = state.actions.get(key) || {};
  if (kind === "ack") action.acknowledged = true;
  else action.disposition = kind;
  state.actions.set(key, action);
  state.events.push({ trace, position: state.position + 1, kind });
  renderOperator();
}

function renderScores() {
  const trace = currentCase();
  const row = activeFrame();
  const { decision } = row;
  if (decision.verdict === "ERROR") {
    setText("scores-content", verdictNote(decision));
    return;
  }
  const policy = state.policy;
  const data = [
    ["csvRow", row.csv_record], ["window", seconds(row.k)], ["packets", count(row.packet_count)],
    ["binaryId", `binary_${row.k}s`],
    ["binaryScore", score(decision.p_attack)], ["cutoffs", `${score(policy.low)} / ${score(policy.atk)}`],
    ["verification", t(`status.${decision.verification}`)], ["policyAction", t(`action.${decision.action}`)]
  ];
  if (state.showTruth) {
    data.push(["trueLabel", classLabel(trace.true_label)]);
    const error = modelError(trace, decision);
    if (error) data.push(["compareData", error]);
  }
  if (trace.capture_id) data.push(["capture", trace.capture_id]);
  if (trace.device) data.push(["device", trace.device]);
  if (trace.fold !== undefined) data.push(["fold", trace.fold]);
  if (row.timestamp_start && row.timestamp_end) {
    data.push(["recordedStart", row.timestamp_start], ["recordedEnd", row.timestamp_end]);
  }
  if (decision.multi_called) data.push(["multiId", `multi_${row.k}s`], ["typeGap", score(decision.gap)]);

  const metrics = `<dl class="evidence-summary">${data.map(([key, value]) =>
    `<div><dt>${t(key)}</dt><dd>${escapeHtml(value)}</dd></div>`).join("")}</dl>`;
  let multi = `<p>${t("noMulti")}</p>`;
  if (decision.multi_called) {
    const entries = [["benign", decision.p_benign], ...Object.entries(decision.attack_scores)
      .filter(([name]) => name !== "benign").sort((left, right) => right[1] - left[1])];
    const bars = entries.map(([name, probability]) => {
      const nameLabel = escapeHtml(classLabel(name));
      return `<div class="bar-row"><span>${nameLabel}</span><meter min="0" max="1" value="${Number(probability)}" aria-label="${t("classScore", { label: nameLabel })}"></meter><b>${score(probability)}</b></div>`;
    }).join("");
    const thresholds = t("thresholds", {
      benign: score(policy.benign_safe), attack: score(policy.strong_attack),
      cap: score(policy.benign_cap), min: score(policy.type_min), gap: score(policy.type_gap)
    });
    multi = `<h3>${t("multiScores")}</h3>${bars}<p>${thresholds}</p>`;
  }
  byId("scores-content").innerHTML = metrics + multi;
}

function renderLog() {
  if (!state.events.length) { setText("log-content", t("logEmpty")); return; }
  const messages = { ack: "logAck", release: "logRelease", escalate: "logEscalate" };
  byId("log-content").innerHTML = `<ol class="log">${state.events.map((event) => {
    const position = t("logWindow", { i: event.position });
    return `<li><strong>${t(messages[event.kind])}</strong> · ${escapeHtml(caseTitle(event.trace))} · ${position}</li>`;
  }).join("")}</ol>`;
}

function pause(refresh = true) {
  if (state.timer === null) return;
  clearInterval(state.timer);
  state.timer = null;
  if (refresh) render();
}

function play() {
  const trace = currentCase();
  if (trace.frames.length < 2) return;
  const last = trace.frames.length - 1;
  if (state.position >= last) state.position = 0;
  const speed = Number(byId("speed").value);
  state.timer = setInterval(() => {
    const next = state.position + 1;
    if (next >= last) pause(false);
    jump(next);
  }, 1200 / speed);
  render();
}

function mountVisualizations() {
  const plant = byId("plant-view");
  const gantt = byId("replay-gantt");
  const trends = byId("process-trends");
  try {
    state.plant = window.RefineryPlant.mount(plant, {
      onSelect(asset) {
        if (!assets.includes(asset)) return;
        state.selected = asset;
        renderLocation();
        updateVisuals();
      }
    });
  } catch (error) {
    plant.dataset.moduleError = "";
    console.error("Plant visualization failed to load", error);
  }
  try {
    state.charts = window.RefineryCharts.mount({ gantt, trends, onSeek: seek });
  } catch (error) {
    gantt.dataset.moduleError = "";
    trends.dataset.moduleError = "";
    console.error("Chart visualization failed to load", error);
  }
}

function attach() {
  renderLanguage();
  byId("language").addEventListener("change", (event) => setLanguage(event.target.value));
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
  if (!prepareDataset()) { byId("empty").hidden = false; return; }
  byId("ready").hidden = false;
  mountVisualizations();
  renderCaseOptions();
  const hold = state.cases.findIndex((trace) => trace.frames[trace.focus_index]?.decision.verdict === "CAUTION");
  chooseCase(hold === -1 ? 0 : hold);

  byId("scenario").addEventListener("change", (event) => chooseCase(Number(event.target.value)));
  byId("truth-toggle").addEventListener("click", () => { pause(false); state.showTruth = !state.showTruth; render(); });
  for (const kind of ["ack", "release", "escalate"]) {
    byId(kind).addEventListener("click", () => { pause(); recordAction(kind); });
  }
  byId("play").addEventListener("click", () => state.timer === null ? play() : pause());
  byId("speed").addEventListener("change", () => { if (state.timer !== null) { pause(false); play(); } });
  byId("previous").addEventListener("click", () => seek(state.position - 1));
  byId("next").addEventListener("click", () => seek(state.position + 1));
  byId("restart").addEventListener("click", () => seek(0));
}

attach();
