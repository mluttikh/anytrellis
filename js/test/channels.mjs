// Shapes, sizes, dashes, opacity and line widths on save_html pages: legends that draw
// them, a hovered point's ring as big as the point, dashes with gaps on screen, marks of
// their own opacity, lines of their own width, and exported SVGs that keep them.
//   node test/channels.mjs <pages dir> [screenshot dir] [renderer]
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
/** The SVG the Export menu downloads. */
async function exportSvg(name) {
  await page.click(".atr-toolbar button[aria-haspopup='menu']");
  const downloading = page.waitForEvent("download");
  await page.click(".atr-export-item[data-export='svg']");
  const d = await downloading;
  const path = join(out, `channels-${tag}-${name}.svg`);
  await d.saveAs(path);
  return readFileSync(path, "utf8");
}

// ---- shapes and sizes ----------------------------------------------------------------------
await open("channels.html");
const legend = await page.evaluate(() => {
  const groups = [...document.querySelectorAll(".atr-legend-group")];
  return groups.map((g) => ({ title: g.querySelector(".atr-legend-title")?.textContent, glyphs: g.querySelectorAll("canvas.atr-glyph").length, items: g.querySelectorAll(".atr-legend-item").length }));
});
check(legend.length === 2 && legend[0].glyphs === 3 && legend[0].items === 3, `one legend for colour and shape, its entries drawn as shapes (${JSON.stringify(legend)})`);
check(legend[1]?.glyphs >= 3 && legend[1].glyphs === legend[1].items, "a size legend of points");
const big = await page.evaluate(() => {
  const v = window.anytrellisViews[0];
  const layer = v.scene.layers[0];
  const w = v.views[0];
  // the largest point of the first panel, and its radius
  let best = -1;
  for (let i = layer.starts[w.panel]; i < layer.starts[w.panel + 1]; i++) if (best < 0 || layer.radii[i] > layer.radii[best]) best = i;
  const r = v.stage.getBoundingClientRect();
  const c = layer.coords;
  return { kind: layer.kind, r: layer.radii[best], half: layer.halfWidth, x: r.left + w.map.ox + c[best * 4] * w.map.sx, y: r.top + w.map.oy + c[best * 4 + 1] * w.map.sy, small: Math.min(...layer.radii.filter((x) => x > 0)) };
});
check(big.kind === 3, "points of shapes and sizes are drawn as shapes");
check(big.small < big.r && big.r <= big.half + 1e-6, `sizes from ${big.small.toFixed(1)} to ${big.r.toFixed(1)} px`);
await page.mouse.move(big.x, big.y);
await page.waitForTimeout(150);
const ring = await page.evaluate(() => window.anytrellisViews[0].front_.hovers[0]?.r ?? null);
check(ring !== null && Math.abs(ring - Math.max(3, big.r)) < 1e-6, `the hovered point's ring is as big as it (${ring})`);
await page.mouse.move(5, 5);
const shapes = await exportSvg("shapes");
check(shapes.includes("<svg") && (shapes.match(/<path/g) ?? []).length > 10, "the exported SVG draws the points as paths");
await page.screenshot({ path: join(out, `channels-${tag}.png`) });

// ---- dashes --------------------------------------------------------------------------------
await open("dashes.html");
// (a WebGPU canvas can't be read back once shown)
const readable = await page.evaluate(() => window.anytrellisViews[0].renderer.kind !== "webgpu");
const runs = await page.evaluate(() => {
  const v = window.anytrellisViews[0];
  const w = v.views[0];
  const marks = v.renderer.canvas;
  const copy = document.createElement("canvas");
  copy.width = marks.width;
  copy.height = marks.height;
  const ctx = copy.getContext("2d");
  ctx.drawImage(marks, 0, 0);
  const row = (y) => {
    const py = Math.round((w.map.oy + y * w.map.sy) * v.dpr);
    const x0 = Math.round((w.map.ox + 5 * w.map.sx) * v.dpr);
    const x1 = Math.round((w.map.ox + 95 * w.map.sx) * v.dpr);
    const d = ctx.getImageData(x0, py, x1 - x0, 1).data;
    let ink = 0;
    let changes = 0;
    let was = null;
    for (let i = 0; i < d.length; i += 4) {
      const on = d[i + 3] > 100;
      ink += on ? 1 : 0;
      if (was !== null && on !== was) changes++;
      was = on;
    }
    return { ink: ink / (d.length / 4), changes };
  };
  return { solid: row(1), dashed: row(2) };
});
if (readable) {
  check(runs.solid.ink > 0.98 && runs.solid.changes === 0, `the first level's line is solid (${JSON.stringify(runs.solid)})`);
  check(runs.dashed.changes > 20 && runs.dashed.ink > 0.3 && runs.dashed.ink < 0.8, `the second's has dashes and gaps (${JSON.stringify(runs.dashed)})`);
}
const glyphs = await page.$$eval("canvas.atr-glyph", (c) => c.length);
check(glyphs === 2, "its legend draws each line's dash");
const dashes = await exportSvg("dashes");
check(dashes.includes('stroke-dasharray="'), "the exported SVG's legend draws the dash");
check((dashes.match(/M/g) ?? []).length > 40, "and its line, a piece a dash");
await page.screenshot({ path: join(out, `channels-dashes-${tag}.png`) });

// ---- opacity -------------------------------------------------------------------------------
await open("faded.html");
const faded = await page.evaluate(() => {
  const v = window.anytrellisViews[0];
  const layer = v.scene.layers[0];
  const c = layer.set.colors;
  const alphas = new Set();
  for (let i = 0; i < layer.set.count; i++) alphas.add(c[i * 4 + 3]);
  const groups = [...document.querySelectorAll(".atr-legend-group")];
  const swatches = groups.map((g) => [...g.querySelectorAll(".atr-swatch")].map((s) => getComputedStyle(s).backgroundColor));
  return { alphas: [...alphas].sort((a, b) => a - b), swatches };
});
check(faded.alphas.length > 20 && faded.alphas[0] >= 50 && faded.alphas[0] <= 52 && faded.alphas.at(-1) > 240, `each mark its own opacity, 0.2 to 1 (${faded.alphas.length} of them, ${faded.alphas[0]} to ${faded.alphas.at(-1)})`);
const ramp = (faded.swatches[1] ?? []).map((c) => Number(/rgba\([^)]*,\s*([\d.]+)\)/.exec(c)?.[1] ?? 1));
check(faded.swatches.length === 2 && ramp.length >= 3 && ramp.every((a, i) => i === 0 || a > ramp[i - 1]), `a legend of squares, fainter to more opaque (${JSON.stringify(ramp)})`);
const fadedSvg = await exportSvg("opacity");
const opacities = new Set([...fadedSvg.matchAll(/(?:fill|stroke)-opacity="([\d.]+)"/g)].map((m) => m[1]));
check(opacities.size > 10, `the exported SVG keeps each mark's opacity (${opacities.size} of them)`);
await page.screenshot({ path: join(out, `channels-opacity-${tag}.png`) });

// ---- line widths ---------------------------------------------------------------------------
await open("weighted.html");
const thick = await page.evaluate(() => {
  const v = window.anytrellisViews[0];
  const w = v.views[0];
  const layer = v.scene.layers[0];
  const out = { radii: [...new Set(layer.radii ?? [])], webgpu: v.renderer.kind === "webgpu", thin: 0, thick: 0 };
  if (out.webgpu) return out;
  const marks = v.renderer.canvas;
  const copy = document.createElement("canvas");
  copy.width = marks.width;
  copy.height = marks.height;
  const ctx = copy.getContext("2d");
  ctx.drawImage(marks, 0, 0);
  // the most rows of ink in a column about a line's y, over its run (CSS px)
  const across = (y) => {
    const cy = Math.round((w.map.oy + y * w.map.sy) * v.dpr);
    const x0 = Math.round((w.map.ox + 10 * w.map.sx) * v.dpr);
    const x1 = Math.round((w.map.ox + 90 * w.map.sx) * v.dpr);
    const half = Math.round(12 * v.dpr);
    const d = ctx.getImageData(x0, cy - half, x1 - x0, 2 * half + 1).data;
    let most = 0;
    for (let x = 0; x < x1 - x0; x++) {
      let ink = 0;
      for (let r = 0; r <= 2 * half; r++) ink += d[(r * (x1 - x0) + x) * 4 + 3] > 100 ? 1 : 0;
      most = Math.max(most, ink);
    }
    return most / v.dpr;
  };
  out.thin = across(1);
  out.thick = across(2);
  return out;
});
check(thick.radii.length === 2 && Math.abs(Math.min(...thick.radii) - 0.5) < 1e-6 && Math.abs(Math.max(...thick.radii) - 4) < 1e-6, `each segment its own width: half-widths ${JSON.stringify(thick.radii)} px`);
if (!thick.webgpu) check(thick.thin <= 2 && thick.thick >= 7 && thick.thick <= 9, `drawn so: the thin line ${thick.thin} px across, the thick dashed one ${thick.thick} px`);
const lines = await page.$$eval(".atr-legend-group", (gs) => gs.map((g) => g.querySelectorAll("canvas.atr-glyph").length));
check(lines.length === 2 && lines[1] === 5, `a legend of lines of the widths (${JSON.stringify(lines)})`);
const weighted = await exportSvg("widths");
const strokes = new Set([...weighted.matchAll(/stroke-width="([\d.]+)"/g)].map((m) => Number(m[1])));
check(strokes.has(1) && strokes.has(8), `the exported SVG keeps each line's width (${[...strokes].sort((a, b) => a - b).join(", ")})`);
await page.screenshot({ path: join(out, `channels-widths-${tag}.png`) });

// ---- arrowheads ---------------------------------------------------------------------------
await open("arrows.html");
// ink on the head's strokes, 6 px back from the tip and 3 px off the line: none without a head
const headInk = () =>
  page.evaluate(() => {
    const v = window.anytrellisViews[0];
    if (v.renderer.kind === "webgpu") return null;
    const w = v.views[0];
    const tip = [w.map.ox + 80 * w.map.sx, w.map.oy + 1 * w.map.sy];
    const marks = v.renderer.canvas;
    const copy = document.createElement("canvas");
    copy.width = marks.width;
    copy.height = marks.height;
    const ctx = copy.getContext("2d");
    ctx.drawImage(marks, 0, 0);
    const at = (x, y) => ctx.getImageData(Math.round(x * v.dpr), Math.round(y * v.dpr), 1, 1).data[3];
    const back = 6 * Math.cos(Math.PI / 6);
    const off = 6 * Math.sin(Math.PI / 6);
    return { above: at(tip[0] - back, tip[1] - off), below: at(tip[0] - back, tip[1] + off), past: at(tip[0] + 6, tip[1] - 3), sx: w.map.sx };
  });
const head = await headInk();
if (head) check(head.above > 100 && head.below > 100 && head.past === 0, `an arrowhead at the segment's end (ink ${head.above}, ${head.below}; past the tip ${head.past})`);
// zoomed in about the tip: the head the same size in pixels
const tipAt = await page.evaluate(() => {
  const v = window.anytrellisViews[0];
  const w = v.views[0];
  const r = v.renderer.canvas.getBoundingClientRect();
  return [r.left + w.map.ox + 80 * w.map.sx, r.top + w.map.oy + 1 * w.map.sy];
});
await page.mouse.click(tipAt[0] - 40, tipAt[1] + 30);
await page.mouse.move(tipAt[0], tipAt[1]);
await page.mouse.wheel(0, -300);
await page.waitForTimeout(150);
const zoomed = await headInk();
if (zoomed) check(zoomed.sx > head.sx * 1.2 && zoomed.above > 100 && zoomed.below > 100, `zoomed in (${(zoomed.sx / head.sx).toFixed(2)}×), the head keeps its size (ink ${zoomed.above}, ${zoomed.below})`);
const arrowSvg = await exportSvg("arrows");
const pieces = [...arrowSvg.matchAll(/<path d="([^"]+)" fill="none"[^>]*stroke-linecap="round"/g)].reduce((n, m) => n + (m[1].match(/M/g) ?? []).length, 0);
check(pieces === 3, `the exported SVG draws the segment and its head's two strokes (${pieces})`);
await page.screenshot({ path: join(out, `channels-arrows-${tag}.png`) });

// ---- beeswarm ------------------------------------------------------------------------------
await open("swarm.html");
// each point's place (px) and radius; the least room between two (less the gap), the points
// held at a full band's edge left out
const swarmed = () =>
  page.evaluate(() => {
    const v = window.anytrellisViews[0];
    const w = v.views[0];
    const layer = v.scene.layers[0];
    const c = layer.coords;
    const band = Math.abs(w.map.sx);
    const pts = [];
    for (let i = layer.starts[0]; i < layer.starts[1]; i++) {
      if (!Number.isFinite(c[i * 4]) || !Number.isFinite(c[i * 4 + 1])) continue;
      const off = c[i * 4] - Math.round(c[i * 4]);
      pts.push({ i, x: w.map.ox + c[i * 4] * w.map.sx, y: w.map.oy + c[i * 4 + 1] * w.map.sy, off, edge: Math.abs(off) > 0.45 - 1e-6, r: layer.radii ? layer.radii[i] : layer.halfWidth });
    }
    let least = Infinity;
    for (let a = 0; a < pts.length; a++) {
      for (let b = 0; b < a; b++) {
        if (pts[a].edge || pts[b].edge) continue;
        least = Math.min(least, Math.hypot(pts[a].x - pts[b].x, pts[a].y - pts[b].y) - pts[a].r - pts[b].r - 1);
      }
    }
    const rect = v.renderer.canvas.getBoundingClientRect();
    const far = pts.reduce((m, p) => (Math.abs(p.off) > Math.abs(m.off) ? p : m), pts[0]);
    return { n: pts.length, spread: pts.filter((p) => Math.abs(p.off) > 0.01).length, widest: Math.abs(far.off) * band, least, band, far: { x: rect.left + far.x, y: rect.top + far.y } };
  });
const bees = await swarmed();
check(bees.spread > bees.n * 0.8 && bees.least > -0.05, `a swarm: ${bees.spread} of ${bees.n} points beside their band's middle, none touching (least room ${bees.least.toFixed(2)} px)`);
// hovering the point furthest out finds it where it is drawn
await page.mouse.move(bees.far.x, bees.far.y);
await page.waitForTimeout(150);
const beeRing = await page.evaluate(() => window.anytrellisViews[0].front_.hovers[0] ?? null);
const beeBox = await page.evaluate(() => window.anytrellisViews[0].renderer.canvas.getBoundingClientRect().toJSON());
check(beeRing !== null && Math.hypot(beeBox.left + beeRing.x - bees.far.x, beeBox.top + beeRing.y - bees.far.y) < 0.5, `hovering a point at its swarm's edge rings it there (${beeRing ? "found" : "nothing"})`);
await page.screenshot({ path: join(out, `channels-swarm-${tag}.png`) });
// a narrower page: laid out again at the panels' new size
await page.setViewportSize({ width: 600, height: 800 });
await page.waitForTimeout(400);
const narrow = await swarmed();
check(narrow.band < bees.band && narrow.least > -0.05, `narrower (bands ${bees.band.toFixed(0)} → ${narrow.band.toFixed(0)} px): laid out again, none touching (least room ${narrow.least.toFixed(2)} px)`);
await page.setViewportSize({ width: 1000, height: 800 });

// dodged: each colour's swarm in its slot (two colours: centred at ∓0.2, reaching 0.45 of
// its 0.4), none touching
await open("swarm-dodge.html");
const slots = await page.evaluate(() => {
  const v = window.anytrellisViews[0];
  const w = v.views[0];
  const layer = v.scene.layers[0];
  const c = layer.coords;
  const codes = layer.codes;
  let outside = 0;
  let wrong = 0;
  let n = 0;
  const pts = [];
  for (let i = layer.starts[0]; i < layer.starts[1]; i++) {
    if (!Number.isFinite(c[i * 4])) continue;
    const off = c[i * 4] - Math.round(c[i * 4]);
    const centre = codes ? (codes[i] + 0.5) * 0.4 - 0.4 : NaN;
    n++;
    if (Math.abs(off - centre) > 0.45 * 0.4 + 1e-6) outside++;
    if (Math.sign(off) !== Math.sign(centre)) wrong++;
    pts.push({ x: c[i * 4] * w.map.sx, y: c[i * 4 + 1] * w.map.sy, r: layer.halfWidth, edge: Math.abs(Math.abs(off - centre) - 0.18) < 1e-6 });
  }
  let least = Infinity;
  for (let a = 0; a < pts.length; a++) {
    for (let b = 0; b < a; b++) {
      if (pts[a].edge || pts[b].edge) continue;
      least = Math.min(least, Math.hypot(pts[a].x - pts[b].x, pts[a].y - pts[b].y) - pts[a].r - pts[b].r - 1);
    }
  }
  return { n, outside, wrong, least, codes: !!codes };
});
check(slots.codes && slots.n > 300 && slots.outside === 0 && slots.wrong === 0 && slots.least > -0.05, `dodged: ${slots.n} points, each colour's in its own slot (${slots.outside} outside, ${slots.wrong} on the wrong side), none touching (least room ${slots.least.toFixed(2)} px)`);
await page.screenshot({ path: join(out, `channels-swarm-dodge-${tag}.png`) });

check(errors.length === 0, `no page errors (${errors.join("; ")})`);
await browser.close();
if (failures.length) process.exit(1);
