// Browser tests of the Patient cohort app, on the stand-in host. Run: npm test (after npm install,
// npm run libs and `uv run python tools/make_app_fixtures.py`). Dev tooling only.
const { test, before, after } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const h = require("./helpers.js");

let env;
before(async () => { env = await h.setup(); });
after(async () => { await env.browser.close(); await env.server.close(); });

const F = (name) => h.readFixture(name);
const rowsOf = (fx, table) => {
  const names = fx.tables[table].columns.map((c) => c.name);
  return fx.tables[table].rows.map((r) => Object.fromEntries(names.map((n, i) => [n, r[i]])));
};
const nf = (locale) => new Intl.NumberFormat(locale);
const clean = async (page) => {
  assert.deepEqual(page.problems, [], "no console error or page error");
  await h.close(page);
};
async function selectInTable(page, id) {
  await page.locator(".row-btn", { hasText: id }).first().click();
  await page.waitForFunction(() => !document.querySelector("#s-evidence .quiet-loading"));
}

// ---- 2. how the cohort narrows ----------------------------------------------------------------

test("narrowing: one bar per row of the table, with count and share of the step before", async () => {
  const fx = F("default");
  const page = await h.open(env);
  const opt = await h.chartOption(page, ".chart-narrowing");
  const rows = rowsOf(fx, "narrowing").sort((a, b) => a.step - b.step);
  assert.deepEqual(opt.series[0].data, rows.map((r) => r.patients));
  const text = await page.locator(".chart-narrowing svg").textContent();
  for (const r of rows) assert.ok(text.includes(String(r.patients)), `count ${r.patients}`);
  const pct = new Intl.NumberFormat("en", { style: "percent", maximumFractionDigits: 1 });
  assert.ok(text.includes(`${pct.format(rows[1].patients / rows[0].patients)} of the step before`));
  assert.ok(text.includes(`${pct.format(rows[2].patients / rows[1].patients)} of the step before`));
  assert.ok(text.includes("All patients with notes") && text.includes("Patients on warfarin") && text.includes("With an interacting drug"));
  assert.equal((text.match(/of the step before/g) || []).length, 2, "the first step has no share");
  assert.equal((await page.locator(".chart-narrowing").boundingBox()).height, 132);
  await clean(page);
});

test("narrowing: 176 px tall below 768 px and an unknown key is shown as itself", async () => {
  const page = await h.open(env, { width: 700 });
  assert.equal((await page.locator(".chart-narrowing").boundingBox()).height, 176);
  await clean(page);
  const fx = F("default");
  fx.tables.narrowing.rows[1][1] = "brand_new_step";
  fs.writeFileSync(path.join(__dirname, "fixtures", "unknown_key.json"), JSON.stringify(fx));
  const odd = await h.open(env, { fixture: "unknown_key" });
  assert.ok((await odd.locator(".chart-narrowing svg").textContent()).includes("brand_new_step"));
  await clean(odd);
});

// ---- 3. who is in it ----------------------------------------------------------------------------

test("who: the three charts hold the rows of makeup and have the sizes the screen gives", async () => {
  for (const name of ["default", "statin"]) {
    const fx = F(name);
    const makeup = rowsOf(fx, "makeup");
    const page = await h.open(env, { fixture: name });
    const drugs = makeup.filter((r) => r.dimension === "interacting_drug");
    const o1 = await h.chartOption(page, ".chart-drugs");
    assert.deepEqual(o1.yAxis[0].data, drugs.map((r) => r.value));
    assert.deepEqual(o1.series[0].data, drugs.map((r) => r.patients));
    assert.equal((await page.locator(".chart-drugs").boundingBox()).height, Math.max(150, drugs.length * 26 + 16));
    const months = makeup.filter((r) => r.dimension === "first_event_month");
    const o2 = await h.chartOption(page, ".chart-months");
    assert.deepEqual(o2.series[0].data, months.map((r) => r.patients));
    assert.equal((await page.locator(".chart-months").boundingBox()).height, 150);
    const bands = makeup.filter((r) => r.dimension === "age_band");
    const o3 = await h.chartOption(page, ".chart-bands");
    const cats = o3.xAxis[0].data;
    let drawn = 0;
    for (const s of o3.series) for (const v of s.data) drawn += v;
    assert.equal(drawn, bands.reduce((a, r) => a + r.patients, 0));
    assert.equal(o3.series.length, new Set(bands.map((r) => r.series)).size);
    assert.equal(cats.length, new Set(bands.map((r) => r.value)).size);
    assert.equal((await page.locator(".chart-bands").boundingBox()).height, 150);
    assert.ok((await page.locator("#s-who").textContent()).includes("A patient taking more than one interacting drug counts under each of them."));
    await clean(page);
  }
});

test("who: three columns from 768 px, one column at 767 px", async () => {
  let page = await h.open(env, { width: 768 });
  const tops = await page.locator(".charts .card").evaluateAll((els) => els.map((e) => Math.round(e.getBoundingClientRect().top)));
  assert.equal(new Set(tops).size, 1);
  await clean(page);
  page = await h.open(env, { width: 767 });
  const lefts = await page.locator(".charts .card").evaluateAll((els) => els.map((e) => Math.round(e.getBoundingClientRect().left)));
  assert.equal(new Set(lefts).size, 1);
  await clean(page);
});

test("who: the table holds the rows of cohort, sorted by date, with the sizes the screen gives", async () => {
  const fx = F("default");
  const page = await h.open(env);
  const rows = rowsOf(fx, "cohort");
  const cells = await page.locator(".cohort-table tbody tr").evaluateAll((trs) => trs.map((tr) => [...tr.children].map((td) => td.textContent)));
  assert.equal(cells.length, rows.length);
  const date = new Intl.DateTimeFormat("en", { dateStyle: "medium", timeZone: "UTC" });
  const want = rows
    .slice()
    .sort((a, b) => (a.event_date < b.event_date ? -1 : a.event_date > b.event_date ? 1 : 0) || (a.subject_id < b.subject_id ? -1 : 1))
    .map((r) => [r.subject_id, date.format(new Date(r.event_date + "T00:00:00Z")), r.primary_drug, r.interacting_drugs.join(", ")]);
  assert.deepEqual(cells, want);
  const meta = await page.locator(".table-meta").textContent();
  assert.ok(meta.includes(`Showing ${rows.length} of ${fx.tables.cohort.total}`) && meta.includes("Sorted by date, oldest first"));
  assert.equal(await page.locator(".more-note").count(), 0);
  assert.equal((await page.locator(".cohort-table th").first().boundingBox()).height, 36);
  assert.equal((await page.locator(".cohort-table tbody tr").first().boundingBox()).height, 40);
  assert.equal(await page.locator(".table-box.tall").count(), 0, "12 rows or fewer: no maximum height");
  assert.equal(await page.locator(".cohort-table th").first().evaluate((e) => getComputedStyle(e).position), "sticky");
  assert.equal(await page.locator(".cohort-table").evaluate((e) => getComputedStyle(e).minWidth), "480px");
  await clean(page);
});

test("who: 500 of 100,000 rows say so, and the note about the rest is there", async () => {
  const fx = F("large");
  const page = await h.open(env, { fixture: "large" });
  const meta = await page.locator(".table-meta").textContent();
  assert.ok(meta.includes(`Showing 500 of ${nf("en").format(fx.tables.cohort.total)}`), meta);
  assert.equal(await page.locator(".cohort-table tbody tr").count(), 500);
  assert.ok((await page.locator(".more-note").textContent()).startsWith("The first 500 by date. The whole result stays in the table cohort"));
  assert.equal(await page.locator(".table-box").evaluate((e) => getComputedStyle(e).maxHeight), "360px");
  assert.ok((await page.locator(".table-box").evaluate((e) => e.clientHeight)) <= 360);
  assert.ok((await page.locator(".table-box").evaluate((e) => e.scrollHeight)) > 360, "scrolls inside its box");
  await clean(page);
});

// ---- 4 connections, 5 evidence ----------------------------------------------------------------

test("connections: the graph draws the rows, the foot and the text alternative say so", async () => {
  const fx = F("default");
  const page = await h.open(env);
  const rows = rowsOf(fx, "connections");
  const opt = await h.chartOption(page, ".chart-graph");
  const ids = new Set(rows.flatMap((r) => [r.source_id, r.target_id]));
  const s = opt.series[0];
  assert.equal(s.data.length, ids.size);
  assert.equal(s.links.length, rows.length);
  for (const d of s.data) assert.equal(d.symbol, d.type === "Drug" ? "roundRect" : "circle");
  assert.equal(await page.locator("[data-part=connections-foot]").textContent(), `${rows[0].nodes_total} nodes, ${rows.length} connections, all shown`);
  assert.ok((await page.locator("#s-connections").textContent()).includes("Select a patient to highlight their connections."));
  assert.equal(await page.locator("ul.vh li").count(), rows.length);
  assert.ok((await page.locator("ul.vh li").first().textContent()).startsWith("10001 takes "));
  assert.equal((await page.locator(".chart-graph").boundingBox()).height, 400);
  const legend = await page.locator(".chart-graph svg").textContent();
  assert.ok(legend.includes("Drug") && legend.includes("Patient"));
  await clean(page);
  const narrow = await h.open(env, { width: 700 });
  assert.equal((await narrow.locator(".chart-graph").boundingBox()).height, 360);
  const labels = (await h.chartOption(narrow, ".chart-graph")).series[0].data;
  assert.ok(labels.filter((d) => d.type === "Patient").every((d) => d.label.show === true), "a small graph labels its patients at any width");
  assert.ok(labels.filter((d) => d.type === "Drug").every((d) => d.label.show === true));
  await clean(narrow);
});

test("connections: 300 of 100,009 nodes shown, and the list of edges stops at 100", async () => {
  const fx = F("large");
  const page = await h.open(env, { fixture: "large" });
  const rows = rowsOf(fx, "connections");
  assert.equal(await page.locator("[data-part=connections-foot]").textContent(), `300 of ${nf("en").format(rows[0].nodes_total)} shown, by number of connections`);
  assert.equal(await page.locator("ul.vh li").count(), 101);
  assert.equal(await page.locator("ul.vh li").last().textContent(), `and ${rows.length - 100} more`);
  await clean(page);
});

test("selecting in the table, and in the graph, agrees with Evidence and the graph", async () => {
  const fx = F("default");
  const page = await h.open(env);
  assert.equal(await page.locator("#s-evidence .quiet-none .quiet-title").textContent(), "No patient selected");
  assert.equal(await page.locator("#s-evidence .quiet-none .quiet-text").textContent(), "Select a patient in the table or the graph to read the note behind them.");
  await selectInTable(page, "10002");
  const ev = rowsOf(fx, "evidence").filter((r) => r.subject_id === "10002");
  assert.equal(await page.locator(".evidence-patient strong").textContent(), "10002");
  assert.equal(await page.locator(".note").count(), new Set(ev.map((r) => r.note_id)).size);
  assert.equal(await page.locator(".fact").count(), ev.length);
  const selected = await page.locator("tr[aria-selected=true] .row-btn").allTextContents();
  assert.ok(selected.length > 0 && selected.every((t) => t === "10002"));
  const total = await page.locator(".cohort-table tbody tr").count();
  assert.equal(await page.locator("tr[aria-selected=false]").count(), total - selected.length);
  const bar = await page.evaluate(() => getComputedStyle(document.querySelector("tr[aria-selected=true] td:first-child")).boxShadow);
  assert.ok(bar.includes("inset") && bar.includes("2px"), "a 2 px inset bar: " + bar);
  let g = (await h.chartOption(page, ".chart-graph")).series[0];
  assert.equal(g.data.find((d) => d.id === "Patient:10002").itemStyle.borderWidth, 3);
  assert.equal(g.data.find((d) => d.id === "Patient:10001").itemStyle.borderWidth, 1);
  const on = g.links.filter((l) => l.lineStyle.width === 2.5).map((l) => l.source);
  assert.deepEqual(on, rowsOf(fx, "connections").filter((r) => r.source_id === "Patient:10002").map((r) => r.source_id));
  // now from the graph
  const pt = await h.nodePoint(page, "Patient:10007");
  await page.mouse.click(pt.x, pt.y);
  await page.waitForFunction(() => document.querySelector(".evidence-patient strong")?.textContent === "10007");
  const ev7 = rowsOf(fx, "evidence").filter((r) => r.subject_id === "10007");
  assert.equal(await page.locator(".fact").count(), ev7.length);
  assert.ok((await page.locator("tr[aria-selected=true] .row-btn").allTextContents()).every((t) => t === "10007"));
  g = (await h.chartOption(page, ".chart-graph")).series[0];
  assert.equal(g.data.find((d) => d.id === "Patient:10007").itemStyle.borderWidth, 3);
  assert.equal(g.data.find((d) => d.id === "Patient:10002").itemStyle.borderWidth, 1);
  await clean(page);
});

test("narrow graph: a large graph labels only the selected patient and the drugs", async () => {
  const page = await h.open(env, { fixture: "large", width: 700 });
  const id = (await page.locator(".row-btn").first().textContent()).trim();
  await selectInTable(page, id);
  const data = (await h.chartOption(page, ".chart-graph")).series[0].data;
  assert.ok(data.length > 12);
  const shown = data.filter((d) => d.type === "Patient" && d.label.show).map((d) => d.id);
  assert.deepEqual(shown, ["Patient:" + id]);
  assert.ok(data.filter((d) => d.type === "Drug").every((d) => d.label.show));
  await clean(page);
});

test("narrow graph at 390 px: the patients of the small sample graph carry their labels", async () => {
  const page = await h.open(env, { width: 390 });
  const data = (await h.chartOption(page, ".chart-graph")).series[0].data;
  const patients = data.filter((d) => d.type === "Patient");
  assert.ok(patients.length > 0 && data.length <= 12);
  assert.ok(patients.every((d) => d.label.show === true), "every patient is labelled");
  const text = await page.locator(".chart-graph svg").textContent();
  for (const d of patients) assert.ok(text.includes(d.subjectId), `${d.subjectId} is drawn with its label`);
  await clean(page);
});

// The boxes of the node labels the chart draws: its svg texts that carry a node's label.
async function labelBoxes(page) {
  return page.evaluate(() => {
    const data = echarts.getInstanceByDom(document.querySelector(".chart-graph")).getOption().series[0].data;
    const byLabel = new Map(data.map((d) => [d.id.slice(d.id.indexOf(":") + 1), d.type]));
    const out = [];
    document.querySelectorAll(".chart-graph svg text").forEach((t) => {
      const text = t.textContent.trim();
      if (!byLabel.has(text)) return;
      const r = t.getBoundingClientRect();
      if (r.width > 0 && r.height > 0 && getComputedStyle(t).display !== "none") out.push({ text, left: r.left, top: r.top, right: r.right, bottom: r.bottom });
    });
    return out;
  });
}
function overlaps(boxes, tol) {
  const hits = [];
  for (let i = 0; i < boxes.length; i++) {
    for (let j = i + 1; j < boxes.length; j++) {
      const a = boxes[i], b = boxes[j];
      if (Math.min(a.right, b.right) - Math.max(a.left, b.left) > tol && Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > tol) hits.push(a.text + " / " + b.text);
    }
  }
  return hits;
}

test("wide graph at 1440 px: no two visible labels overlap, on every fixture, with or without a selection", async () => {
  for (const fixture of ["large", "default", "edge", "statin"]) {
    const page = await h.open(env, { fixture, width: 1440 });
    assert.deepEqual(overlaps(await labelBoxes(page), 1), [], `${fixture}: labels overlap`);
    const id = (await page.locator(".row-btn").first().textContent()).trim();
    await selectInTable(page, id);
    assert.deepEqual(overlaps(await labelBoxes(page), 1), [], `${fixture} with ${id} selected: labels overlap`);
    await clean(page);
  }
});

test("a selected patient's label is drawn whole inside the graph, wide and narrow, on every fixture", async () => {
  for (const width of [1440, 390]) {
    for (const fixture of ["large", "default", "edge", "statin"]) {
      const page = await h.open(env, { fixture, width });
      const id = (await page.locator(".row-btn").first().textContent()).trim();
      await selectInTable(page, id);
      const frame = await page.locator(".chart-graph").evaluate((n) => { const r = n.getBoundingClientRect(); return { left: r.left, right: r.right, top: r.top, bottom: r.bottom }; });
      const box = (await labelBoxes(page)).find((b) => b.text === id);
      assert.ok(box, `${fixture} at ${width}: the selected patient ${id} is labelled`);
      assert.ok(box.left >= frame.left && box.right <= frame.right && box.top >= frame.top && box.bottom <= frame.bottom,
        `${fixture} at ${width}: the label of ${id} is cut by the graph's edge: ${JSON.stringify(box)} in ${JSON.stringify(frame)}`);
      await clean(page);
    }
  }
});

test("wide graph at 1440 px: a hidden patient label shows on hover and on keyboard focus, and goes with them", async () => {
  const page = await h.open(env, { fixture: "large", width: 1440 });
  const data = (await h.chartOption(page, ".chart-graph")).series[0].data;
  assert.ok(data.length > 40, "the large graph is over the wide limit");
  const hidden = data.filter((d) => d.type === "Patient" && !d.label.show);
  assert.ok(hidden.length > 0);
  const labels = async () => { await page.waitForTimeout(150); return (await labelBoxes(page)).map((b) => b.text); };
  // a hidden patient whose button is the topmost at its own centre (nodes can lie close together)
  const spot = await page.evaluate((ids) => {
    const buttons = [...document.querySelectorAll(".chart-graph-nodes button")];
    const hiddenNames = new Set(ids);
    const free = buttons.find((b) => {
      if (!hiddenNames.has(b.getAttribute("aria-label"))) return false;
      b.scrollIntoView({ block: "center" });
      const r = b.getBoundingClientRect();
      return document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2) === b;
    });
    const r = free.getBoundingClientRect();
    return { name: free.getAttribute("aria-label"), x: r.left + r.width / 2, y: r.top + r.height / 2 };
  }, hidden.map((d) => d.id.slice("Patient:".length)));
  const target = { label: spot.name };
  const node = page.locator(".chart-graph-nodes").getByRole("button", { name: target.label, exact: true });
  assert.ok(!(await labels()).includes(target.label));
  // every patient node is reachable and named, drawn or not
  assert.equal(await page.locator(".chart-graph-nodes button").count(), data.filter((d) => d.type === "Patient").length);
  await page.mouse.move(spot.x, spot.y);
  assert.ok((await labels()).includes(target.label), "label on hover");
  await page.mouse.move(0, 0);
  assert.ok(!(await labels()).includes(target.label), "label gone with the pointer");
  await node.focus();
  assert.ok((await labels()).includes(target.label), "label on focus");
  await node.blur();
  assert.ok(!(await labels()).includes(target.label), "label gone with the focus");
  // by keyboard: Tab arrives on a patient node
  await page.locator(".chart-graph-nodes button").first().focus();
  await page.keyboard.press("Tab");
  const second = await page.evaluate(() => document.activeElement.getAttribute("aria-label"));
  assert.ok((await labels()).includes(second), "Tab moves the label with the focus");
  await clean(page);
});

test("evidence: the note is the fixture's text with its spans marked, numbered and listed", async () => {
  const fx = F("default");
  const page = await h.open(env);
  await selectInTable(page, "10001");
  const ev = rowsOf(fx, "evidence").filter((r) => r.subject_id === "10001");
  const notes = [...new Set(ev.map((r) => r.note_id))];
  for (const [i, id] of notes.entries()) {
    const mine = ev.filter((r) => r.note_id === id);
    const note = page.locator(".note").nth(i);
    assert.ok((await note.locator(".note-id").textContent()).includes(id));
    const text = mine[0].text;
    const plain = await note.locator(".note-text").evaluate((n) => { const c = n.cloneNode(true); c.querySelectorAll("sup").forEach((s) => s.remove()); return c.textContent; });
    assert.equal(plain, text, "the whole text, once");
    const drugMarks = await note.locator(".note-text mark.drug").allTextContents();
    assert.deepEqual(drugMarks, mine.filter((r) => !r.kind.endsWith("_strength")).map((r) => text.slice(r.start, r.end)));
    const strengthMarks = await note.locator(".note-text mark.strength").allTextContents();
    assert.deepEqual(strengthMarks, mine.filter((r) => r.kind.endsWith("_strength")).map((r) => text.slice(r.start, r.end)));
    const sups = await note.locator(".note-text sup").allTextContents();
    assert.deepEqual(sups, mine.map((r, k) => (r.kind.endsWith("_strength") ? String(k + 1) : null)).filter(Boolean));
    const facts = await note.locator(".fact").allTextContents();
    assert.deepEqual(facts, mine.map((r) => `${r.fact} · characters ${r.start} to ${r.end}`));
  }
  const key = await page.locator("#s-evidence").textContent();
  assert.ok(key.includes("Drug mention") && key.includes("Strength") && key.includes("Only the passages that support a fact are marked."));
  assert.equal(await page.locator("mark.drug").first().evaluate((e) => getComputedStyle(e).textDecorationStyle), "solid");
  assert.equal(await page.locator("mark.strength").first().evaluate((e) => getComputedStyle(e).textDecorationStyle), "dotted");
  await clean(page);
});

test("evidence: overlapping and out-of-range spans, an astral character, a fact with no span, a cut cell", async () => {
  const fx = F("edge");
  const page = await h.open(env, { fixture: "edge" });
  const ev = rowsOf(fx, "evidence");
  const first = ev[0].subject_id;
  await selectInTable(page, first);
  const overlap = page.locator(".note").nth(0);
  const text = ev[0].text;
  const plain = async (n) => n.locator(".note-text").evaluate((e) => { const c = e.cloneNode(true); c.querySelectorAll("sup").forEach((s) => s.remove()); return c.textContent; });
  assert.equal(await plain(overlap), text);
  assert.ok(await overlap.locator(".note-text mark.drug mark.strength").count() >= 1, "a drug and a strength over the same characters nest");
  const facts = await overlap.locator(".fact").allTextContents();
  assert.equal(facts.length, 6);
  assert.equal(facts[5], "warfarin", "a fact with no span has no range");
  assert.equal(facts[4], "ibuprofen: 600 mg · characters 60 to 70", "a span outside the text is listed as given");
  const strengthText = await overlap.locator(".note-text mark.strength").allTextContents();
  assert.ok(strengthText.every((t) => text.includes(t)));
  assert.ok(!strengthText.join("").includes("undefined"));
  const astral = page.locator(".note").nth(1);
  assert.equal(await plain(astral), ev.find((r) => r.note_id === "note-astral").text);
  assert.deepEqual(await astral.locator(".note-text mark.drug").allTextContents(), ["coumadin"]);
  assert.deepEqual(await astral.locator(".note-text mark.strength").allTextContents(), ["3 mg"]);
  // a cut cell
  const second = ev.find((r) => r.note_id === "note-cut").subject_id;
  await selectInTable(page, second);
  const cut = page.locator(".note").first();
  assert.equal(await plain(cut), ev.find((r) => r.note_id === "note-cut").text.text);
  assert.deepEqual(await cut.locator(".note-text mark.drug").allTextContents(), ["coumadin"], "the span at 80 to 90 is outside the cut text");
  assert.equal(await cut.locator(".note-text mark.strength").count(), 0, "a span across the cut marks nothing");
  assert.ok((await cut.textContent()).includes("The text of this note is shown cut."));
  assert.equal(await cut.locator(".fact").count(), 3);
  await clean(page);
});

test("evidence: a note that is not in the notes table still lists its facts", async () => {
  const fx = F("default");
  for (const r of fx.tables.evidence.rows) r[7] = null;
  fs.writeFileSync(path.join(__dirname, "fixtures", "no_text.json"), JSON.stringify(fx));
  const page = await h.open(env, { fixture: "no_text" });
  await selectInTable(page, "10001");
  assert.ok((await page.locator(".note").first().textContent()).includes("The text of this note is not available."));
  assert.ok(await page.locator(".fact").count() > 0);
  assert.equal(await page.locator("mark").count() - 2, 0, "only the key's two marks");
  await clean(page);
});

test("the investigation link only with the action, and it sends the selected patient or {}", async () => {
  let page = await h.open(env, { actions: "" });
  assert.equal(await page.getByRole("button", { name: "Open as an investigation" }).count(), 0);
  await clean(page);
  page = await h.open(env);
  const link = page.getByRole("button", { name: "Open as an investigation" });
  await link.click();
  await selectInTable(page, "10002");
  await link.click();
  const calls = await page.evaluate(() => window.__host.actions);
  assert.deepEqual(calls, [
    { name: "open-investigation", payload: {} },
    { name: "open-investigation", payload: { subject_id: "10002" } },
  ]);
  await clean(page);
});

test("Connections and Evidence sit side by side, 3fr and 2fr, and stack at 760 px or less", async () => {
  let page = await h.open(env, { width: 1100 });
  const box = async (sel) => page.locator(sel).boundingBox();
  let a = await box("#s-connections"), b = await box("#s-evidence");
  assert.ok(Math.abs(a.y - b.y) < 6 && b.x > a.x);
  assert.ok(Math.abs(a.width / b.width - 1.5) < 0.1, `${a.width} / ${b.width}`);
  await clean(page);
  for (const width of [800, 700]) {
    page = await h.open(env, { width });
    a = await box("#s-connections"); b = await box("#s-evidence");
    // the container is the page less its padding: 800 - 32 = 768 is above 760, so 700 stacks
    if (width === 800) assert.ok(b.x > a.x, "768 px container: still side by side");
    else assert.ok(b.y > a.y + a.height - 1 && Math.abs(a.x - b.x) < 2, "stacked");
    await clean(page);
  }
  page = await h.open(env, { width: 792 }); // a container of exactly 760 px stacks
  a = await box("#s-connections"); b = await box("#s-evidence");
  assert.ok(b.y > a.y + a.height - 1, "760 px stacks");
  await clean(page);
});

// ---- 1. criteria ---------------------------------------------------------------------------------

test("criteria: the chips, the first 4 terms and a +N more chip that expands in place", async () => {
  const page = await h.open(env);
  const chips = await page.locator(".chips .chip:not(.chip-group)").allTextContents();
  assert.deepEqual(chips.slice(0, 2), ["Query: Patients on a drug together with an interacting drug", "primary drug: warfarin"]);
  assert.deepEqual(chips.slice(2, 6), ["ibuprofen", "naproxen", "diclofenac", "indometacin"]);
  const more = page.locator(".chip-more");
  assert.equal(await more.textContent(), "+5 more");
  assert.equal(await more.getAttribute("aria-expanded"), "false");
  await more.click();
  assert.equal(await more.getAttribute("aria-expanded"), "true");
  assert.equal(await page.locator(".chip-term").count(), 9);
  assert.equal(await more.textContent(), "Show fewer");
  await more.click();
  assert.equal(await page.locator(".chip-term").count(), 4);
  await clean(page);
});

test("criteria: a viewer who may not run sees no Edit criteria", async () => {
  const page = await h.open(env, { canRun: false });
  assert.equal(await page.getByRole("button", { name: "Edit criteria" }).count(), 0);
  assert.equal(await page.locator(".chip").count() > 0, true);
  await clean(page);
  const runner = await h.open(env);
  assert.equal(await runner.getByRole("button", { name: "Edit criteria" }).count(), 1);
  await clean(runner);
});

test("criteria edit: startRun gets exactly the declared names and the joined terms", async () => {
  const page = await h.open(env, { cfg: { startRunDelay: 400 } });
  await page.getByRole("button", { name: "Edit criteria" }).click();
  const run = page.getByRole("button", { name: "Run", exact: true });
  assert.equal(await run.isDisabled(), true, "nothing differs yet");
  assert.equal((await page.locator(".changes").textContent()), "Changes: none yet");
  assert.ok((await page.locator(".run-note").textContent()) === "Running writes a new version of the result. The one you see stays until it is ready.");
  await page.getByLabel("Primary drug").fill("aspirin");
  assert.equal(await run.isDisabled(), false);
  await page.getByLabel("Primary drug").fill("warfarin");
  assert.equal(await run.isDisabled(), true, "back to the shown value");
  await page.getByLabel("Primary drug").fill("aspirin");
  await page.getByRole("button", { name: "Remove ibuprofen" }).click();
  const field = page.getByLabel("Interacting drugs");
  await field.fill("celecoxib");
  await field.press("Enter");
  await field.fill("etoricoxib,");
  const changes = await page.locator(".changes").textContent();
  assert.ok(changes.includes("primary drug warfarin → aspirin") && changes.includes("added celecoxib, etoricoxib") && changes.includes("removed ibuprofen"), changes);
  await run.click();
  assert.equal(await run.isDisabled(), true, "disabled while a run is starting");
  await page.waitForFunction(() => !document.querySelector(".editor"));
  const calls = await page.evaluate(() => window.__host.startRuns);
  assert.equal(calls.length, 1);
  assert.deepEqual(Object.keys(calls[0].criteria).sort(), ["interacting_terms", "primary_drug"]);
  assert.deepEqual(calls[0].criteria, {
    primary_drug: "aspirin",
    interacting_terms: "naproxen,diclofenac,indometacin,ketorolac,aspirin,ketoprofen,dexketoprofen,meloxicam,celecoxib,etoricoxib",
  });
  assert.equal(calls[0].activation, true, "from the viewer's own click");
  assert.ok((await page.locator(".run-started").textContent()).startsWith("A new run has started."));
  await clean(page);
});

test("criteria edit: a term is removed with a 24 px button, cancel leaves the run as shown, limits hold", async () => {
  const page = await h.open(env);
  await page.getByRole("button", { name: "Edit criteria" }).click();
  const x = await page.getByRole("button", { name: "Remove ibuprofen" }).boundingBox();
  assert.equal(x.width, 24); assert.equal(x.height, 24);
  const run = page.getByRole("button", { name: "Run", exact: true });
  await page.getByLabel("Primary drug").fill("   ");
  assert.equal(await run.isDisabled(), true);
  assert.ok((await page.locator(".field-error").first().textContent()) === "This field must not be empty.");
  await page.getByLabel("Primary drug").fill("a".repeat(129));
  assert.equal(await run.isDisabled(), true);
  assert.ok((await page.locator(".field-error").first().textContent()).includes("128 bytes"));
  await page.getByLabel("Primary drug").fill("é".repeat(64)); // 128 bytes: allowed
  assert.equal(await run.isDisabled(), false);
  await page.getByLabel("Primary drug").fill("é".repeat(65)); // 130 bytes
  assert.equal(await run.isDisabled(), true);
  await page.getByRole("button", { name: "Cancel" }).click();
  assert.equal(await page.locator(".editor").count(), 0);
  assert.equal(await page.evaluate(() => window.__host.startRuns.length), 0);
  await clean(page);
});

test("criteria edit: a rejected startRun shows its words under the buttons", async () => {
  const expected = {
    too_fast: "This app was run too often in the last hour. Try again later.",
    no_access: "You do not have access to everything this needs.",
    invalid: "The value of “Primary drug” is not accepted.",
    unknown: "The run could not be started.",
  };
  for (const [code, words] of Object.entries(expected)) {
    const page = await h.open(env, { cfg: { startRunError: code } });
    await page.getByRole("button", { name: "Edit criteria" }).click();
    await page.getByLabel("Primary drug").fill("aspirin");
    await page.getByRole("button", { name: "Run", exact: true }).click();
    const alert = page.getByRole("alert");
    await alert.waitFor();
    assert.equal(await alert.textContent(), words);
    assert.equal(await page.getByRole("button", { name: "Run", exact: true }).isDisabled(), false, "can try again");
    await clean(page);
  }
  const de = await h.open(env, { locale: "de", cfg: { startRunError: "too_fast" } });
  await de.getByRole("button", { name: "Kriterien bearbeiten" }).click();
  await de.getByLabel("Hauptarzneimittel").fill("aspirin");
  await de.getByRole("button", { name: "Ausführen", exact: true }).click();
  assert.equal(await de.getByRole("alert").textContent(), "Diese App wurde in der letzten Stunde zu oft ausgeführt. Versuchen Sie es später erneut.");
  await clean(de);
});

// ---- states ----------------------------------------------------------------------------------------

test("loading: every section shows its title and a quiet box with the word Loading", async () => {
  const page = await h.open(env, { wait: false, cfg: { delays: { narrowing: 2500, cohort: 2500, makeup: 2500, connections: 2500 } } });
  await page.waitForSelector(".quiet-loading");
  await page.waitForTimeout(300);
  const titles = await page.locator("h2").allTextContents();
  assert.ok(titles.includes("How the cohort narrows") && titles.includes("Who is in it") && titles.includes("Connections"));
  const boxes = await page.locator(".quiet-loading").allTextContents();
  assert.ok(boxes.length >= 4 && boxes.every((t) => t === "Loading"));
  const heights = await page.locator(".quiet-loading").evaluateAll((els) => els.map((e) => e.getBoundingClientRect().height));
  assert.ok(heights.every((v) => v >= 132));
  await page.waitForFunction(() => !document.querySelector(".quiet-loading"), null, { timeout: 15000 });
  await clean(page);
});

test("loading: no animation under prefers-reduced-motion, and it lasts one second at most", async () => {
  let page = await h.open(env, { wait: false, reducedMotion: true, cfg: { delays: { narrowing: 1500 } } });
  await page.waitForSelector(".quiet-loading .quiet-text");
  assert.equal(await page.locator(".quiet-loading .quiet-text").first().evaluate((e) => getComputedStyle(e).animationName), "none");
  await clean(page);
  page = await h.open(env, { wait: false, cfg: { delays: { narrowing: 1500 } } });
  await page.waitForSelector(".quiet-loading .quiet-text");
  const a = await page.locator(".quiet-loading .quiet-text").first().evaluate((e) => { const s = getComputedStyle(e); return [s.animationDuration, s.animationIterationCount]; });
  assert.deepEqual(a, ["1s", "1"]);
  await clean(page);
});

test("error: the no-access sentences name no table and take no parameter", () => {
  const S = h.strings();
  for (const key of ["errNoAccess", "runNoAccess"]) {
    for (const lang of ["en", "de"]) assert.ok(!/\{|table|Tabelle/i.test(S[key][lang]), `${key}.${lang}`);
  }
  assert.equal(S.errNoAccess.en, "You do not have access to this part.");
  assert.equal(S.errNoAccess.de, "Sie haben keinen Zugriff auf diesen Teil.");
});

test("error: words by code, for the table's declared name", async () => {
  const cases = {
    no_access: ["narrowing", "You do not have access to this part."],
    no_run: ["narrowing", "This app has no result yet."],
    unknown: ["narrowing", "This part could not be loaded."],
  };
  for (const [code, [table, words]] of Object.entries(cases)) {
    const page = await h.open(env, { cfg: { errors: { [table]: [code] } } });
    const box = page.locator("#s-narrows .quiet-error");
    assert.equal((await box.locator(".quiet-text").textContent()), words);
    if (code === "no_access") assert.ok(!words.includes(table), "a member is not shown a table's name");
    assert.equal(await box.getByRole("button", { name: "Try again" }).count(), code === "unknown" ? 1 : 0);
    if (code === "unknown") {
      await box.getByRole("button", { name: "Try again" }).click();
      await h.ready(page);
      assert.equal(await page.locator("#s-narrows .quiet-error").count(), 0);
    }
    assert.equal(await page.locator("#s-who .chart").count() > 0, true, "the other sections load");
    await clean(page);
  }
  const page = await h.open(env, { cfg: { errors: { connections: ["no_access"] } } });
  assert.equal(await page.locator("#s-connections .quiet-text").textContent(), "You do not have access to this part.");
  await clean(page);
});

test("error: too many requests loads again after 5 s once, then offers Try again", async () => {
  let page = await h.open(env, { clock: true, wait: false, cfg: { errors: { cohort: ["too_many"] } } });
  await page.waitForSelector("#s-who .quiet-error");
  assert.equal(await page.locator("#s-who .quiet-error .quiet-text").textContent(), "Too many requests. This part loads again shortly.");
  assert.equal(await page.locator("#s-who .quiet-error button").count(), 0, "no button during the automatic retry");
  assert.equal(await page.evaluate(() => window.__host.log.filter((l) => l.name === "cohort").length), 1);
  await page.clock.fastForward(4000);
  assert.equal(await page.evaluate(() => window.__host.log.filter((l) => l.name === "cohort").length), 1, "not before 5 s");
  await page.clock.fastForward(1500);
  await page.waitForSelector(".cohort-table");
  assert.equal(await page.evaluate(() => window.__host.log.filter((l) => l.name === "cohort").length), 2);
  await clean(page);
  page = await h.open(env, { clock: true, wait: false, cfg: { errors: { cohort: ["too_fast", "too_fast"], narrowing: ["too_many", "too_many"] } } });
  await page.waitForSelector("#s-who .quiet-error");
  await page.clock.fastForward(5500);
  await page.waitForSelector("#s-who .quiet-error button");
  await page.waitForSelector("#s-narrows .quiet-error button");
  assert.equal(await page.evaluate(() => window.__host.log.filter((l) => l.name === "cohort").length), 2, "one automatic retry only");
  await page.clock.fastForward(20000);
  assert.equal(await page.evaluate(() => window.__host.log.filter((l) => l.name === "cohort").length), 2);
  await page.locator("#s-who .quiet-error").getByRole("button", { name: "Try again" }).click();
  await page.waitForSelector(".cohort-table");
  await clean(page);
});

test("error: evidence has its own box, and a retry reads it again", async () => {
  const page = await h.open(env, { cfg: { errors: { evidence: ["unknown"] } } });
  await page.locator(".row-btn", { hasText: "10001" }).first().click();
  await page.waitForSelector("#s-evidence .quiet-error");
  assert.equal(await page.locator("#s-evidence .quiet-text").textContent(), "This part could not be loaded.");
  await page.locator("#s-evidence").getByRole("button", { name: "Try again" }).click();
  await page.waitForSelector(".note");
  assert.ok(await page.locator(".fact").count() > 0);
  await clean(page);
});

test("no run yet: the sections say so", async () => {
  const page = await h.open(env, { noRun: true, wait: false });
  await page.waitForSelector("#s-narrows .quiet-error");
  assert.equal(await page.locator("#s-narrows .quiet-text").textContent(), "This app has no result yet.");
  assert.equal(await page.evaluate(() => window.__host.log.length), 0);
  await clean(page);
});

test("empty cohort: criteria and bars as usual, then one quiet box", async () => {
  const fx = F("empty");
  const page = await h.open(env, { fixture: "empty" });
  assert.deepEqual(await page.locator("h2").allTextContents(), ["Criteria", "How the cohort narrows"]);
  const opt = await h.chartOption(page, ".chart-narrowing");
  assert.deepEqual(opt.series[0].data, rowsOf(fx, "narrowing").map((r) => r.patients));
  assert.equal(opt.series[0].data.at(-1), 0);
  assert.equal(await page.locator(".quiet-empty").count(), 1);
  assert.equal(await page.locator(".quiet-empty").textContent(), "No patient matches these criteria.");
  assert.equal(await page.locator(".cohort-table, .chart-graph, .chart-drugs").count(), 0);
  await clean(page);
});

// ---- the rules of reading --------------------------------------------------------------------------

test("tables load in order, at most two at a time, and evidence only on selection", async () => {
  const page = await h.open(env, { cfg: { delays: { narrowing: 250, cohort: 250, makeup: 250, connections: 250 } } });
  const log = await page.evaluate(() => window.__host.log.map((l) => l.name));
  assert.deepEqual(log, ["narrowing", "cohort", "makeup", "connections"]);
  assert.ok((await page.evaluate(() => window.__host.maxInflight)) <= 2);
  assert.equal(await page.evaluate(() => window.__host.maxInflight), 2);
  const options = await page.evaluate(() => window.__host.log.map((l) => l.options));
  assert.ok(options.every((o) => o.limit <= 500));
  assert.equal(options[1].limit, 500, "the first 500 of cohort");
  await selectInTable(page, "10001");
  const last = await page.evaluate(() => window.__host.log.at(-1));
  assert.equal(last.name, "evidence");
  assert.deepEqual(last.options.where, { column: "subject_id", value: "10001" });
  await clean(page);
});

test("a response for a run that is no longer shown is dropped", async () => {
  const stale = F("default"), fresh = F("statin");
  const page = await h.open(env, { wait: false, cfg: { alt: ["statin"], delays: { narrowing: 900 } } });
  await page.waitForSelector(".quiet-loading");
  await page.evaluate(() => { window.__host.delays.narrowing = 0; window.__host.showRun("statin", "2025-01-16T09:00:00Z"); });
  await page.waitForFunction(() => document.querySelector(".cohort-table"));
  await page.waitForTimeout(1500); // the slow answer for the old run arrives now
  const opt = await h.chartOption(page, ".chart-narrowing");
  assert.deepEqual(opt.series[0].data, rowsOf(fresh, "narrowing").map((r) => r.patients));
  assert.notDeepEqual(opt.series[0].data, rowsOf(stale, "narrowing").map((r) => r.patients));
  const ranAts = await page.evaluate(() => window.__host.log.filter((l) => l.name === "narrowing").map((l) => l.ranAt));
  assert.equal(ranAts.length, 2);
  assert.equal(await page.locator(".cohort-table tbody tr").count(), rowsOf(fresh, "cohort").length);
  await clean(page);
});

test("a response for a patient no longer selected is dropped, and a new run clears the selection", async () => {
  const page = await h.open(env, { cfg: { alt: ["statin"], delays: { evidence: 700 } } });
  await page.locator(".row-btn", { hasText: "10001" }).first().click();
  await page.evaluate(() => { window.__host.delays.evidence = 0; });
  await page.locator(".row-btn", { hasText: "10002" }).first().click();
  await page.waitForFunction(() => document.querySelector(".evidence-patient strong")?.textContent === "10002");
  await page.waitForTimeout(1200);
  assert.equal(await page.locator(".evidence-patient strong").textContent(), "10002");
  const fx = F("default");
  assert.equal(await page.locator(".fact").count(), rowsOf(fx, "evidence").filter((r) => r.subject_id === "10002").length);
  await page.evaluate(() => window.__host.showRun("statin", "2025-01-16T09:00:00Z"));
  await page.waitForFunction(() => document.querySelector("#s-evidence .quiet-none"));
  await page.waitForFunction(() => document.querySelector(".cohort-table") && !document.querySelector(".quiet-loading"));
  assert.equal(await page.locator("tr[aria-selected=true]").count(), 0);
  await clean(page);
});

test("the theme change re-applies the colours of the charts", async () => {
  const page = await h.open(env, { scheme: "light" });
  const color = async () => (await h.chartOption(page, ".chart-narrowing")).series[0].itemStyle.color;
  assert.equal(await color(), "#2563eb");
  await page.evaluate(() => window.__host.setScheme("dark"));
  await page.waitForFunction(() => echarts.getInstanceByDom(document.querySelector(".chart-narrowing")).getOption().series[0].itemStyle.color === "#6ea1ff");
  assert.equal(await color(), "#6ea1ff");
  await clean(page);
});

// ---- languages, size, requests, accessibility -------------------------------------------------------

function englishOnly(strings) {
  // the static pieces of each English text that differs from the German one
  return Object.entries(strings)
    .filter(([, v]) => v.en !== v.de)
    .map(([key, v]) => ({ key, pieces: v.en.split(/\{\w+\}/).map((s) => s.trim()).filter((s) => s.length >= 4) }))
    .filter((e) => e.pieces.length);
}

test("every key has English and German, and every key the code uses exists", async () => {
  const S = h.strings();
  for (const [key, v] of Object.entries(S)) {
    assert.ok(typeof v.en === "string" && v.en.length > 0, `${key} has no English`);
    assert.ok(typeof v.de === "string" && v.de.length > 0, `${key} has no German`);
    assert.deepEqual(v.en.match(/\{\w+\}/g) || [], v.de.match(/\{\w+\}/g) || [], `${key}: the same values in both`);
    // German is its own text: only these read the same in both languages
    const same = ["band.18_39", "band.40_64", "band.65_79", "legendPatient", "edgeOther"];
    assert.equal(v.en === v.de, same.includes(key), `${key}: German must differ from English${same.includes(key) ? " (not here)" : ""}`);
  }
  const used = new Set();
  for (const file of fs.readdirSync(h.APP).filter((f) => f.endsWith(".js") && f !== "strings.js")) {
    const text = fs.readFileSync(path.join(h.APP, file), "utf8");
    for (const m of text.matchAll(/\bt\("([^"]+)"/g)) used.add(m[1]);
    for (const m of text.matchAll(/(?:\[|,\s)"([a-zA-Z]+)"(?=[,\]])/g)) if (S[m[1]]) used.add(m[1]);
  }
  for (const key of used) assert.ok(S[key], `the code uses ${key}, which has no entry`);
  for (const key of ["step.all_patients", "step.on_primary_drug", "step.with_interacting_drug", "band.under_18", "band.unknown", "gender.F", "gender.M"]) assert.ok(S[key], key);
  assert.ok(used.size > 50);
});

// Everything a viewer can read or hear: text, and the attributes that carry words.
function readable(page) {
  return page.evaluate(() => {
    const clone = document.body.cloneNode(true);
    clone.querySelectorAll("script,style").forEach((n) => n.remove());
    const items = [];
    const walker = document.createTreeWalker(clone, NodeFilter.SHOW_TEXT);
    for (let n = walker.nextNode(); n; n = walker.nextNode()) if (n.textContent.trim()) items.push(n.textContent.trim());
    clone.querySelectorAll("[aria-label],[placeholder],[title]").forEach((e) => {
      for (const a of ["aria-label", "placeholder", "title"]) if (e.getAttribute(a)) items.push(e.getAttribute(a));
    });
    return items;
  });
}

test("a German run shows no English string, in text or attributes, and an English run no German one", async () => {
  const S = h.strings();
  for (const fixture of ["default", "large", "empty"]) {
    const de = await h.open(env, { fixture, locale: "de" });
    if (fixture !== "empty") {
      await de.locator(".row-btn").first().click();
      await de.waitForFunction(() => !document.querySelector("#s-evidence .quiet-loading"));
      await de.locator(".chip-more").click();
      await de.getByRole("button", { name: "Kriterien bearbeiten" }).click();
    }
    const items = await readable(de);
    const joined = items.join(" | ");
    const text = await h.visibleText(de);
    assert.equal(await de.evaluate(() => document.documentElement.lang), "de");
    const found = Object.entries(S).filter(([, v]) => v.en !== v.de).filter(([, v]) => {
      const pieces = v.en.split(/\{\w+\}/).map((x) => x.trim()).filter(Boolean);
      if (pieces.length === 1 && !/\{/.test(v.en)) return items.includes(v.en) || joined.includes(v.en) && v.en.length >= 12;
      return pieces.some((p) => p.length >= 4) && pieces.filter((p) => p.length >= 4).every((p) => joined.includes(p) || text.includes(p));
    }).map(([k]) => k);
    assert.deepEqual(found, [], `English left in the German page: ${found}`);
    assert.ok(text.includes("Patienten") && text.includes("Arzneimittel"));
    await clean(de);
    const en = await h.open(env, { fixture, locale: "en" });
    const textEn = (await readable(en)).join(" | ");
    const germanFound = Object.entries(S).filter(([, v]) => v.en !== v.de && v.de.length > 12 && !v.de.includes("{") && textEn.includes(v.de));
    assert.deepEqual(germanFound.map(([k]) => k), []);
    await clean(en);
  }
});

test("a language the host does not know is English", async () => {
  const page = await h.open(env, { locale: "fr" });
  assert.equal(await page.locator("h1").textContent(), "Patient cohort app");
  await clean(page);
});

test("numbers and dates follow the locale", async () => {
  const page = await h.open(env, { fixture: "large", locale: "de" });
  assert.ok((await page.locator(".table-meta").textContent()).includes("500 von 100.000 angezeigt"));
  assert.ok((await page.locator("[data-part=connections-foot]").textContent()).includes("300 von 100.009 angezeigt"));
  assert.match(await page.locator(".cohort-table tbody tr td:nth-child(2)").first().textContent(), /^\d{2}\.\d{2}\.\d{4}$/);
  await clean(page);
});

test("no horizontal page scroll from 390 px to 1440 px, in either language and every state", async () => {
  const states = [
    { fixture: "default" }, { fixture: "large" }, { fixture: "edge" }, { fixture: "empty" }, { fixture: "statin", locale: "de" },
  ];
  for (const width of [390, 768, 1024, 1440]) {
    for (const s of states) {
      const page = await h.open(env, { ...s, width, scale: 1 });
      await page.locator(".row-btn").first().click().catch(() => {});
      await page.waitForTimeout(150);
      const m = await page.evaluate(() => ({ doc: document.documentElement.scrollWidth, win: window.innerWidth }));
      assert.ok(m.doc <= m.win, `${JSON.stringify(s)} at ${width}: ${m.doc} > ${m.win}`);
      if (width === 390 && s.fixture === "default") {
        const box = await page.locator(".table-box").evaluate((e) => [e.scrollWidth, e.clientWidth]);
        assert.ok(box[0] > box[1], "the table scrolls inside its box");
        await page.getByRole("button", { name: s.locale === "de" ? "Kriterien bearbeiten" : "Edit criteria" }).click();
        const e = await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth);
        assert.ok(e, "the editor too");
      }
      await clean(page);
    }
  }
});

test("the page makes no request but its own page, the two libraries and the stand-in host", async () => {
  const page = await h.open(env, { fixture: "large" });
  await page.locator(".row-btn").first().click();
  await page.waitForFunction(() => !document.querySelector("#s-evidence .quiet-loading"));
  assert.deepEqual([...new Set(page.requests)].sort(), ["/", "/__stand-in-host.js", "/lib/charts.js", "/lib/react.js"]);
  await clean(page);
});

async function checks(page) {
  return page.evaluate(() => {
    const out = [];
    const name = (el) => {
      if (el.getAttribute("aria-label")) return el.getAttribute("aria-label");
      if (el.getAttribute("aria-labelledby")) return document.getElementById(el.getAttribute("aria-labelledby"))?.textContent || "";
      if (el.labels && el.labels.length) return el.labels[0].textContent;
      return el.textContent.trim();
    };
    document.querySelectorAll("button, input, select, textarea, a[href], [role=button], [role=img], [role=region]").forEach((el) => {
      if (!name(el)) out.push("no name: " + el.outerHTML.slice(0, 80));
    });
    const mains = document.querySelectorAll("main, [role=main]").length;
    if (mains !== 1) out.push("main count " + mains);
    let level = 0;
    document.querySelectorAll("h1,h2,h3,h4,h5,h6").forEach((hd) => {
      const n = +hd.tagName[1];
      if (level === 0 && n !== 1) out.push("first heading is h" + n);
      if (n > level + 1) out.push(`heading jumps h${level} to h${n}`);
      level = n;
    });
    if (document.querySelectorAll("h1").length !== 1) out.push("h1 count");
    const ids = [...document.querySelectorAll("[id]")].map((e) => e.id);
    if (new Set(ids).size !== ids.length) out.push("duplicate ids");
    if (!document.documentElement.lang) out.push("no lang");
    document.querySelectorAll("section").forEach((s) => { if (!s.getAttribute("aria-labelledby")) out.push("section without a name"); });
    return out;
  });
}

test("every control has a name, one main, headings in order, sections are named", async () => {
  for (const [opts, select, edit] of [
    [{ fixture: "default" }, true, true],
    [{ fixture: "default", locale: "de" }, true, true],
    [{ fixture: "empty" }, false, false],
    [{ fixture: "default", canRun: false }, false, false],
  ]) {
    const page = await h.open(env, opts);
    if (select) await selectInTable(page, "10001");
    if (edit) await page.getByRole("button", { name: /bearbeiten|Edit criteria/ }).click();
    assert.deepEqual(await checks(page), [], JSON.stringify(opts));
    await clean(page);
  }
  const page = await h.open(env, { fixture: "default" });
  assert.deepEqual(await page.locator("h2").allTextContents(), ["Criteria", "How the cohort narrows", "Who is in it", "Connections", "Evidence"]);
  assert.equal(await page.locator("main h2").count(), 5);
  await clean(page);
});

test("every control can be reached by keyboard and shows a focus ring", async () => {
  const page = await h.open(env, { fixture: "default" });
  const total = await page.evaluate(() => document.querySelectorAll("button, input, [tabindex='0']").length);
  const seen = [];
  await page.keyboard.press("Tab");
  for (let i = 0; i < total + 2; i++) {
    const info = await page.evaluate(() => {
      const el = document.activeElement;
      if (!el || el === document.body) return null;
      const own = getComputedStyle(el);
      const after = getComputedStyle(el, "::after");
      const ring = (s) => s.outlineStyle !== "none" && parseFloat(s.outlineWidth) >= 2;
      return { tag: el.tagName, text: el.textContent.trim().slice(0, 20), ring: ring(own) || ring(after) };
    });
    if (!info) break;
    seen.push(info);
    assert.ok(info.ring, `no focus ring on ${info.tag} ${info.text}`);
    await page.keyboard.press("Tab");
  }
  assert.equal(seen.length, 16, "the +N chip, Edit criteria, the table box, 9 rows, the 3 patients of the graph, the investigation link");
  assert.ok(seen.some((s) => s.tag === "BUTTON" && /^1000/.test(s.text)), "the table rows are stops");
  // a row is selected with the keyboard
  await page.locator(".row-btn").nth(2).focus();
  await page.keyboard.press("Enter");
  await page.waitForFunction(() => document.querySelector(".evidence-patient"));
  assert.equal(await page.locator("tr[aria-selected=true]").count() > 0, true);
  await clean(page);
});

test("on coarse pointers every button and chip is at least 44 px tall", async () => {
  const page = await h.open(env, { fixture: "default", width: 390, touch: true });
  assert.equal(await page.evaluate(() => matchMedia("(pointer: coarse)").matches), true);
  const small = async () => page.evaluate(() => [...document.querySelectorAll("button, .chip:not(.chip-group)")].filter((e) => e.getBoundingClientRect().height < 43.9).map((e) => e.className + " " + e.textContent.slice(0, 20) + " " + e.getBoundingClientRect().height));
  assert.deepEqual(await small(), []);
  await page.getByRole("button", { name: "Edit criteria" }).click();
  assert.deepEqual(await small(), []);
  const x = await page.getByRole("button", { name: "Remove ibuprofen" }).boundingBox();
  assert.ok(x.height >= 44 && x.width >= 44);
  await clean(page);
});

// ---- found by the review ------------------------------------------------------------------------

test("a late retry for a patient no longer selected does not touch the evidence of the new one", async () => {
  const page = await h.open(env, { clock: true, cfg: { errors: { evidence: ["too_fast"] } } });
  await page.locator(".row-btn", { hasText: "10001" }).first().click();
  await page.waitForSelector("#s-evidence .quiet-error");
  await page.locator(".row-btn", { hasText: "10002" }).first().click();
  await page.waitForFunction(() => document.querySelector(".evidence-patient strong")?.textContent === "10002");
  const before = await page.evaluate(() => window.__host.log.filter((l) => l.name === "evidence").length);
  await page.clock.fastForward(6000);
  await page.waitForTimeout(300);
  assert.equal(await page.locator(".evidence-patient strong").textContent(), "10002");
  assert.equal(await page.locator("#s-evidence .quiet-loading").count(), 0);
  assert.equal(await page.evaluate(() => window.__host.log.filter((l) => l.name === "evidence").length), before, "no extra request");
  await clean(page);
});

test("a patient chosen again gets the automatic retry again", async () => {
  const page = await h.open(env, { clock: true, cfg: { errors: { evidence: ["too_fast", "too_fast", "too_fast"] } } });
  const pick = (id) => page.locator(".row-btn", { hasText: id }).first().click();
  await pick("10001");
  await page.waitForSelector("#s-evidence .quiet-error");
  await page.clock.fastForward(5500);
  await page.waitForSelector("#s-evidence .quiet-error button"); // the retry failed too: Try again
  await pick("10002");
  await page.waitForFunction(() => document.querySelector(".evidence-patient strong")?.textContent === "10002");
  await page.evaluate(() => { window.__host.errors.evidence = ["too_fast"]; });
  await pick("10001");
  await page.waitForSelector("#s-evidence .quiet-error");
  assert.equal(await page.locator("#s-evidence .quiet-error button").count(), 0, "no button yet: the automatic retry is still to come");
  await page.clock.fastForward(5500);
  await page.waitForSelector(".note");
  await clean(page);
});

test("a response whose ranAt is not that of the run on show is dropped, even for the current generation", async () => {
  const page = await h.open(env, { cfg: { alt: ["statin"], errors: { cohort: ["unknown"] } } });
  await page.waitForSelector("#s-who .quiet-error button");
  // the host shows another run but has not announced it: the answer carries the new ranAt
  await page.evaluate(() => window.__host.switchSilently("statin", "2025-01-16T09:00:00Z"));
  await page.locator("#s-who").getByRole("button", { name: "Try again" }).click();
  await page.waitForTimeout(600);
  assert.equal(await page.locator(".cohort-table").count(), 0, "the answer for a run the app does not show is dropped");
  await page.evaluate(() => window.__host.announce());
  await page.waitForSelector(".cohort-table");
  assert.equal(await page.locator(".cohort-table tbody tr").count(), rowsOf(F("statin"), "cohort").length);
  await clean(page);
});

test("the same moment written two ways is the same run", async () => {
  const page = await h.open(env, { cfg: { ranAtMillis: true } }); // run: ...10:00:00Z, answers: ...10:00:00.000Z
  assert.equal(await page.locator(".cohort-table").count(), 1);
  assert.equal(await page.locator(".quiet-loading").count(), 0);
  await clean(page);
});

test("loading boxes have the height of the section at both widths", async () => {
  const cfg = { delays: { narrowing: 3000, cohort: 3000, makeup: 3000, connections: 3000 } };
  let page = await h.open(env, { wait: false, cfg });
  await page.waitForSelector("#s-narrows .quiet-loading");
  assert.equal((await page.locator("#s-narrows .quiet-loading").boundingBox()).height, 132);
  assert.equal((await page.locator("#s-connections .quiet-loading").boundingBox()).height, 400);
  await h.close(page);
  page = await h.open(env, { wait: false, width: 390, cfg });
  await page.waitForSelector("#s-narrows .quiet-loading");
  assert.equal((await page.locator("#s-narrows .quiet-loading").boundingBox()).height, 176);
  assert.equal((await page.locator("#s-connections .quiet-loading").boundingBox()).height, 360);
  await h.close(page);
});

test("a startRun that throws instead of rejecting leaves Run usable and says so", async () => {
  const page = await h.open(env, { cfg: { startRunThrows: true } });
  await page.getByRole("button", { name: "Edit criteria" }).click();
  await page.getByLabel("Primary drug").fill("aspirin");
  await page.getByRole("button", { name: "Run", exact: true }).click();
  assert.equal(await page.getByRole("alert").textContent(), "The run could not be started.");
  assert.equal(await page.getByRole("button", { name: "Run", exact: true }).isDisabled(), false);
  page.problems.length = 0; // the stand-in's own throw is logged by the browser
  await h.close(page);
});

test("a drug name with template characters is shown as written, and the graph shows no raw ids", async () => {
  const fx = F("default");
  for (const r of fx.tables.connections.rows) if (r[4] === "naproxen") r[4] = "{b} {c|x} naproxen";
  fs.writeFileSync(path.join(__dirname, "fixtures", "template.json"), JSON.stringify(fx));
  const page = await h.open(env, { fixture: "template", locale: "de" });
  const text = await page.locator(".chart-graph svg").textContent();
  assert.ok(text.includes("{b} {c|x} naproxen"), text);
  const opt = await h.chartOption(page, ".chart-graph");
  assert.equal(opt.tooltip[0].show, false);
  await clean(page);
});

test("the table shows the held rows sorted by date, and a primary drug that differs only in case is no change", async () => {
  const fx = F("large");
  const page = await h.open(env, { fixture: "large" });
  const dates = await page.locator(".cohort-table tbody tr td:nth-child(2)").allTextContents();
  const parsed = dates.map((d) => Date.parse(d + " UTC"));
  assert.ok(parsed.every((v, i) => i === 0 || parsed[i - 1] <= v), "oldest first");
  assert.equal(dates.length, fx.tables.cohort.rows.length);
  await page.getByRole("button", { name: "Edit criteria" }).click();
  await page.getByLabel("Primary drug").fill("WARFARIN");
  assert.equal(await page.getByRole("button", { name: "Run", exact: true }).isDisabled(), true);
  await clean(page);
});
