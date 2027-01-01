// Equal units (aspect="equal"): a unit of x is as long as one of y at the start, zoomed,
// resized and opened, in each panel; the other axis follows every way of zooming; and the
// page draws the ranges Python's image does:
//   node test/equal.mjs <pages dir> [screenshot dir] [webgpu|webgl2|canvas2d]
import { existsSync, readFileSync, readdirSync } from "node:fs";
import { homedir } from "node:os";
import { join, resolve } from "node:path";
import { chromium } from "@playwright/test";

const dir = resolve(process.argv[2]);
const out = resolve(process.argv[3] ?? ".");
const renderer = process.argv[4];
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
const errors = [];
const open = async (name) => {
  const page = await browser.newPage({ viewport: { width: 940, height: 900 } });
  page.on("pageerror", (e) => errors.push(String(e)));
  await page.goto(`file://${join(dir, name)}${renderer ? `?renderer=${renderer}` : ""}`);
  await page.waitForSelector(".anytrellis-embed[data-state='ready']");
  await page.waitForTimeout(200);
  return page;
};
const state = (page) =>
  page.evaluate(() =>
    window.anytrellisViews.map((v) => ({
      width: v.width,
      views: v.views.map((w) => ({ x: [...w.x], y: [...w.y], sx: Math.abs(w.map.sx), sy: Math.abs(w.map.sy), rect: { ...w.rect } })),
      box: v.front_.box && { ...v.front_.box },
      chip: v.zoomedAxes(),
      asked: JSON.stringify([[...v.xView], [...v.yView]]),
    })),
  );
const near = (a, b, tol = 1e-6) => Math.abs(a - b) <= tol * Math.max(1, Math.abs(a), Math.abs(b));
const equal = (plot) => plot.views.every((w) => near(w.sx, w.sy));
const span = (r) => r[1] - r[0];
const same = (a, b, tol = 1e-6) => a.every((r, i) => near(r.x[0], b[i].x[0], tol) && near(r.x[1], b[i].x[1], tol) && near(r.y[0], b[i].y[0], tol) && near(r.y[1], b[i].y[1], tol));
const settle = (page) => page.waitForTimeout(150);
const stageOf = async (page, k = 0) => (await page.$$(".atr-stage"))[k].boundingBox();

// ---- two maps that share both ranges ------------------------------------------------------
let page = await open("equal.html");
let stage = await stageOf(page);
const start = (await state(page))[0];
const at = (rect, fx, fy) => [stage.x + rect.x + rect.w * fx, stage.y + rect.y + rect.h * fy];
check(equal(start) && start.chip === "", "a unit is as long on both axes at the start, and nothing reads as zoomed");
const r0 = start.views[0].rect;
await page.mouse.click(...at(r0, 0.5, 0.5));
await page.mouse.move(...at(r0, 0.25, 0.25));
const under = (w, fx, fy) => [w.x[0] + span(w.x) * fx, w.y[1] - span(w.y) * fy];
const before = under(start.views[0], 0.25, 0.25);
await page.mouse.wheel(0, -300);
await settle(page);
let s = (await state(page))[0];
const after = under(s.views[0], 0.25, 0.25);
check(equal(s) && span(s.views[0].x) < 0.9 * span(start.views[0].x) && span(s.views[0].y) < 0.9 * span(start.views[0].y), "the wheel zooms both axes, equally");
check(near(before[0], after[0], 0.01) && near(before[1], after[1], 0.01), "about the pointer");
check(near(s.views[1].x[0], s.views[0].x[0]) && near(s.views[1].y[0], s.views[0].y[0]), "and in the panel that shares the ranges");
await page.keyboard.press("r");
await settle(page);
s = (await state(page))[0];
check(same(s.views, start.views) && s.chip === "", "r brings the start back");

// the wheel over the x axis
await page.waitForTimeout(600); // wheel events close together are one zoom, for undo
await page.mouse.move(stage.x + r0.x + r0.w / 2, stage.y + r0.y + r0.h + 8);
await page.mouse.wheel(0, -300);
await settle(page);
s = (await state(page))[0];
check(equal(s) && span(s.views[0].y) < 0.9 * span(start.views[0].y), "the wheel over an axis zooms both");
await page.keyboard.press("u");
await settle(page);
check(same((await state(page))[0].views, start.views), "u undoes it");

// a flat zoom box: shown as it will be, and then shown so
await page.keyboard.down("Shift");
await page.mouse.move(...at(r0, 0.3, 0.5));
await page.mouse.down();
await page.mouse.move(...at(r0, 0.7, 0.52), { steps: 4 });
await settle(page);
const drawn = (await state(page))[0];
const box = drawn.box;
check(box && near(box.w / box.h, r0.w / r0.h, 1e-3), "a box drawn sideways shows the panel's shape");
if (renderer) await page.screenshot({ path: join(out, `equal-box-${renderer}.png`) });
await page.mouse.up();
await page.keyboard.up("Shift");
await settle(page);
s = (await state(page))[0];
const want = { x0: start.views[0].x[0] + (box.x - r0.x) / start.views[0].sx, x1: start.views[0].x[0] + (box.x + box.w - r0.x) / start.views[0].sx };
check(equal(s) && near(s.views[0].x[0], want.x0, 0.01) && near(s.views[0].x[1], want.x1, 0.01), "and the plot zooms to what it showed");

// panning keeps the scale
const zoomed = s;
await page.mouse.move(...at(r0, 0.5, 0.5));
await page.mouse.down();
await page.mouse.move(...at(r0, 0.6, 0.6), { steps: 4 });
await page.mouse.up();
await settle(page);
s = (await state(page))[0];
check(equal(s) && near(s.views[0].sx, zoomed.views[0].sx) && s.views[0].x[0] < zoomed.views[0].x[0], "a drag pans, at the same scale");
// double-click on an axis: back to the start
await page.mouse.dblclick(stage.x + r0.x + r0.w / 2, stage.y + r0.y + r0.h + 8);
await settle(page);
check(same((await state(page))[0].views, start.views), "a double-click on an axis resets both");
check(await page.evaluate(() => window.anytrellisViews[0].fitButton.hidden), "no button to fit y alone");
await page.keyboard.press("y");
await settle(page);
check(same((await state(page))[0].views, start.views), "and y does not");

// resized, and back: the ranges asked for stay, so nothing drifts
await page.mouse.move(...at(r0, 0.25, 0.25));
await page.mouse.wheel(0, -200);
await settle(page);
const was = (await state(page))[0];
for (const width of [700, 520, 940]) {
  await page.setViewportSize({ width, height: 900 });
  await page.waitForTimeout(300);
  check(equal((await state(page))[0]), `equal at ${width} px`);
}
s = (await state(page))[0];
check(s.asked === was.asked && same(s.views, was.views, 1e-3), "and as it was when the size is");
// a panel opened
await page.keyboard.press("r");
await page.mouse.dblclick(...at(r0, 0.5, 0.5));
await page.waitForTimeout(500);
s = (await state(page))[0];
check(s.views.length === 1 && equal(s), "equal in an opened panel");
await page.close();

// ---- free scales, and a height given ------------------------------------------------------
const python = JSON.parse(readFileSync(join(dir, "equal.json"), "utf8"));
for (const name of ["equal", "equal-free", "equal-height"]) {
  page = await open(`${name}.html`);
  s = (await state(page))[0];
  const want = python[name].map(([x, y]) => ({ x, y }));
  // (the image is measured at another width: a pixel rounded off is a few thousandths)
  const close = s.views.every((w, i) => ["x", "y"].every((a) => [0, 1].every((k) => Math.abs(w[a][k] - want[i][a][k]) < 0.02 * span(want[i][a]) + (name === "equal-height" ? 0.15 * span(want[i][a]) : 0))));
  check(equal(s) && close, `${name}: equal units, in the ranges Python's image has`);
  if (renderer) await page.screenshot({ path: join(out, `${name}-${renderer}.png`) });
  if (name === "equal-free") {
    stage = await stageOf(page);
    await page.mouse.click(...at(s.views[0].rect, 0.5, 0.5));
    await page.mouse.wheel(0, -300);
    await settle(page);
    const t = (await state(page))[0];
    check(equal(t) && span(t.views[0].x) < span(s.views[0].x) && same([t.views[1]], [s.views[1]]), "a free panel zooms alone");
  }
  await page.close();
}

// ---- two maps in a figure -------------------------------------------------------------------
page = await open("equal-concat.html");
await page.waitForTimeout(300);
stage = await stageOf(page);
let both = await state(page);
const first = both;
await page.mouse.click(...at(both[0].views[0].rect, 0.5, 0.5));
await page.mouse.wheel(0, -300);
await page.waitForTimeout(300);
both = await state(page);
check(both.every(equal) && span(both[0].views[0].x) < 0.9 * span(first[0].views[0].x) && both[0].asked === both[1].asked, "two maps in a figure zoom together, each at equal units");
const held = both.map((p) => p.asked);
await page.setViewportSize({ width: 760, height: 900 });
await page.waitForTimeout(500);
both = await state(page);
check(both.every(equal) && both.every((p, i) => p.asked === held[i]), "resized, neither pushes the other on");
await page.keyboard.press("r");
await page.waitForTimeout(300);
both = await state(page);
check(both.every((p) => p.chip === ""), "r in one resets both");
if (renderer) await page.screenshot({ path: join(out, `equal-concat-${renderer}.png`) });
await page.close();

check(!errors.length, `no errors on the pages${errors.length ? `: ${errors.join("; ")}` : ""}`);
await browser.close();
process.exit(failures.length ? 1 : 0);
