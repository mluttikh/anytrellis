// Forced colours (Windows High Contrast) on a save_html page: turned on with the page open,
// the plot's text, axes, background and accent are the system's colours (widget.css,
// drawing.ts: readTheme), drawn so on its canvases; the data keeps its colours, in the
// legend's and the tooltip's swatches; turned off, the theme's colours come back.
//   node test/contrast.mjs <pages dir> [screenshot dir] [renderer]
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
const page = await browser.newPage({ viewport: { width: 1000, height: 800 } });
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
  await page.waitForTimeout(300);
};

// the plot's colours (readTheme), the canvases' pixels of a colour, a swatch's background
const state = () =>
  page.evaluate(() => {
    const v = window.anytrellisViews[0];
    const root = document.querySelector(".atr-root");
    const probe = (name) => {
      const s = document.createElement("span");
      s.style.color = name;
      root.append(s);
      const c = getComputedStyle(s).color;
      s.remove();
      return c;
    };
    const rgb = (c) => {
      const ctx = document.createElement("canvas").getContext("2d");
      ctx.fillStyle = c;
      ctx.fillRect(0, 0, 1, 1);
      return [...ctx.getImageData(0, 0, 1, 1).data.slice(0, 3)];
    };
    // the pixels (of every 2-D canvas: the axes, the grid, the text) of each colour asked for
    const count = (colors) => {
      const want = colors.map(rgb);
      const n = want.map(() => 0);
      for (const c of root.querySelectorAll("canvas")) {
        if (c === v.renderer.canvas || !c.width || !c.height) continue;
        const d = c.getContext("2d")?.getImageData(0, 0, c.width, c.height).data;
        if (!d) continue;
        for (let i = 0; i < d.length; i += 4) {
          if (d[i + 3] < 250) continue;
          want.forEach((w, k) => {
            if (Math.abs(d[i] - w[0]) <= 2 && Math.abs(d[i + 1] - w[1]) <= 2 && Math.abs(d[i + 2] - w[2]) <= 2) n[k]++;
          });
        }
      }
      return n;
    };
    return {
      theme: { text: v.theme.text, bg: v.theme.bg, axis: v.theme.axis, accent: v.theme.accent },
      system: { text: probe("CanvasText"), bg: probe("Canvas"), accent: probe("Highlight") },
      background: getComputedStyle(root).backgroundColor,
      pixels: count(["#a3abb5", v.theme.axis]),
    };
  });

await open("channels.html");
const before = await state();
check(before.theme.axis === "#a3abb5" && before.pixels[0] > 50, `the theme's colours drawn (axis ${before.theme.axis}: ${before.pixels[0]} px)`);

// Windows High Contrast turned on with the page open
await page.emulateMedia({ forcedColors: "active" });
await page.waitForTimeout(300);
const forced = await state();
check(forced.theme.text === forced.system.text && forced.theme.bg === forced.system.bg && forced.theme.accent === forced.system.accent, `forced colours: the plot's text, background and accent the system's (${forced.theme.text} on ${forced.theme.bg})`);
check(forced.background === forced.system.bg, `its background the system's (${forced.background})`);
check(forced.pixels[0] === 0 && forced.pixels[1] > 50, `the axes drawn in the system's colour (${forced.pixels[1]} px), none in the theme's grey (${forced.pixels[0]})`);
// a tooltip's swatch too
const mark = await page.evaluate(() => {
  const v = window.anytrellisViews[0];
  const w = v.views[0];
  const layer = v.scene.layers[0];
  const i = layer.starts[0];
  const r = v.renderer.canvas.getBoundingClientRect();
  return { x: r.left + w.map.ox + layer.coords[i * 4] * w.map.sx, y: r.top + w.map.oy + layer.coords[i * 4 + 1] * w.map.sy };
});
await page.mouse.move(mark.x, mark.y);
await page.waitForTimeout(200);
const tip = await page.evaluate(() => {
  const s = document.querySelector(".atr-tip .atr-tip-swatch");
  return s ? { color: getComputedStyle(s).backgroundColor, text: getComputedStyle(document.querySelector(".atr-tip")).color } : null;
});
check(tip !== null && tip.color !== forced.system.bg && tip.color !== forced.system.text, `a tooltip's swatch keeps its data colour (${tip?.color}), its text the system's (${tip?.text})`);
await page.screenshot({ path: join(out, `contrast-forced-${tag}.png`) });

// and off again
await page.mouse.move(5, 5);
await page.emulateMedia({ forcedColors: "none" });
await page.waitForTimeout(300);
const after = await state();
check(after.theme.axis === "#a3abb5" && after.theme.text === before.theme.text && after.pixels[0] > 50, `forced colours off: the theme's colours again (axis ${after.theme.axis}: ${after.pixels[0]} px)`);

// a legend of colour squares (not glyphs drawn on canvases): each keeps its data colour
await open("faded.html");
const squares = () => page.$$eval(".atr-legend .atr-swatch:not(canvas)", (s) => s.map((e) => getComputedStyle(e).backgroundColor));
const plain = await squares();
await page.emulateMedia({ forcedColors: "active" });
await page.waitForTimeout(300);
const kept = await squares();
check(plain.length >= 6 && JSON.stringify(kept) === JSON.stringify(plain), `a legend's squares keep their data colours (${kept.length}: ${kept.slice(0, 2).join(", ")}, …)`);
await page.screenshot({ path: join(out, `contrast-legend-${tag}.png`) });
await page.emulateMedia({ forcedColors: "none" });

check(errors.length === 0, `no page errors (${errors.join("; ")})`);
await browser.close();
if (failures.length) process.exit(1);
