// Writes the screenshots of the app's states to docs/app/screens/ (device scale factor 2).
// Dev tooling only: node screenshots.js, after the libraries and fixtures are built.
const path = require("node:path");
const fs = require("node:fs");
const h = require("./helpers.js");

const OUT = path.resolve(__dirname, "..", "..", "docs", "app", "screens");

async function pick(page, id) {
  await page.locator(".row-btn", { hasText: id }).first().click();
  await page.waitForFunction(() => !document.querySelector("#s-evidence .quiet-loading"));
  await page.mouse.move(0, 0);
}

const shots = [
  ["default-1440-en-light", { width: 1440 }],
  ["default-390-de-dark", { width: 390, locale: "de", scheme: "dark", touch: true }],
  ["selected-1440-en-dark", { width: 1440, scheme: "dark" }, (p) => pick(p, "10001")],
  ["selected-390-de-light", { width: 390, locale: "de", touch: true }, (p) => pick(p, "10002")],
  ["edit-1440-en-light", { width: 1440 }, async (p) => {
    await p.getByRole("button", { name: "Edit criteria" }).click();
    await p.getByLabel("Primary drug").fill("aspirin");
    await p.getByLabel("Interacting drugs").fill("celecoxib");
    await p.getByLabel("Interacting drugs").press("Enter");
    await p.getByRole("button", { name: "Remove ibuprofen" }).click();
    await p.getByLabel("Primary drug").focus();
  }],
  ["edit-390-de-dark", { width: 390, locale: "de", scheme: "dark", touch: true }, async (p) => {
    await p.getByRole("button", { name: "Kriterien bearbeiten" }).click();
    await p.getByLabel("Hauptarzneimittel").fill("aspirin");
    await p.getByLabel("Wechselwirkende Arzneimittel").fill("celecoxib");
    await p.getByLabel("Wechselwirkende Arzneimittel").press("Enter");
  }],
  ["large-1440-en-light", { width: 1440, fixture: "large" }, (p) => pick(p, "P000001")],
  ["empty-1440-en-light", { width: 1440, fixture: "empty" }],
  ["viewer-1440-en-light", { width: 1440, canRun: false }],
  ["loading-1440-en-light", { width: 1440, wait: false, cfg: { delays: { narrowing: 60000, cohort: 60000, makeup: 60000, connections: 60000 } } },
    async (p) => { await p.waitForSelector(".quiet-loading"); await p.waitForTimeout(1500); }],
  ["error-1440-en-light", { width: 1440, cfg: { errors: { cohort: ["unknown"], connections: ["no_access"] } } }],
  ["evidence-edge-1440-en-light", { width: 1440, fixture: "edge" }, async (p) => {
    await p.locator(".row-btn", { hasText: "10001" }).first().click();
    await p.waitForFunction(() => document.querySelector(".note"));
    await p.mouse.move(0, 0);
  }],
];

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const env = await h.setup();
  for (const [name, opts, act] of shots) {
    const page = await h.open(env, { ...opts, scale: 2 });
    if (act) await act(page);
    await page.waitForTimeout(250);
    await page.screenshot({ path: path.join(OUT, name + ".png"), fullPage: true });
    if (page.problems.length) console.log(name, page.problems);
    await h.close(page);
    console.log(name);
  }
  await env.browser.close();
  await env.server.close();
})();
