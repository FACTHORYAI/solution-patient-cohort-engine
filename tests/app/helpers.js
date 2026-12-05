// Helpers for the browser tests. Dev tooling only.
const { chromium } = require("playwright");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { startServer, readFixture } = require("./server.js");

const APP = path.resolve(__dirname, "..", "..", "app");

function strings() {
  const sandbox = { facthory: { locale: "en" } };
  sandbox.window = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(fs.readFileSync(path.join(APP, "strings.js"), "utf8"), sandbox);
  return sandbox.PCA.STRINGS;
}

async function setup() {
  const server = await startServer();
  const browser = await chromium.launch();
  return { server, browser };
}

// Opens the app. Options: fixture, locale, scheme, canRun, noRun, actions, cfg, width, height,
// touch, scale, wait (false to return before the tables are in), clock (install a fake clock).
async function open({ server, browser }, opts = {}) {
  const context = await browser.newContext({
    viewport: { width: opts.width || 1440, height: opts.height || 900 },
    deviceScaleFactor: opts.scale || 1,
    hasTouch: !!opts.touch,
    isMobile: !!opts.touch,
    reducedMotion: opts.reducedMotion ? "reduce" : "no-preference",
  });
  const page = await context.newPage();
  page.problems = [];
  page.requests = [];
  page.on("pageerror", (e) => page.problems.push("pageerror: " + e.message));
  page.on("console", (m) => {
    if (m.type() === "error" || m.type() === "warning") page.problems.push(m.type() + ": " + m.text());
  });
  page.on("request", (r) => page.requests.push(new URL(r.url()).pathname));
  if (opts.clock) await page.clock.install();
  const q = new URLSearchParams();
  q.set("fixture", opts.fixture || "default");
  q.set("locale", opts.locale || "en");
  q.set("scheme", opts.scheme || "light");
  if (opts.canRun === false) q.set("canRun", "0");
  if (opts.noRun) q.set("noRun", "1");
  if (opts.actions !== undefined) q.set("actions", opts.actions);
  if (opts.cfg) q.set("cfg", JSON.stringify(opts.cfg));
  await page.goto(server.origin + "/?" + q.toString());
  if (opts.wait !== false) await ready(page);
  return page;
}

// No quiet loading box is left on the page.
async function ready(page) {
  await page.waitForFunction(() => document.querySelector("#root h1") && !document.querySelector(".quiet-loading"));
}

async function close(page) {
  const context = page.context();
  await context.close();
}

function chartOption(page, selector) {
  return page.evaluate((sel) => echarts.getInstanceByDom(document.querySelector(sel)).getOption(), selector);
}

// The pixel position of a graph node on the page, from the chart's own layout.
async function nodePoint(page, id) {
  return page.evaluate((nodeId) => {
    const el = document.querySelector(".chart-graph");
    el.scrollIntoView({ block: "center" });
    const chart = echarts.getInstanceByDom(el);
    const data = chart.getOption().series[0].data;
    const node = data.find((d) => d.id === nodeId);
    const [px, py] = chart.convertToPixel({ seriesIndex: 0 }, [node.x, node.y]);
    const box = el.getBoundingClientRect();
    return { x: box.left + px, y: box.top + py };
  }, id);
}

// The text of the page the viewer can read: no scripts, no styles.
function visibleText(page) {
  return page.evaluate(() => {
    const clone = document.body.cloneNode(true);
    clone.querySelectorAll("script,style").forEach((n) => n.remove());
    return clone.textContent.replace(/\s+/g, " ").trim();
  });
}

module.exports = { setup, open, ready, close, chartOption, nodePoint, visibleText, readFixture, strings, APP };
