// Selections in several panels combined (Trellis(link=, combine="all")), on a saved page: two
// made in Python stay, and the countries in both are counted as Python counts them
// (gap-combine.json); a brush in a third panel narrows them as it moves; one is moved alone; a
// click and a lasso; Esc and a click on no mark clear a panel's own; the header's switch; on
// gap-link.html, which starts without.
//   node test/combine.mjs <pages dir> [screenshot dir] [renderer]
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
const page = await browser.newPage({ viewport: { width: 1200, height: 800 } });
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
  await page.waitForFunction(() => document.querySelector(".anytrellis-embed")?.dataset.state === "ready");
  await page.waitForTimeout(200);
};
/** The panels selected in (the last made at the end), the boxes drawn, what the chip says. */
const state = () =>
  page.evaluate(() => {
    const v = window.anytrellisViews[0];
    const parts = v.brush ? [...(v.brush.and ?? []), v.brush] : [];
    const chip = v.root.querySelector("[data-chip='select']");
    return {
      panels: parts.map((b) => (b.at ? b.at[0][2] : b.panel)),
      xs: parts.map((b) => b.x),
      legend: v.brush?.legend ?? null,
      boxes: v.front_.brushes.length,
      lassos: v.front_.lassos.length,
      selected: v.selected?.selected ?? 0,
      text: chip?.querySelector("span").textContent ?? "",
      buttons: chip ? [...chip.querySelectorAll("button")].map((b) => b.textContent) : [],
    };
  });
/** Page coordinates in panel i at axis values (relative to the axes' origins). */
const at = (i, x, y) =>
  page.evaluate(([i, x, y]) => {
    const v = window.anytrellisViews[0];
    const r = v.stage.getBoundingClientRect();
    const w = v.views.find((w) => w.panel === i);
    return [r.left + w.map.ox + x * w.map.sx, r.top + w.map.oy + y * w.map.sy];
  }, [i, x, y]);
const settle = () => page.waitForTimeout(150);
const drag = async (from, to, during) => {
  await page.mouse.move(...from);
  await page.mouse.down();
  await page.mouse.move((from[0] + to[0]) / 2, (from[1] + to[1]) / 2, { steps: 4 });
  await settle();
  if (during) await during();
  await page.mouse.move(...to, { steps: 4 });
  await page.mouse.up();
  await settle();
};
const press = async (name) => {
  await page.locator("[data-chip='select'] button", { hasText: new RegExp(`^${name}$`) }).click();
  await settle();
};

await open("gap-combine.html");
const want = JSON.parse(readFileSync(join(dir, "gap-combine.json"), "utf8"));
const last = await page.evaluate(() => window.anytrellisViews[0].spec.panels.length - 1);
// (the axes' origins: values below are of the data)
const [ox, oy] = await page.evaluate(() => [window.anytrellisViews[0].spec.x.origin ?? 0, window.anytrellisViews[0].spec.y.origin ?? 0]);
const spot = (i, x, y) => at(i, x - ox, y - oy);
let now = await state();
check(now.panels.join() === `0,${last}` && now.boxes === 2, `both selections are there, and drawn (${now.panels}; ${now.boxes} boxes)`);
check(now.text === `${want.both} values of country in both selections` && now.selected === want.rows, `what is in both, as Python finds it (${now.text}; ${now.selected} marks)`);
check(now.buttons.join() === "Don't combine,Clear all", `the header's buttons (${now.buttons})`);
await page.screenshot({ path: join(out, `combine-${tag}.png`) });

await page.mouse.click(...(await spot(4, 8.5, 82)));
await page.keyboard.press("s");
await page.mouse.click(...(await spot(4, 8.5, 82)));
await settle();
check((await state()).panels.length === 2, "a click on no mark, in a panel without a selection, leaves the others'");
let during = null;
await drag(await spot(4, 3, 80), await spot(4, 5.5, 30), async () => (during = await state()));
now = await state();
check(now.panels.join() === `0,${last},4` && now.boxes === 3 && /in all 3 selections$/.test(now.text) && during.panels.length === 3, `a third narrows, as it moves too (${during.text} → ${now.text})`);
check(now.selected < want.rows, `fewer marks (${now.selected})`);
const before = now.xs;
await drag(await spot(4, 4, 50), await spot(4, 4.5, 50));
now = await state();
check(now.panels.length === 3 && now.xs[2][0] > before[2][0] && JSON.stringify(now.xs.slice(0, 2)) === JSON.stringify(before.slice(0, 2)), "a brush dragged moves alone");
await page.keyboard.press("Escape");
await settle();
now = await state();
check(now.panels.join() === `0,${last}`, `Esc clears the panel's under the pointer (${now.panels})`);
await page.mouse.click(...(await spot(0, 8.5, 82)));
await settle();
check((await state()).panels.join() === `${last}`, "a click on no mark clears that panel's own");

// a click on a mark, in another panel; and a lasso in a third
const mark = await page.evaluate(() => {
  const v = window.anytrellisViews[0];
  const w = v.views.find((w) => w.panel === 0);
  const r = v.stage.getBoundingClientRect();
  const l = v.scene.layers[0];
  const on = v.selection.masks[0];
  for (let i = l.starts[0]; i < l.starts[1]; i++) if (on[i]) return [r.left + w.map.ox + l.coords[i * 4] * w.map.sx, r.top + w.map.oy + l.coords[i * 4 + 1] * w.map.sy];
});
await page.mouse.click(...mark);
await settle();
now = await state();
check(now.panels.join() === `${last},0` && /^[1-9]\d* values? of country in both/.test(now.text), `a mark clicked in another panel: it and the brush (${now.text})`);
await page.keyboard.press("l");
const corners = [[1, 35], [8.5, 35], [8.5, 82], [1, 82]];
await page.mouse.move(...(await spot(4, ...corners[0])));
await page.mouse.down();
for (const c of corners.slice(1)) await page.mouse.move(...(await spot(4, ...c)), { steps: 5 });
await page.mouse.up();
await settle();
now = await state();
check(now.panels.join() === `${last},0,4` && now.lassos === 1 && now.boxes === 1, `a lasso in a third (${now.panels})`);

// the legend's colours narrow them all, and the lasso stays one
await page.locator(".atr-legend-pick", { hasText: "South Asia" }).first().click();
await page.waitForTimeout(400);
now = await state();
check(now.panels.length === 3 && now.lassos === 1 && now.legend?.levels.length === 1, "a colour chosen in the legend: every selection stays");
await press("Clear all");
now = await state();
check(now.panels.length === 0 && now.text === "", "Clear all: none");

// gap-link.html: a selection replaces the last, until the switch
await open("gap-link.html");
await page.mouse.click(...(await spot(0, 8.5, 82)));
await page.keyboard.press("s");
await drag(await spot(0, 5.9, 80), await spot(0, 8, 24));
await drag(await spot(last, 0.9, 82), await spot(last, 3, 40));
now = await state();
check(now.panels.join() === `${last}` && now.buttons.join() === "Combine,Clear", `as before without: the last alone (${now.panels}; ${now.buttons})`);
await press("Combine");
await drag(await spot(0, 5.9, 80), await spot(0, 8, 24));
now = await state();
check(now.panels.join() === `${last},0` && /^\d+ values of country in both selections$/.test(now.text), `Combine: the one there stays (${now.text})`);
await press("Don't combine");
now = await state();
check(now.panels.join() === "0" && now.boxes === 1 && now.buttons[0] === "Combine", "Don't combine: the last stays");

check(errors.length === 0, `no page errors (${errors.join("; ")})`);
await browser.close();
if (failures.length) process.exit(1);
