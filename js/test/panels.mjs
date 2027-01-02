// Moving between panels: the arrow keys' ring (Enter opens), pinning panels first on every
// page (p, or a panel's pin button), comparing every panel with one (c: its marks in grey
// in the others), and Esc letting each go.
//   node test/panels.mjs <pages dir> [screenshot dir] [renderer]
import { existsSync, readFileSync, readdirSync } from "node:fs";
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
const page = await browser.newPage({ viewport: { width: 1000, height: 800 }, acceptDownloads: true });
const errors = [];
page.on("pageerror", (e) => errors.push(String(e)));
const failures = [];
const check = (ok, what) => {
  console.log(`${ok ? "ok  " : "FAIL"} ${what}`);
  if (!ok) failures.push(what);
};
const tag = renderer || "default";
const open = async (name) => {
  await page.goto(`file://${join(dir, name)}${renderer ? `?renderer=${renderer}` : ""}`);
  await page.waitForSelector(".anytrellis-embed[data-state='ready']");
  await page.waitForTimeout(200);
};
const state = async () => {
  await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
  return page.evaluate(() => {
    const v = window.anytrellisViews[0];
    return {
      ring: v.ring,
      ringRect: v.front_.ring,
      page: v.pagePanels(),
      pinned: v.paging.pinned ?? [],
      compare: v.compareRef,
      focused: v.focused,
      notice: v.notice.hidden ? "" : v.notice.textContent,
      chips: [...v.chips.querySelectorAll(".atr-chip")].map((c) => c.dataset.chip),
      boxes: v.lay.panels.filter((b) => b.pinned).map((b) => b.index),
      ghosts: v.markDraws(v.views).filter((d) => d.set.key.endsWith(":ghost")).length,
      tools: v.tools.hidden ? null : [...v.tools.querySelectorAll("button")].filter((b) => !b.hidden).length,
    };
  });
};
const name = (i) => page.evaluate((i) => {
  const v = window.anytrellisViews[0];
  return v.spec.panels[i] && v.lay.panels.find((b) => b.index === i)?.label;
}, i);

await open("pins.html");
await page.evaluate(() => window.anytrellisViews[0].root.focus());
let s = await state();
const first = s.page;
await page.keyboard.press("ArrowRight");
s = await state();
check(s.ring === first[0] && s.ringRect !== null, `the arrow keys reach the first panel (${s.ring})`);
await page.keyboard.press("ArrowRight");
await page.keyboard.press("ArrowDown");
s = await state();
check(s.ring === first[5], `right, then down: the panel below the second (${s.ring}, want ${first[5]})`);
check(s.notice.includes(await name(first[5])), `its name said (${s.notice})`);
check(s.tools !== null, "its buttons shown");
const target = s.ring;
await page.keyboard.press("p");
s = await state();
check(s.page[0] === target && s.pinned.length === 1, `p pins it: first on the page (${s.page.slice(0, 3)})`);
check(s.boxes.includes(target), "a pin in its strip");
check(s.chips.includes("pin"), "a chip says so");
await page.keyboard.press("PageDown");
s = await state();
check(s.page[0] === target && !first.slice(1).some((i) => s.page.includes(i) && i !== target), `on the next page too, first (${s.page.slice(0, 3)})`);
// compare with the ringed panel (still on the page: pinned)
await page.keyboard.press("c");
s = await state();
check(s.compare !== null && s.ghosts > 0, `c compares every panel with it: its marks in the others (${s.ghosts} draws)`);
check(s.chips.includes("compare"), "a chip says which");
await page.screenshot({ path: join(out, `panels-${tag}-compare.png`) });
const svg = await page.evaluate(() => window.anytrellisViews[0].svgImage?.() ?? "");
if (svg) check(svg.includes("rgb(184,190,198)") || svg.includes("#b8bec6"), "the export draws the compared marks");
if (svg) check(/role="img"><title>Lines of life_expect against year, one panel per country \(63\)/.test(svg), "the export's title: the description");
const figure = await page.evaluate(() => {
  const root = document.querySelector(".atr-root");
  return { role: root.getAttribute("role"), label: root.getAttribute("aria-label") ?? "" };
});
check(figure.role === "figure" && figure.label.startsWith("Lines of life_expect against year, one panel per country (63), 8 a page, coloured by region."), `the plot is a figure named by its description (${figure.label.slice(0, 60)}…)`);
await page.keyboard.press("Escape");
s = await state();
check(s.ring === null && s.compare !== null, "Esc lets the ring go first");
await page.keyboard.press("Escape");
s = await state();
check(s.compare === null && s.ghosts === 0, "then the comparison");
// a panel's buttons, under the pointer: pin another
const box = await page.evaluate(() => {
  const v = window.anytrellisViews[0];
  const b = v.lay.panels[2];
  const r = v.stage.getBoundingClientRect();
  return { index: b.index, x: r.left + b.rect.x + b.rect.w / 2, y: r.top + b.rect.y + b.rect.h / 2 };
});
await page.mouse.move(box.x, box.y);
await page.waitForTimeout(100);
s = await state();
check(s.tools === 3, `hovering a panel shows open, pin and compare (${s.tools})`);
await page.click(".atr-panel-tools button:nth-child(2)");
s = await state();
check(s.pinned.length === 2 && s.page[1] === box.index, `its pin button pins it (${s.page.slice(0, 3)})`);
await page.click(".atr-panel-tools button:nth-child(2)");
s = await state();
check(s.pinned.length === 1, "again: unpinned");
// panel_buttons=False: none, the keys as before
await page.evaluate(() => {
  const v = window.anytrellisViews[0];
  v.spec.panel_buttons = false;
});
await page.mouse.move(box.x + 5, box.y + 5);
s = await state();
check(s.tools === null, "panel_buttons=False: no buttons on the panel");
await page.evaluate(() => {
  const v = window.anytrellisViews[0];
  v.spec.panel_buttons = true;
});
// Enter opens the ringed panel
await page.evaluate(() => window.anytrellisViews[0].root.focus());
await page.keyboard.press("ArrowRight");
const ringed = (await state()).ring;
await page.keyboard.press("Enter");
s = await state();
check(s.focused === ringed, `Enter opens the panel reached (${s.focused})`);
await page.keyboard.press("Escape");
s = await state();
check(s.focused === null, "Esc goes back");

// marks that cover the compared panel's: outlined over them; tiles: said, nothing drawn
const compared = async (file) => {
  await open(file);
  await state();
  return page.evaluate(() => {
    const v = window.anytrellisViews[0];
    const draws = v.markDraws(v.views);
    const over = draws.filter((d) => d.set.key.includes(":outline"));
    return {
      outlines: over.length,
      last: over.length > 0 && draws.slice(-over.length).every((d) => d.set.key.includes(":outline")),
      ghosts: draws.filter((d) => d.set.key.endsWith(":ghost")).length,
      chip: v.chips.querySelector("[data-chip=compare] span")?.textContent ?? "",
      label: v.root.getAttribute("aria-label") ?? "",
      svg: v.svgImage(),
      line: v.comparedLine.hidden,
    };
  });
};
for (const file of ["compare-hist", "compare-bars"]) {
  const c = await compared(`${file}.html`);
  check(c.outlines === 2 && c.last && c.ghosts === 2, `${file}: outlined over the two others' marks (${c.outlines})`);
  check(c.chip === "Compared with Adelie, in grey with an outline", `${file}: its chip (${c.chip})`);
  check(c.label.endsWith(" Compared with Adelie, in grey with an outline."), `${file}: in the plot's label`);
  check(c.svg.replace(/<title>.*?<\/title>/s, "").includes("in grey with an outline.") && c.line, `${file}: under the exported image, not on the page`);
  await page.screenshot({ path: join(out, `panels-${tag}-${file}.png`) });
}
let c = await compared("compare-tiles.html");
check(c.outlines === 0 && c.ghosts === 0 && c.chip === "Compared with A, which isn't drawn: these marks would cover it", `tiles: nothing drawn, and said (${c.chip})`);
c = await compared("compare-free.html");
check(c.chip === "Compared with Adelie, in grey; not all of it fits the axes of 1 panel", `own axes: what doesn't fit is said (${c.chip})`);
c = await compared("exclude-hist.html");
check(c.outlines === 3 && c.last && c.chip === "", `facet="exclude": the others' bars outlined in every panel (${c.outlines})`);

// a grid: the button asks whether with the panel's row, its column or itself
await open("compare-grid.html");
const pointed = await page.evaluate(() => {
  const v = window.anytrellisViews[0];
  const b = v.lay.panels[4]; // the second row, the middle column
  const r = v.stage.getBoundingClientRect();
  return { x: r.left + b.rect.x + b.rect.w / 2, y: r.top + b.rect.y + b.rect.h / 2, index: b.index };
});
const menu = () => page.evaluate(async () => {
  await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))); // as drawn
  const m = document.querySelector(".atr-compare-menu");
  const v = window.anytrellisViews[0];
  const [a, b] = [m.getBoundingClientRect(), v.root.getBoundingClientRect()];
  return { open: !m.hidden, items: [...m.querySelectorAll("button > span:first-child")].map((s) => s.textContent), inside: a.top >= b.top && a.bottom <= b.bottom && a.left >= b.left && a.right <= b.right, chip: v.chips.querySelector("[data-chip=compare] span")?.textContent ?? "", refs: v.compared(), focus: m.contains(document.activeElement) };
});
await page.mouse.move(pointed.x, pointed.y);
await page.click(".atr-panel-tools button:last-child");
let m = await menu();
check(m.open && m.inside && m.items.join("|") === "This row: male|This column: Chinstrap|This panel: male · Chinstrap", `a grid's button asks with what (${m.items.join("|")})`);
await page.screenshot({ path: join(out, `panels-${tag}-compare-menu.png`) });
await page.click(".atr-compare-menu button:first-child");
m = await menu();
check(!m.open && m.chip.startsWith("Compared with male in each column, in grey"), `its row (${m.chip})`);
check(m.refs.slice(0, 6).join() === "3,4,5,3,4,5", `each panel with the one in its column (${m.refs})`);
await page.mouse.move(pointed.x, pointed.y);
await page.keyboard.press("c");
m = await menu();
check(!m.open && m.refs === null, "c on a panel compared with: none");
await page.keyboard.press("c");
m = await menu();
check(m.open && m.focus, "c opens the menu, its first choice focused");
await page.keyboard.press("Escape");
check(!(await menu()).open, "Esc closes it");
await page.keyboard.press("c");
await page.keyboard.press("Tab");
await page.keyboard.press("Enter");
m = await menu();
check(m.chip.startsWith("Compared with Chinstrap in each row"), `its column, by the keys (${m.chip})`);

// differences, which Python made: said, no grey marks, and no buttons for other ones
c = await compared("difference.html");
check(c.chip === "Each panel minus Adelie, with the interval of the difference; 1 value has no match" && c.ghosts === 0, `a page of differences says so (${c.chip})`);
check(c.label.endsWith(`${c.chip}.`) && c.svg.includes("body_mass_g minus Adelie"), "in its label, and on its axis");
const switches = () => page.$$eval("[data-chip=compare] button", (b) => b.map((x) => x.textContent).join());
check((await switches()) === "", "without Python: no switch");
await page.evaluate(() => window.anytrellisViews[0].compareWith(null));
check((await state()).notice.includes("needs Python"), "and it says why");
// sorted by them: in the page bar's menu, and each strip with its value
await compared("difference-sorted.html");
const sorted = await page.evaluate(() => {
  const v = window.anytrellisViews[0];
  const s = [...document.querySelectorAll("select")].find((e) => [...e.options].some((o) => o.value === "difference"));
  return { value: s?.value, label: s?.selectedOptions[0].text, first: v.order[0], notes: v.lay.panels.map((b) => parseFloat(b.note)), name: v.spec.panels[v.order[0]].label ?? v.spec.panels[v.order[0]].keys.join() };
});
check(sorted.value === "difference" && sorted.label === "difference from Japan", `the bar sorts by the difference (${sorted.label})`);
check(sorted.name.includes("Afghanistan") && sorted.notes.every((n, k) => !k || n <= sorted.notes[k - 1]), `the largest first (${sorted.name}: ${sorted.notes})`);
await compared("difference.html");

// with Python (stood in for): the header switches how the reference shows
await page.evaluate(() => {
  const v = window.anytrellisViews[0];
  v.opts.onCompare = (ref) => (window.chosen = ref);
  v.request();
});
await state();
check((await switches()) === "Marks,Percent,Clear", `with it: the other ways (${await switches()})`);
await page.click("[data-chip=compare] button:nth-of-type(2)");
await state();
check(JSON.stringify(await page.evaluate(() => window.chosen)) === '{"panel":"Adelie","show":"percent"}', "asked of Python");
await page.click("[data-chip=compare] button:nth-of-type(1)");
check((await page.evaluate(() => window.chosen)) === "Adelie", "and the marks again");
const wide = page.viewportSize();
await page.setViewportSize({ width: 420, height: 400 });
await page.waitForFunction(() => document.querySelectorAll("[data-chip=compare] button").length === 1, null, { timeout: 3000 }).catch(() => {});
check((await switches()) === "Clear", "a narrow header keeps Clear only");
await page.setViewportSize(wide);

check(errors.length === 0, `no page errors${errors.length ? `: ${errors.join("; ")}` : ""}`);
await browser.close();
if (failures.length) process.exit(1);
