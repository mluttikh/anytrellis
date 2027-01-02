// Tooltips on save_html pages (pages.py): a title line and rows with swatches, every series
// at the hovered x for lines coloured by category, the crosshair's values on the axes, and a
// tooltip pinned by a click; with ?renderer= each backend.
//   node test/tooltip.mjs <pages dir> [screenshot dir] [renderer]
import { existsSync, readdirSync } from "node:fs";
import { homedir } from "node:os";
import { join, resolve } from "node:path";
import { chromium } from "@playwright/test";

const dir = resolve(process.argv[2]);
const out = resolve(process.argv[3] ?? ".");
const renderer = process.argv[4] ?? "";
function executable() {
  if (process.env.CHROMIUM) return process.env.CHROMIUM;
  if (existsSync(chromium.executablePath())) return undefined;
  const cache = join(homedir(), "Library/Caches/ms-playwright");
  for (const d of readdirSync(cache).filter((d) => /^chromium-\d+$/.test(d)).sort().reverse()) {
    const app = join(cache, d, "chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing");
    if (existsSync(app)) return app;
  }
}
const browser = await chromium.launch({ executablePath: executable(), args: ["--enable-unsafe-webgpu", ...(process.platform === "darwin" ? ["--use-angle=metal"] : ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])] });
const failures = [];
const check = (ok, what) => {
  console.log(`${ok ? "ok  " : "FAIL"} ${what}`);
  if (!ok) failures.push(what);
};
let tag = renderer;

async function open(name) {
  const page = await browser.newPage({ viewport: { width: 1000, height: 700 } });
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  await page.goto(`file://${join(dir, name)}${renderer ? `?renderer=${renderer}` : ""}`);
  await page.waitForSelector(".anytrellis-embed[data-state='ready']");
  tag ||= await page.$eval(".anytrellis-embed", (e) => e.dataset.renderer);
  const stage = await (await page.$(".atr-stage")).boundingBox();
  const panels = await page.evaluate(() => window.anytrellisViews[0].lay.panels.map((b) => b.rect));
  const at = (i, fx, fy) => [stage.x + panels[i].x + panels[i].w * fx, stage.y + panels[i].y + panels[i].h * fy];
  return { page, errors, at, stage };
}

/** The live tooltip: shown or not, its title line, and its rows. */
const tipOf = (page, sel = ".atr-tip:not(.atr-tip-pinned)") =>
  page.$eval(sel, (t) => ({
    shown: getComputedStyle(t).display === "block",
    panel: t.querySelector(".atr-tip-panel")?.textContent ?? "",
    x: t.querySelector(".atr-tip-x") ? [t.querySelector(".atr-tip-x").dataset.name, t.querySelector(".atr-tip-x").dataset.value] : null,
    rows: [...t.querySelectorAll("tr")].map((r) => ({
      label: r.querySelector("th").textContent.trim(),
      value: r.querySelector("td").textContent.trim(),
      swatch: !!r.querySelector(".atr-tip-swatch"),
      strong: r.classList.contains("atr-tip-strong"),
    })),
  }));
const front = (page) => page.evaluate(() => {
  const f = window.anytrellisViews[0].front_;
  return { hovers: f.hovers.length, pins: f.pins.length, readout: f.readout, crossX: f.crossX };
});
const hoverAt = async (page, [x, y]) => {
  await page.mouse.move(x - 3, y - 3);
  await page.mouse.move(x, y);
  await page.waitForTimeout(80);
};

{
  // one panel of six countries' lines, coloured by country, with labels=
  const { page, errors, at } = await open("series.html");
  await hoverAt(page, at(0, 0.43, 0.5));
  let tip = await tipOf(page);
  check(tip.shown && tip.rows.length === 6, `lines coloured by category: every series at the hovered x (${tip.rows.length} rows)`);
  check(tip.x && tip.x[0] === "Year" && /^(19|20)\d5$|^(19|20)\d0$/.test(tip.x[1]), `the title line holds x, labelled as labels= says, at a data point's x (${tip.x})`);
  check(tip.rows.every((r) => r.swatch && r.label && r.value), "each row: a swatch, the series, its value");
  const values = tip.rows.map((r) => Number(r.value));
  check(values.every((v, i) => i === 0 || v <= values[i - 1]), `sorted top to bottom (${values.join(", ")})`);
  check(tip.rows.filter((r) => r.strong).length === 1, "the series nearest the pointer stands out");
  let f = await front(page);
  check(f.hovers === 6, `a ring on each series at that x (${f.hovers})`);
  check(f.readout && f.readout.x !== null && f.readout.x === f.crossX && f.readout.y !== null, "the crosshair snaps to that x, and its values go on the axes");
  // the readout: drawn over the x axis below the crosshair, in the text's colour
  const ink = await page.evaluate(() => {
    const v = window.anytrellisViews[0];
    const w = v.views[0];
    const x = w.map.ox + v.front_.readout.x * w.map.sx;
    const ctx = v.front.getContext("2d");
    const d = ctx.getImageData(Math.round(x * v.dpr), Math.round((w.rect.y + w.rect.h + 12) * v.dpr), 1, 1).data;
    return [...d];
  });
  check(ink[3] > 200 && ink[0] < 90, `the x readout is drawn on the axis (${ink})`);
  await page.screenshot({ path: join(out, `tooltip-${tag}-series.png`) });
  // pinning: a click keeps it; the pointer moves on and a second tooltip shows. The click
  // that gives the plot the keys pins nothing
  const pinnedFrom = tip;
  await page.mouse.click(...at(0, 0.43, 0.5));
  await page.waitForTimeout(80);
  check((await page.$$(".atr-tip-pinned")).length === 0, "the first click gives the plot the keys, and pins nothing");
  await page.mouse.click(...at(0, 0.43, 0.5));
  await page.waitForTimeout(80);
  check((await page.$$(".atr-tip-pinned")).length === 1, "then a click pins the tooltip");
  await hoverAt(page, at(0, 0.8, 0.5));
  const pinned = await tipOf(page, ".atr-tip-pinned");
  tip = await tipOf(page);
  f = await front(page);
  check(pinned.x[1] === pinnedFrom.x[1] && tip.shown && tip.x[1] !== pinned.x[1], `it stays as the pointer moves on, next to the live one (${pinned.x[1]}, ${tip.x[1]})`);
  check(f.pins === 6, "its rings stay too");
  const selectable = await page.$eval(".atr-tip-pinned", (t) => getComputedStyle(t).userSelect);
  check(selectable === "text", "its text can be selected and copied");
  await page.screenshot({ path: join(out, `tooltip-${tag}-pinned.png`) });
  await page.keyboard.press("Escape");
  check((await page.$$(".atr-tip-pinned")).length === 0, "Esc unpins it");
  await page.mouse.click(...at(0, 0.43, 0.5));
  await page.click(".atr-tip-pinned .atr-tip-close");
  check((await page.$$(".atr-tip-pinned")).length === 0, "and so does its ×");
  await page.mouse.click(...at(0, 0.43, 0.5));
  await page.mouse.move(...at(0, 0.5, 0.5));
  await page.mouse.wheel(0, -200);
  await page.waitForTimeout(150);
  check((await page.$$(".atr-tip-pinned")).length === 0, "zooming unpins it (the panels moved under it)");
  await page.mouse.move(5, 5);
  await page.waitForTimeout(80);
  f = await front(page);
  check(!(await tipOf(page)).shown && f.readout === null && f.hovers === 0, "off the panels: no tooltip, rings or readout");
  check(errors.length === 0, `no page errors ${errors.join(" | ")}`);
  await page.close();
}

{
  // lines grouped within a colour (a country a line, coloured by region): the line hovered
  const { page, errors, at } = await open("grouped.html");
  let tip = null;
  for (let fy = 0.2; fy < 0.9 && !tip?.shown; fy += 0.05) {
    await hoverAt(page, at(0, 0.5, fy));
    tip = await tipOf(page);
  }
  check(tip.shown && tip.rows.some((r) => r.label === "region") && tip.rows.length <= 4, `a colour of many lines: the line hovered, not a list (${JSON.stringify(tip.rows.map((r) => r.label))})`);
  check(tip.panel !== "" && tip.x && tip.x[0] === "year", `the title line: the panel and x (${tip.panel}, ${tip.x})`);
  check(errors.length === 0, `no page errors ${errors.join(" | ")}`);
  await page.close();
}

{
  // points (labelled.html: labels=): the panel and x on the title line, y with its swatch
  const { page, errors, at } = await open("labelled.html");
  let tip = null;
  for (let fy = 0.1; fy < 0.95 && !tip?.shown; fy += 0.03) {
    for (let fx = 0.1; fx < 0.9 && !tip?.shown; fx += 0.1) {
      await hoverAt(page, at(0, fx, fy));
      tip = await tipOf(page);
    }
  }
  check(tip.shown && tip.panel === "1955" && tip.x[0] === "Children per woman", `a point: its panel and x, labelled (${tip.panel}, ${tip.x})`);
  check(tip.rows[0].label === "Life expectancy" && tip.rows[0].swatch && tip.rows[1].label === "Region", `then y with its colour's swatch, then the colour column (${JSON.stringify(tip.rows)})`);
  const extra = tip.rows.slice(2);
  check(
    extra.length === 2 && extra[0].label === "country" && extra[0].value && extra[1].label === "Population" && /^[\d.]+[kMG]$/.test(extra[1].value),
    `then the tooltip columns, formatted, from the saved page itself (${JSON.stringify(extra)})`,
  );
  await page.locator(".atr-tip").first().screenshot({ path: join(out, `tooltip-${tag}-point.png`) });
  check(errors.length === 0, `no page errors ${errors.join(" | ")}`);
  await page.close();
}

{
  // a heat map of 51,200 tiles: the page has no tooltip text, but each tile's value
  const { page, errors, at } = await open("many-tiles.html");
  await hoverAt(page, at(1, 0.3, 0.5));
  const tip = await tipOf(page);
  const [col, row, level] = [tip.x[1], tip.rows[0].value, tip.rows[1]?.value].map(Number);
  check(tip.shown && tip.rows.length === 2 && tip.rows[1].label === "level" && level === (col + row) / 100, `a tile of many: its value, from the page (${tip.x}, ${JSON.stringify(tip.rows)})`);
  const counts = await page.evaluate(() => {
    const v = window.anytrellisViews[0];
    const l = v.scene.layers[0];
    const edges = v.spec.legends[0].breaks;
    const got = [];
    for (let k = 1; k + 1 < edges.length - 1; k++) {
      v.setBrush({ x: null, y: null, panel: null, lasso: null, legend: { index: 0, levels: [], range: [edges[k], edges[k + 1]] } }, true);
      let want = 0;
      for (let i = 0; i < l.set.count; i++) {
        const u = Math.round(((l.coords[i * 4] + l.coords[i * 4 + 2]) / 2 + v.spec.x.origin) + ((l.coords[i * 4 + 1] + l.coords[i * 4 + 3]) / 2 + v.spec.y.origin)) / 100;
        if (u >= edges[k] && u < edges[k + 1]) want++;
      }
      got.push([v.selected.selected, want]);
    }
    return { got, small: l.values instanceof Float32Array, grid: "x" in l.spec.coords };
  });
  check(counts.small && counts.grid && counts.got.length > 3 && counts.got.every(([a, b]) => a === b && a > 0), `each step of its legend chooses its tiles and no others (${JSON.stringify(counts)})`);
  check(errors.length === 0, `no page errors ${errors.join(" | ")}`);
  await page.close();
}

{
  // rows left out: on a chip, which says why; under the plot when the header has no room, and
  // in an image
  const { page, errors } = await open("left-out.html");
  const why = "2 of 6 rows not shown: y is 0 or less on a log axis (2)";
  const state = () => page.evaluate(() => {
    const v = window.anytrellisViews[0];
    const chip = document.querySelector(".atr-chip[data-chip='left-out'] span");
    return { chip: chip?.textContent ?? null, whole: !chip || chip.scrollWidth <= chip.clientWidth + 1, line: v.leftOut.offsetHeight > 0 ? v.leftOut.textContent : null, notice: v.notice.hidden ? null : v.notice.textContent };
  });
  let s = await state();
  check(s.chip === "2 rows not shown" && s.whole && s.line === null, `a chip says how many rows are not shown (${s.chip})`);
  await page.click(".atr-chip[data-chip='left-out'] button");
  s = await state();
  check(s.notice === why, `and why (${s.notice})`);
  const image = await page.evaluate(() => {
    const v = window.anytrellisViews[0];
    const before = v.root.offsetHeight;
    return { svg: v.svgImage(), same: v.root.offsetHeight === before };
  });
  check(image.svg.includes(`>${why}<`) && image.same, "an image says it under the plot, which stays as it was");
  let seen = true;
  for (const width of [700, 560, 520, 470, 430, 380, 320]) {
    await page.setViewportSize({ width, height: 700 });
    await page.waitForTimeout(120);
    s = await state();
    seen &&= s.chip ? s.whole && s.line === null : s.line === why;
  }
  check(seen, "at every width the chip is read in full, or the line is there");
  check(errors.length === 0, `no page errors ${errors.join(" | ")}`);
  await page.close();
}

{
  // more categories than colours: on a chip, which says what to do, within the plot
  const { page, errors } = await open("repeats.html");
  await page.setViewportSize({ width: 600, height: 700 });
  await page.waitForTimeout(150);
  await page.click(".atr-chip[data-chip='colors'] button");
  const s = await page.evaluate(() => {
    const v = window.anytrellisViews[0];
    const n = v.notice.getBoundingClientRect(), r = v.root.getBoundingClientRect();
    return { chip: document.querySelector(".atr-chip[data-chip='colors'] span").textContent, notice: v.notice.textContent, inside: n.left >= r.left && n.right <= r.right };
  });
  check(s.chip === "24 categories share 10 colours", `a chip says that colours repeat (${s.chip})`);
  check(s.notice.includes("wrap='c'") && s.inside, `and what to do, inside the plot (${s.notice})`);
  check(errors.length === 0, `no page errors ${errors.join(" | ")}`);
  await page.close();
}

{
  // no rows: said in the panel's place, on the page and in an image
  const { page, errors } = await open("nothing.html");
  const s = await page.evaluate(() => {
    const v = window.anytrellisViews[0];
    return { shown: !v.empty.hidden && v.empty.offsetHeight > 0, text: v.empty.textContent, high: v.root.offsetHeight, svg: v.svgImage() };
  });
  check(s.shown && s.text === "No rows to show" && s.high > 200, `a plot without rows says so (${s.text}, ${s.high} px)`);
  check(s.svg.includes(">No rows to show<"), "and so does its image");
  check(errors.length === 0, `no page errors ${errors.join(" | ")}`);
  await page.close();
}

{
  // facet levels without rows: on a chip, which says which
  const { page, errors } = await open("levels.html");
  await page.click(".atr-chip[data-chip='levels'] button");
  const s = await page.evaluate(() => {
    const v = window.anytrellisViews[0];
    return { chip: document.querySelector(".atr-chip[data-chip='levels'] span").textContent, notice: v.notice.textContent, empty: v.empty.hidden };
  });
  check(s.chip === "1 of 3 levels has no rows" && s.empty, `a chip counts the levels without rows (${s.chip})`);
  check(s.notice.startsWith("No rows, so no panel, for g: c."), `and names them (${s.notice})`);
  check(errors.length === 0, `no page errors ${errors.join(" | ")}`);
  await page.close();
}

{
  // a number facet split into ranges: said on a chip, with how to choose others
  const { page, errors } = await open("ranges.html");
  await page.click(".atr-chip[data-chip='ranges'] button");
  const s = await page.evaluate(() => {
    const v = window.anytrellisViews[0];
    return { chip: document.querySelector(".atr-chip[data-chip='ranges'] span").textContent, notice: v.notice.textContent, panels: v.spec.panels.length };
  });
  check(s.chip === "4 ranges of z" && s.panels === 4, `a chip says a number facet was split (${s.chip})`);
  check(s.notice.includes("cut('z', 6)") && s.notice.includes("as_category('z')"), `and how to choose (${s.notice})`);
  check(errors.length === 0, `no page errors ${errors.join(" | ")}`);
  await page.close();
}

{
  // a time facet split into months: said on a chip, and each has as long a stretch of x
  const { page, errors } = await open("time-facets.html");
  await page.click(".atr-chip[data-chip='ranges'] button");
  const s = await page.evaluate(() => {
    const v = window.anytrellisViews[0];
    return { chip: document.querySelector(".atr-chip[data-chip='ranges'] span").textContent, notice: v.notice.textContent, share: v.spec.x.share, spans: v.spec.panels.map((p) => p.x[1] - p.x[0]), starts: new Set(v.spec.panels.map((p) => p.x[0])).size };
  });
  check(s.chip === "t by month" && s.spans.length === 12, `a chip says by which period (${s.chip})`);
  check(s.notice.includes("period('t', 'day')"), `and how to choose (${s.notice})`);
  check(s.share === "sliced" && s.starts === 12 && Math.max(...s.spans) - Math.min(...s.spans) < 1, `each month has its own stretch of x, all as long (${s.share}, ${s.starts})`);
  check(errors.length === 0, `no page errors ${errors.join(" | ")}`);
  await page.close();
}

// points over and under filled marks: each is found with the pointer beside its centre, by
// hovering and by clicking, unless a solid mark covers it
for (const [name, seen] of [["band-over", true], ["band-under", true], ["tiles-under", true], ["tiles-over", false], ["bars-under", true]]) {
  const { page, errors } = await open(`fills-${name}.html`);
  const points = await page.evaluate(() => {
    const v = window.anytrellisViews[0];
    const r = v.front.getBoundingClientRect();
    const l = v.scene.layers.find((q) => q.spec.type === "points");
    return v.views.flatMap((w) => Array.from({ length: l.starts[w.panel + 1] - l.starts[w.panel] }, (_, k) => {
      const i = (l.starts[w.panel] + k) * 4;
      return [r.x + w.map.ox + l.coords[i] * w.map.sx, r.y + w.map.oy + l.coords[i + 1] * w.map.sy];
    }));
  });
  let found = 0;
  for (const [x, y] of points) {
    await hoverAt(page, [x + 1.5, y + 1]);
    found += await page.evaluate(([px, py]) => {
      const v = window.anytrellisViews[0];
      const r = v.front.getBoundingClientRect();
      const h = v.front_.hovers[0];
      return h && Math.hypot(h.x + r.x - px, h.y + r.y - py) < 0.6 ? 1 : 0;
    }, points.reduce((a, b) => (Math.hypot(b[0] - x - 1.5, b[1] - y - 1) < Math.hypot(a[0] - x - 1.5, a[1] - y - 1) ? b : a))); // (two overlap)
  }
  check(points.length > 5 && found === (seen ? points.length : 0), `${name}: ${found} of ${points.length} points found${seen ? "" : " (a solid tile covers them)"}`);
  const clicked = await page.evaluate(([x, y]) => {
    const v = window.anytrellisViews[0];
    const r = v.front.getBoundingClientRect();
    const vi = v.viewAt(x - r.x, y - r.y);
    const w = v.views[vi];
    v.clickSelect(vi, x + 1.5 - r.x, y + 1 - r.y, false);
    const [ux, uy] = v.brush.at[0];
    return Math.hypot(w.map.ox + ux * w.map.sx + r.x - x, w.map.oy + uy * w.map.sy + r.y - y);
  }, points[2]);
  check(clicked < 0.6 === seen, `${name}: a click ${seen ? "selects the point" : "selects what covers it"} (${clicked.toFixed(2)} px off)`);
  check(errors.length === 0, `no page errors ${errors.join(" | ")}`);
  await page.close();
}

await browser.close();
process.exit(failures.length ? 1 : 0);
