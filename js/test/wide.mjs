// More panels than fit on save_html pages, on a screen of 2 pixels per CSS pixel: a grid of
// 40 columns scrolls sideways (wide.html), one of 100 rows is taller than a GPU's canvas may
// be (tall.html); every panel's marks are drawn, none cut off (decision 0038).
//   node test/wide.mjs <pages dir> [screenshot dir] [renderer]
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
const page = await browser.newPage({ viewport: { width: 800, height: 700 }, deviceScaleFactor: 2 });
const errors = [];
page.on("pageerror", (e) => errors.push(String(e)));
const failures = [];
const check = (ok, what) => {
  console.log(`${ok ? "ok  " : "FAIL"} ${what}`);
  if (!ok) failures.push(what);
};
const tag = renderer || "default";
const open = async (name) => {
  await page.goto(`file://${join(dir, `${name}.html`)}${renderer ? `?renderer=${renderer}` : ""}`);
  await page.waitForSelector(".anytrellis-embed[data-state='ready']");
  await page.waitForTimeout(300);
};
const state = () => page.evaluate(() => {
  const v = window.anytrellisViews[0];
  const s = v.scroller;
  const c = v.renderer.canvas;
  return { box: s.clientWidth, whole: s.scrollWidth, at: s.scrollLeft, lay: v.lay.width, frame: v.frame.className, canvas: [c.width, c.height], ring: v.ring, panels: v.lay.panels.length, strips: v.lay.strips.map((t) => t.rect.x + t.rect.w) };
});
/** Panel `i` (from the end: negative) brought into view; its box in the window. */
const panelAt = async (i) => {
  const r = await page.evaluate((i) => {
    const v = window.anytrellisViews[0];
    const r = v.lay.panels.at(i).rect;
    v.scroller.scrollLeft = r.x - 200;
    window.scrollBy(0, v.stage.getBoundingClientRect().top + r.y - 250);
    const s = v.stage.getBoundingClientRect();
    return { x: s.left + r.x, y: s.top + r.y, width: r.w, height: r.h };
  }, i);
  await page.waitForTimeout(80);
  return r;
};
/** How many of a panel's pixels on the screen are its marks' (blue). */
const inked = async (i) => {
  const clip = await panelAt(i);
  const png = (await page.screenshot({ clip })).toString("base64");
  return page.evaluate(async (png) => {
    const image = new Image();
    image.src = `data:image/png;base64,${png}`;
    await image.decode();
    const c = document.createElement("canvas");
    [c.width, c.height] = [image.width, image.height];
    const ctx = c.getContext("2d");
    ctx.drawImage(image, 0, 0);
    const d = ctx.getImageData(0, 0, c.width, c.height).data;
    let n = 0;
    for (let k = 0; k < d.length; k += 4) if (d[k + 2] > d[k] + 60) n++;
    return n;
  }, png);
};

// ---- 40 columns: scrolled sideways ---------------------------------------------------------
await open("wide");
let s = await state();
check(s.lay > s.box && s.whole === s.lay, `wider than the plot, the whole of it to scroll to (${s.lay} px in ${s.box})`);
check(Math.max(...s.strips) <= s.lay, "the row strips inside it");
check(/atr-more-right/.test(s.frame) && !/atr-more-left/.test(s.frame), `shaded on the right, where it goes on (${s.frame})`);
await page.screenshot({ path: join(out, `wide-${tag}.png`) });
const wide = [await inked(0), await inked(39), await inked(-1)];
check(wide.every((n) => n > 20), `marks in the first, the 40th and the last panel (${wide} px)`);
await page.evaluate(() => { window.anytrellisViews[0].scroller.scrollLeft = 1e6; });
await page.waitForTimeout(80);
s = await state();
check(/atr-more-left/.test(s.frame) && !/atr-more-right/.test(s.frame), `at its end, shaded on the left (${s.frame})`);
await page.screenshot({ path: join(out, `wide-end-${tag}.png`) });

// the pointer finds the marks where they are drawn, the tooltip in view
let r = await panelAt(-1);
await page.mouse.move(r.x + r.width / 2, r.y + r.height / 2);
await page.waitForTimeout(150);
const tip = await page.evaluate(() => {
  const v = window.anytrellisViews[0];
  const t = v.tip.getBoundingClientRect();
  const f = v.scroller.getBoundingClientRect();
  return { shown: v.tip.style.display === "block", text: v.tip.textContent, inside: t.left >= f.left - 1 && t.right <= f.right + 1 };
});
check(tip.shown && tip.inside && /c39/.test(tip.text), `the last panel's tooltip, in view (${JSON.stringify(tip)})`);

// the arrow keys' panel comes into view
await page.evaluate(() => { const v = window.anytrellisViews[0]; v.scroller.scrollLeft = 0; window.scrollTo(0, 0); v.root.focus(); });
for (let i = 0; i < 38; i++) await page.keyboard.press("ArrowRight");
await page.waitForTimeout(80);
const ring = await page.evaluate(() => {
  const v = window.anytrellisViews[0];
  const b = v.lay.panels.find((p) => p.index === v.ring)?.rect;
  return b && { x: b.x, in: b.x >= v.scroller.scrollLeft && b.x + b.w <= v.scroller.scrollLeft + v.scroller.clientWidth };
});
check(ring?.in && ring.x > s.box, `the arrow keys scroll to the panel they reach (${JSON.stringify(ring)})`);

// an image of it has every panel, wherever it is scrolled to
const image = await page.evaluate(async () => {
  const v = window.anytrellisViews[0];
  const before = v.scroller.scrollLeft;
  const svg = v.svgImage();
  const png = await createImageBitmap(await v.pngImage());
  return { svg: Number(/width="([\d.]+)"/.exec(svg)[1]), png: png.width, rows: ["row 0", "row 1"].every((t) => svg.includes(t)), kept: v.scroller.scrollLeft === before };
});
check(image.svg >= s.lay && image.png === 2 * image.svg && image.rows && image.kept, `an exported image as wide as the panels (${JSON.stringify(image)})`);

// room for them all: nothing to scroll
await page.setViewportSize({ width: 1700, height: 700 });
await page.waitForTimeout(200);
s = await state();
check(s.whole === s.box && s.lay === s.box && !/atr-more/.test(s.frame), `in a wider window it fits (${s.lay} px in ${s.box})`);
await page.setViewportSize({ width: 800, height: 700 });

// a legend right of the panels: after the last of them
await open("wide-legend");
s = await state();
const legend = await page.evaluate(() => {
  const v = window.anytrellisViews[0];
  return { x: v.legend.offsetLeft, w: v.legend.offsetWidth, inside: v.stage.contains(v.legend) };
});
check(legend.inside && legend.x >= s.lay && legend.x + legend.w <= s.whole, `the legend right of the last column (${JSON.stringify(legend)}, panels ${s.lay}, whole ${s.whole})`);

// ---- 100 rows: more pixels than a canvas may have ------------------------------------------
await open("tall");
s = await state();
const tall = [await inked(0), await inked(100), await inked(-1)];
check(tall.every((n) => n > 20), `marks in the first, a middle and the last row (${tall} px, canvas ${s.canvas})`);
await page.screenshot({ path: join(out, `tall-${tag}.png`) });

check(errors.length === 0, `no page errors (${errors.join("; ")})`);
await browser.close();
if (failures.length) process.exit(1);
