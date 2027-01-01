// Plots put in a page after it loaded, and taken off it again, as a documentation site swaps
// its pages (instant navigation): they start, let go of what they hold, and start afresh when
// put back; the code loaded twice runs once; an old copy of the code says so:
//   node test/embed.mjs <pages dir> [screenshot dir] [webgpu|webgl2|canvas2d]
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
const parts = JSON.parse(readFileSync(join(dir, "embed.json"), "utf8"));
const errors = [];
const said = [];
const page = await browser.newPage({ viewport: { width: 1000, height: 800 } });
page.on("pageerror", (e) => errors.push(String(e)));
page.on("console", (m) => said.push(m.text()));
await page.goto(`file://${join(dir, "embed.html")}${renderer ? `?renderer=${renderer}` : ""}`);
const put = (html) => page.evaluate((h) => void (document.querySelector("main").innerHTML = h), html);
const ready = (n) => page.waitForFunction((k) => document.querySelectorAll(".anytrellis-embed[data-state='ready']").length === k, n, { timeout: 10000 }).then(() => true, () => false);
const views = () => page.evaluate(() => (window.anytrellisViews ?? []).length);
const roots = () => page.evaluate(() => document.querySelectorAll(".anytrellis-embed .atr-root").length);

await put(parts.one);
check(await ready(1), "a plot put in the page after it loaded starts");
check((await roots()) === 1 && (await views()) === 1, "once, though the page loads the code twice");
if (renderer) await page.screenshot({ path: join(out, `embed-${renderer}.png`) });

// taken off: destroyed, and its canvases' contexts let go
await page.evaluate(() => (window.was = window.anytrellisViews[0]));
await put("<p>Another page</p>");
await page.waitForTimeout(200);
check((await views()) === 0 && (await page.evaluate(() => window.was.destroyed)), "taken off the page, it is destroyed");

// many pages visited: browsers keep about 16 WebGL contexts and lose the oldest
for (let i = 0; i < 24; i++) {
  await put(parts.one);
  if (!(await ready(1))) break;
}
check((await ready(1)) && (await views()) === 1, "24 pages later, one view is left and it is drawn");
check(!said.some((t) => /context|falling back/i.test(t)), `no context was lost ${said.join("; ")}`);

// the same element moved is kept; taken off and put back, it starts afresh
await page.evaluate(() => {
  window.was = window.anytrellisViews[0];
  const host = document.querySelector(".anytrellis-embed");
  document.querySelector("main").append(document.createElement("section"));
  document.querySelector("section").append(host);
});
await page.waitForTimeout(200);
check(await page.evaluate(() => window.anytrellisViews[0] === window.was && !window.was.destroyed), "moved in the page, it is kept");
await page.evaluate(() => {
  window.host = document.querySelector(".anytrellis-embed");
  window.host.remove();
});
await page.waitForTimeout(200);
await page.evaluate(() => document.querySelector("main").append(window.host));
check((await ready(1)) && (await roots()) === 1, "taken off and put back, it starts again");

// taken off while it starts
await put(parts.one);
await page.waitForFunction(() => document.querySelector(".anytrellis-embed").dataset.state);
await put("");
await page.waitForTimeout(400);
check((await views()) === 0, "taken off while it starts, nothing is left");

// a figure with one legend: chosen, left, and come back to
await put(parts.figure);
await ready(2);
const chosen = () => page.evaluate(() => window.anytrellisViews.filter((v) => v.selection).length);
await page.click(".anytrellis-figure-legend .atr-legend-item");
await page.waitForTimeout(500);
check((await chosen()) === 2, "a figure's legend, put in later, chooses in both its plots");
const on = () => page.evaluate(() => document.querySelector(".anytrellis-figure-legend").innerHTML.replace(/id="[^"]*"/g, ""));
const withChoice = await on();
await put("");
await page.waitForTimeout(200);
await put(parts.figure);
await ready(2);
check((await chosen()) === 0 && (await on()) !== withChoice, "come back to, nothing is chosen, nor shown as chosen");
if (renderer) await page.screenshot({ path: join(out, `embed-figure-${renderer}.png`) });

// a link: one plot taken off takes its selection along
await put(parts.link);
await ready(2);
await page.evaluate(() => window.anytrellisViews[0].setBrush({ x: [0, 1e9], y: null, panel: null, legend: null, lasso: null }, true));
await page.waitForTimeout(300);
const lit = () => page.evaluate(() => !!window.anytrellisViews.at(-1).highlight);
check(await lit(), "linked plots put in later are linked");
await page.evaluate(() => document.querySelector(".anytrellis-embed").remove());
await page.waitForTimeout(300);
check((await views()) === 1 && !(await lit()), "the plot that chose taken off, the other shows all again");

// a page of 0.12 or before: the data in a script
await page.evaluate((h) => {
  const host = new DOMParser().parseFromString(h, "text/html").querySelector(".anytrellis-embed");
  const script = document.createElement("script");
  script.type = "application/json";
  script.textContent = host.dataset.plot;
  host.removeAttribute("data-plot");
  host.append(script);
  document.querySelector("main").replaceChildren(host);
}, parts.one);
check(await ready(1), "a plot embedded by an earlier anytrellis is read");

// versions
await put(parts.newer);
await ready(1);
check(said.filter((t) => t.includes("save_bundle")).length === 1, "a plot newer than the page's code is drawn, with a warning");
await put(parts.unread);
await page.waitForSelector(".anytrellis-embed[data-state='error']");
const text = await page.innerText(".anytrellis-embed");
check(text.includes("save_bundle") && (await roots()) === 0, `data the code can't read: said in its place (${text})`);
check(!errors.length, `no errors on the page ${errors.join("; ")}`);
await browser.close();
process.exit(failures.length ? 1 : 0);
