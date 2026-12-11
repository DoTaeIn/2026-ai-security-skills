/* Timestamped network decisions and deterministic simulated process instrumentation. */
const RefineryCharts = (() => {
  "use strict";

  const verdicts = [
    ["NORMAL", "#287343"], ["CAUTION", "#a45c09"], ["ATTACK", "#b13936"], ["ERROR", "#406987"]
  ];
  const words = {
    en: {
      NORMAL: "Normal", CAUTION: "Caution", ATTACK: "Attack", ERROR: "No data",
      gantt: "Network decisions by observation time", compare: "Same-start windows by duration",
      scrub: "Scrub observation windows", window: "Window",
      read: "Used", skip: "Skipped", unavailable: "Unavailable", observed: "UTC observation",
      noNetwork: "No recorded network window for this outage illustration.",
      sim: "SIMULATED", source: "Illustrative instruments independent of network verdicts",
      noSensor: "No process instrument is assigned to this system.",
      outageTrends: "No instrument readings during the illustrated outage.",
      pressure: "Pressure", temperature: "Temperature", flow: "Flow",
      crude: "Crude receipt & storage", preheat: "Preheat & desalting", heater: "Fired heater",
      distill: "Atmospheric distillation", product: "Product storage & shipping",
      control: "Control room", collector: "Read-only collector", safety: "Independent safety systems",
      s: " s"
    },
    ko: {
      NORMAL: "정상", CAUTION: "주의", ATTACK: "공격", ERROR: "신호 없음",
      gantt: "관측 시각별 네트워크 판정", compare: "동일 시작 시각의 관측창 길이 비교",
      scrub: "관측 구간 이동", window: "관측창",
      read: "실행", skip: "생략", unavailable: "신호 없음", observed: "UTC 관측 구간",
      noNetwork: "이 수집 장애 예시에는 기록된 네트워크 관측창이 없습니다.",
      sim: "모의 계측", source: "네트워크 판정과 별도로 생성한 공정 예시",
      noSensor: "이 시스템에 연결한 공정 계측 항목이 없습니다.",
      outageTrends: "수집 장애 예시에서는 계측값을 표시하지 않습니다.",
      pressure: "압력", temperature: "온도", flow: "유량",
      crude: "원유 입고·저장", preheat: "예열·탈염", heater: "가열로",
      distill: "상압 증류", product: "제품 저장·출하",
      control: "제어실", collector: "읽기 전용 수집기", safety: "독립 안전 시스템",
      s: "초"
    }
  };
  const metrics = [
    { name: "pressure", unit: "bar(g)", color: "#146781", decimals: 2 },
    { name: "temperature", unit: "°C", color: "#a24d1f", decimals: 1 },
    { name: "flow", unit: "m³/h", color: "#2e713d", decimals: 1 },
  ];
  // Illustrative centers and amplitudes only. These profiles are independent of events and verdicts.
  const processProfiles = {
    crude: [[4.8, .10], [33.5, .35], [665, 13]],
    preheat: [[8.9, .15], [125, 1.1], [652, 11]],
    heater: [[4.0, .11], [344, 1.3], [646, 12]],
    distill: [[.62, .035], [119, 1.1], [621, 14]],
    product: [[2.65, .09], [41.0, .42], [164, 4.5]]
  };
  const themes = Object.fromEntries(verdicts);
  const escape = (value) => String(value).replace(/[&<>"']/g, (character) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  })[character]);
  const rounded = (value) => Number(value.toFixed(3));
  const ms = (value) => {
    if (typeof value !== "string" || value.length === 0) return NaN;
    return Date.parse(value);
  };
  const utc = (value) => new Date(value).toISOString();
  const assetName = (value) => typeof value === "string" ? value : value?.id || value?.key;

  function geometry(trace) {
    const rows = (trace.frames || []).map((frame, index) => ({
      frame, index, start: ms(frame.timestamp_start), end: ms(frame.timestamp_end),
      verdict: frame.decision?.verdict || frame.verdict || "ERROR"
    }));
    const timed = rows.filter(({ start, end }) => Number.isFinite(start) && end > start);
    if (trace.synthetic || !timed.length) return { rows, timed: [], comparison: false };
    const start = Math.min(...timed.map((point) => point.start));
    const end = Math.max(...timed.map((point) => point.end));
    const sameStart = timed.length > 1 && timed.every((point) => point.start === start) &&
      new Set(timed.map((point) => point.frame.k)).size > 1;
    const comparison = Boolean(trace.comparison || trace.sameStart || trace.widthComparison || sameStart);
    return { rows, timed, start, end, duration: (end - start) / 1000, comparison };
  }

  function elapsed(value, text) {
    return `${Number(value.toFixed(2))}${text.s}`;
  }

  function plotTicks(duration, pixels) {
    const target = Math.max(2, Math.floor(pixels / 90));
    const ideal = duration / target;
    const order = Math.pow(10, Math.floor(Math.log10(ideal)));
    const step = ([1, 2, 2.5, 5, 10].find((factor) => factor * order >= ideal) || 10) * order;
    const times = [0];
    for (let tick = step; tick < duration - step * .35; tick += step) times.push(tick);
    if (duration > 0) times.push(duration);
    return times;
  }

  function getLanes(view, text) {
    if (view.comparison) {
      return [...view.timed].sort((a, b) => a.frame.k - b.frame.k || a.index - b.index)
        .map((row) => ({ name: elapsed(row.frame.k || (row.end - row.start) / 1000, text), tracks: [[row]] }));
    }
    return verdicts.filter(([status]) => status !== "ERROR" || view.timed.some((row) => row.verdict === status))
      .map(([status, color]) => {
        const tracks = [];
        const ordered = view.timed.filter((row) => row.verdict === status).sort((a, b) => a.start - b.start);
        for (const row of ordered) {
          const vacancy = tracks.find((track) => track[track.length - 1].end <= row.start);
          if (vacancy) vacancy.push(row);
          else tracks.push([row]);
        }
        return { name: text[status], color, tracks: tracks.length ? tracks : [[]] };
      });
  }

  function currentRange(view, row, text) {
    if (!row || !Number.isFinite(row.start) || !Number.isFinite(row.end)) return "";
    const decision = row.frame.decision || {};
    const end = utc(row.end);
    const start = utc(row.start);
    const day = start.slice(0, 10);
    const span = start.slice(0, 10) === end.slice(0, 10)
      ? `${day} ${start.slice(11, 23)}–${end.slice(11, 23)} UTC`
      : `${start}–${end}`;
    let path = "";
    if (Number.isFinite(decision.p_attack)) {
      const calls = decision.multi_called ? text.read : text.skip;
      path = `<span class="rw-chart-route">B${row.frame.k} ${(decision.p_attack * 100).toFixed(2)}% · M${row.frame.k} ${calls}</span>`;
    }
    return `<strong class="rw-chart-status" style="--rw-state:${themes[row.verdict] || themes.ERROR}">${text[row.verdict] || text.ERROR}</strong>
      <span class="rw-chart-number">${text.window} ${row.index + 1} / ${view.rows.length} · ${elapsed((row.end - row.start) / 1000, text)}</span>
      <span class="rw-chart-time" title="${text.observed}">${span}</span>${path}`;
  }

  function renderGantt(body, view, current, text) {
    if (!view.timed.length) {
      body.innerHTML = `<div class="rw-chart-gap"><strong>${text.unavailable}</strong><span>${text.noNetwork}</span></div>`;
      return;
    }
    const width = Math.max(250, Math.floor(body.clientWidth || 620));
    const left = width < 490 ? 76 : 96;
    const right = 15;
    const plotWidth = width - left - right;
    const axisY = 10;
    const at = (stamp) => left + ((stamp - view.start) / 1000 / view.duration) * plotWidth;
    const tickText = plotTicks(view.duration, plotWidth);
    const lanes = getLanes(view, text);
    let y = axisY + 9;
    let labels = "";
    let bars = "";
    for (const lane of lanes) {
      const subHeight = lane.tracks.length > 2 ? 5 : 7;
      const laneHeight = Math.max(view.comparison ? 18 : 24, 8 + lane.tracks.length * (subHeight + 2));
      const labelColor = lane.color || "#415750";
      labels += `<rect class="rw-lane-bg" x="${left}" y="${y}" width="${plotWidth}" height="${laneHeight - 3}" rx="3"/>
        <text class="rw-lane-label" x="${left - 9}" y="${y + (laneHeight - 3) / 2}" fill="${labelColor}" text-anchor="end" dominant-baseline="central">${lane.name}</text>`;
      lane.tracks.forEach((track, level) => {
        const height = view.comparison ? 8 : subHeight;
        const totalHeight = lane.tracks.length * height + 2 * (lane.tracks.length - 1);
        const top = y + (laneHeight - 3 - totalHeight) / 2 + (height + 2) * level;
        for (const row of track) {
          const x = rounded(at(row.start));
          const dx = rounded(at(row.end) - at(row.start));
          const color = themes[row.verdict] || themes.ERROR;
          const active = row.index === current?.index;
          const title = `${text.window} ${row.index + 1} · ${text[row.verdict] || text.ERROR} · +${elapsed((row.start - view.start) / 1000, text)} – +${elapsed((row.end - view.start) / 1000, text)}`;
          bars += `<rect class="rw-window-bar${active ? " rw-window-active" : ""}" data-window="${row.index}"
            x="${x}" y="${rounded(top)}" width="${dx}" height="${height}" rx="2" fill="${color}">
            <title>${title}</title></rect>`;
        }
      });
      y += laneHeight;
    }
    const height = y + 22;
    const tickSvg = tickText.map((tick, i) => {
      const x = rounded(left + (tick / view.duration) * plotWidth);
      const align = i === 0 ? "start" : i === tickText.length - 1 ? "end" : "middle";
      return `<line class="rw-grid-line" x1="${x}" x2="${x}" y1="${axisY}" y2="${y}"/>
        <text class="rw-axis-label" x="${x}" y="${y + 15}" text-anchor="${align}">${elapsed(tick, text)}</text>`;
    }).join("");
    let cursor = "";
    if (current && Number.isFinite(current.end)) {
      const x = rounded(at(current.end));
      cursor = `<line class="rw-cursor" x1="${x}" x2="${x}" y1="5" y2="${y}" />
        <path class="rw-cursor-cap" d="M ${x - 4} 4 L ${x + 4} 4 L ${x} 9 Z"/>`;
    }
    body.innerHTML = `<svg class="rw-gantt-svg" role="img" aria-label="${view.comparison ? text.compare : text.gantt}"
      viewBox="0 0 ${width} ${height}" style="height:${height}px" data-left="${left}" data-span="${plotWidth}">
      ${labels}${tickSvg}${bars}${cursor}</svg>`;
  }

  function profileReading(center, amplitude, stamp, process, metric) {
    const clock = stamp / 1000;
    const offset = Object.keys(processProfiles).indexOf(process) * .72 + metric * .95;
    return center + amplitude * (.57 * Math.sin((clock % 71) / 71 * Math.PI * 2 + offset)
      + .28 * Math.sin((clock % 29) / 29 * Math.PI * 2 - offset)
      + .15 * Math.sin((clock % 17) / 17 * Math.PI * 2 + offset * 1.7));
  }

  function trendPlot(view, cursor, profile, process, metric, number, width, text) {
    const [center, amplitude] = profile;
    const top = 10, bottom = 76, left = 56, right = 12;
    const inner = width - left - right;
    const range = amplitude * 1.35;
    const x = (p) => left + p * inner;
    const y = (value) => bottom - ((value - (center - range)) / (2 * range)) * (bottom - top);
    const sample = (stamp) => profileReading(center, amplitude, stamp, process, number);
    const fraction = (cursor - view.start) / (view.end - view.start);
    const count = Math.max(28, Math.ceil((cursor - view.start) / 550));
    const samples = Array.from({ length: Math.min(count, 280) + 1 }, (_, i) => i);
    const last = samples.length - 1;
    const path = samples.map((i) => {
      const p = (i / last) * fraction;
      return `${i === 0 ? "M" : "L"}${rounded(x(p))} ${rounded(y(sample(view.start + p * (view.end - view.start))))}`;
    }).join(" ");
    const grids = [center + range, center, center - range].map((value) => {
      const at = rounded(y(value));
      return `<line class="rw-grid-line" x1="${left}" x2="${left + inner}" y1="${at}" y2="${at}"/>
        <text class="rw-axis-label" x="${left - 7}" y="${at}" text-anchor="end" dominant-baseline="central">${value.toFixed(metric.decimals)}</text>`;
    }).join("");
    const ticks = plotTicks(view.duration, inner).map((time, index, all) => {
      const at = rounded(x(time / view.duration));
      const align = index === 0 ? "start" : index === all.length - 1 ? "end" : "middle";
      return `<line class="rw-grid-line" x1="${at}" x2="${at}" y1="${top}" y2="${bottom}"/>
        <text class="rw-axis-label" x="${at}" y="94" text-anchor="${align}">${elapsed(time, text)}</text>`;
    }).join("");
    const px = rounded(x(fraction));
    const reading = sample(cursor);
    const py = rounded(y(reading));
    const accessible = `${text.sim} · ${text[metric.name]} ${reading.toFixed(metric.decimals)} ${metric.unit}`;
    return `<figure class="rw-trend-card" style="--rw-signal:${metric.color}">
      <figcaption><span>${text[metric.name]}</span><strong>${reading.toFixed(metric.decimals)} <small>${metric.unit}</small></strong></figcaption>
      <svg class="rw-trend-svg" role="img" aria-label="${accessible}" viewBox="0 0 ${width} 101">
        ${grids}${ticks}<path class="rw-trend-line" d="${path}"/>
        <line class="rw-cursor" x1="${px}" x2="${px}" y1="${top}" y2="${bottom}"/>
        <circle class="rw-sample-point" cx="${px}" cy="${py}" r="3.7"/>
      </svg>
    </figure>`;
  }

  function mount({ gantt, trends, onSeek }) {
    if (!gantt || !trends || typeof onSeek !== "function") {
      throw new Error("Chart containers and an onSeek callback are required.");
    }
    gantt.classList.add("rw-gantt");
    trends.classList.add("rw-trends");
    gantt.innerHTML = `<div class="rw-gantt-plot"></div><div class="rw-duration-legend" hidden></div>
      <div class="rw-gantt-controls">
        <label class="rw-scrub"><span class="rw-visually-hidden"></span><input type="range" min="0" max="0" step="1" value="0"></label>
        <div class="rw-gantt-detail"></div>
      </div>`;
    trends.innerHTML = `<div class="rw-trend-label"></div><div class="rw-trend-grid"></div>`;
    const plot = gantt.querySelector(".rw-gantt-plot");
    const legend = gantt.querySelector(".rw-duration-legend");
    const controls = gantt.querySelector(".rw-gantt-controls");
    const detail = gantt.querySelector(".rw-gantt-detail");
    const scrub = gantt.querySelector("input");
    const caption = gantt.querySelector(".rw-visually-hidden");
    const trendLabel = trends.querySelector(".rw-trend-label");
    const trendGrid = trends.querySelector(".rw-trend-grid");
    let current = null;

    function draw() {
      if (!current) return;
      const { view, row, text, process } = current;
      const canRead = view.timed.length > 0 && processProfiles[process] && row && Number.isFinite(row.end);
      renderGantt(plot, view, row, text);
      trendLabel.innerHTML = `<strong class="rw-sim">${text.sim}</strong>
        <strong class="rw-unit-name">${escape(text[process] || "")}</strong>
        <span class="rw-sim-scope">${text.source}</span>`;
      trends.classList.toggle("rw-trends-empty", !canRead);
      if (!canRead) {
        trendGrid.innerHTML = `<div class="rw-chart-gap"><strong>${text.unavailable}</strong>
          <span>${view.timed.length ? text.noSensor : text.outageTrends}</span></div>`;
        return;
      }
      const columns = trendGrid.clientWidth < 590 ? 1 : 3;
      const px = Math.max(150, Math.floor(((trendGrid.clientWidth || 850) - 10 * (columns - 1)) / columns) - 2);
      trendGrid.innerHTML = metrics.map((metric, i) => trendPlot(
        view, row.end, processProfiles[process][i], process, metric, i, px, text
      )).join("");
    }

    scrub.addEventListener("input", () => onSeek(Number(scrub.value)));
    plot.addEventListener("click", (event) => {
      if (!current || !current.view.timed.length) return;
      const directly = event.target.closest?.("[data-window]");
      if (directly) {
        onSeek(Number(directly.dataset.window));
        return;
      }
      const svg = plot.querySelector("svg");
      const bounds = svg.getBoundingClientRect();
      const scaleX = svg.viewBox.baseVal.width / bounds.width;
      const x = (event.clientX - bounds.left) * scaleX;
      const fraction = (x - Number(svg.dataset.left)) / Number(svg.dataset.span);
      if (fraction < 0 || fraction > 1) return;
      const time = current.view.start + fraction * (current.view.end - current.view.start);
      const nearest = current.view.timed.reduce((best, row) =>
        Math.abs(row.end - time) < Math.abs(best.end - time) ? row : best);
      onSeek(nearest.index);
    });
    const observer = new ResizeObserver(draw);
    observer.observe(plot);
    observer.observe(trends);

    return {
      update({ trace, index = 0, lang = "en", asset, selected, playing = false }) {
        if (!trace) return;
        const text = words[lang] || words.en;
        const view = geometry(trace);
        const row = view.rows[index];
        const process = assetName(selected) || assetName(asset);
        current = { view, row, text, process };
        const description = currentRange(view, row, text);
        controls.hidden = !view.timed.length;
        caption.textContent = text.scrub;
        scrub.max = String(Math.max(0, view.rows.length - 1));
        scrub.value = String(index);
        scrub.disabled = view.rows.length < 2 || !view.timed.length;
        scrub.setAttribute("aria-valuetext", `${text.window} ${index + 1} / ${view.rows.length} · ${text[row?.verdict] || text.ERROR}`);
        detail.innerHTML = description;
        legend.hidden = !view.comparison;
        if (view.comparison) {
          legend.innerHTML = verdicts.slice(0, 3).map(([status, color]) =>
            `<span style="--rw-state:${color}">${text[status]}</span>`).join("");
        }
        gantt.dataset.playing = String(playing);
        draw();
      }
    };
  }

  return { mount };
})();
if (typeof window !== "undefined") window.RefineryCharts = RefineryCharts;
