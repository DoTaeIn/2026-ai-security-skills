/* Offline browser regression for timeline-induced layout shifts. */
const assert = require("node:assert/strict");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { chromium } = require("playwright");

const url = pathToFileURL(path.join(__dirname, "index.html")).href;
const regions = [
  "#plant-view", ".rw-plant__stage", ".evidence", "#multi-step", ".operator",
  ".trends", ".replay", "#play", ".rw-gantt-plot", ".rw-scrub", ".replay-footer"
];
const sizes = [[320, 844], [390, 844], [1024, 768], [1280, 800], [1600, 900], [1920, 1080]];

async function checkTimeline(page) {
  return page.evaluate((selectors) => {
    const slider = document.querySelector(".rw-scrub input");
    const nodes = selectors.map((selector) => document.querySelector(selector));
    const position = (node) => {
      const rect = node.getBoundingClientRect();
      return [rect.x + scrollX, rect.y + scrollY, rect.width, rect.height];
    };
    const baseline = nodes.map(position);
    const height = document.documentElement.scrollHeight;
    for (let i = 0; i <= Number(slider.max); i++) {
      slider.value = String(i);
      slider.dispatchEvent(new Event("input", { bubbles: true }));
      for (const [index, node] of nodes.entries()) {
        const bounds = position(node);
        if (bounds.some((value, axis) => Math.abs(value - baseline[index][axis]) > 0.1)) {
          throw Error(`Window ${i + 1} moved ${selectors[index]} from ${baseline[index]} to ${bounds}`);
        }
      }
      if (document.documentElement.scrollHeight !== height || document.documentElement.scrollWidth > innerWidth) {
        throw Error(`Window ${i + 1} changed page dimensions or overflowed`);
      }
    }
    return Number(slider.max) + 1;
  }, regions);
}

async function main() {
  const browser = await chromium.launch({ executablePath: process.env.CHROME_BIN });
  try {
    const context = await browser.newContext({ offline: true, reducedMotion: "reduce" });
    const page = await context.newPage();
    await page.goto(url);
    await page.locator(".rw-window-active").waitFor();
    const scenarios = await page.locator("#scenario option").count();
    let checks = 0;
    for (const [width, height] of sizes) {
      await page.setViewportSize({ width, height });
      for (const language of ["en", "ko"]) {
        await page.locator("#language").selectOption(language);
        for (let index = 0; index < scenarios; index++) {
          await page.locator("#scenario").selectOption({ index });
          if (!(await page.locator(".rw-scrub").isVisible())) continue;
          checks += await checkTimeline(page);
          await page.locator("#truth-toggle").click();
          checks += await checkTimeline(page);
        }
      }
    }

    // Cross from review to normal using the real playback timer with the chart in view.
    await page.setViewportSize({ width: 1600, height: 900 });
    await page.locator("#scenario").selectOption({ label: "검토가 필요한 경계 구간" });
    await page.locator("#speed").selectOption("2");
    const play = page.locator("#play");
    await play.scrollIntoViewIfNeeded();
    const before = await play.boundingBox();
    await play.click();
    await page.waitForFunction(() => Number(document.querySelector(".rw-scrub input").value) >= 25);
    assert.equal(await page.locator("#workspace").getAttribute("data-state"), "NORMAL");
    const after = await play.boundingBox();
    assert.deepEqual(after, before, "Playback moved or resized the control on screen");
    await play.click();
    console.log(`Verified stable layout across ${checks} frame visits and automatic playback.`);
  } finally {
    await browser.close();
  }
}

main().catch((error) => { console.error(error); process.exitCode = 1; });
