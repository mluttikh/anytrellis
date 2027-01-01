// axis(min_span=, midpoint=): a panel of noise keeps the least width while y is fitted to the data in
// view, and may be zoomed closer; a midpoint stays in the middle while fitted:
//   node test/minspan.mjs <pages dir> [screenshot dir] [webgpu|webgl2|canvas2d]
import { existsSync, readdirSync } from "node:fs";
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
const page = await browser.newPage({ viewport: { width: 940, height: 600 } });
page.on("pageerror", (e) => errors.push(String(e)));
await page.goto(`file://${join(dir, "min-span.html")}${renderer ? `?renderer=${renderer}` : ""}`);
await page.waitForSelector(".anytrellis-embed[data-state='ready']");
await page.waitForTimeout(200);
const state = () => page.evaluate(() => { const v = window.anytrellisViews[0]; return { fit: v.fitY, y: v.views.map((w) => w.y[1] - w.y[0]), x: v.views.map((w) => w.x[1] - w.x[0]), rect: { ...v.views[0].rect } }; });
const near = (a, b) => Math.abs(a - b) < 1e-6;
const start = await state();
check(near(start.y[0], 0.02) && start.y[1] > 1, "noise starts 0.02 wide, the signal as wide as it is");
await page.screenshot({ path: join(out, "min-span.png") });
const stage = await (await page.$(".atr-stage")).boundingBox();
const at = [stage.x + start.rect.x + start.rect.w / 2, stage.y + start.rect.y + start.rect.h / 2];
await page.mouse.click(...at);
await page.keyboard.press("y");
await page.waitForTimeout(150);
let s = await state();
check(s.fit && near(s.y[0], 0.02), "fitted to the data in view, noise stays 0.02 wide");
await page.mouse.move(...at);
await page.mouse.wheel(0, -400);
await page.waitForTimeout(150);
s = await state();
check(s.x[0] < start.x[0] && near(s.y[0], 0.02) && s.y[1] < start.y[1], "and zoomed in along x, while the signal fits closer");
await page.keyboard.down("Shift");
await page.mouse.wheel(0, -400);
await page.keyboard.up("Shift");
await page.waitForTimeout(150);
s = await state();
check(!s.fit && s.y[0] < 0.019, "zooming y by hand goes closer");

await page.goto(`file://${join(dir, "midpoint.html")}${renderer ? `?renderer=${renderer}` : ""}`);
await page.waitForSelector(".anytrellis-embed[data-state='ready']");
await page.waitForTimeout(200);
const ends = () => page.evaluate(() => window.anytrellisViews[0].views.map((w) => [...w.y]));
const centred = (ys) => ys.every(([a, b]) => near(a, -b));
const wide = await ends();
check(centred(wide), "a midpoint is in the middle at the start");
await page.screenshot({ path: join(out, "midpoint.png") });
await page.mouse.click(...at);
await page.keyboard.press("y");
await page.mouse.wheel(0, -400);
await page.waitForTimeout(150);
const close = await ends();
check(centred(close) && close[0][1] < wide[0][1], "and while y is fitted to the data in view");
check(errors.length === 0, `no page errors ${errors.join(" | ")}`);
await browser.close();
process.exit(failures.length ? 1 : 0);
