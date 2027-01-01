// Text next to the data (Python: figure.py does the same): labels at the ends of lines
// (`line(label="end")`), text labels that keep out of each other's way (`repel=True`), and
// placing either in a panel's pixels, frame by frame, as the view zooms.

import type { PanelView } from "./drawing";
import type { Rect } from "./layout";
import type { InstanceSet } from "./renderers/renderer";
import type { LayerData, PanelMap } from "./scene";

/** A label at the end of a line: its series' name at the line's last point in view. */
export interface EndLabel {
  panel: number;
  /** The text's left and middle (CSS px), and the point it labels. */
  x: number;
  y: number;
  ax: number;
  ay: number;
  text: string;
  color: string;
  w: number;
  /** The layer (index in scene.layers), its series, and the colour legend whose level it
   * is (null: none): hovering it shows that level's marks, a click selects them. */
  layer: number;
  series: number;
  legend: number | null;
}

/** Room between a line's end and its label, and between labels (px). */
export const END_GAP = 5;

/** The labels at the ends of the lines labelled so: each series once in the plot, in the
 * panel where its line ends rightmost (then the top one), at the line's last point in view;
 * in each panel moved apart up or down so none covers another, and kept inside it.
 * `hidden`: a series not drawn (another shown alone). */
export function endLabels(layers: LayerData[], views: PanelView[], measure: (text: string) => number, fs: number, hidden: (layer: LayerData, series: number) => boolean = () => false): EndLabel[] {
  const out: EndLabel[] = [];
  layers.forEach((layer, li) => {
    const ends = layer.spec.end_labels;
    const series = layer.endSeries;
    if (!ends || !series) return;
    // each series' last point on screen in each panel
    const best = new Map<number, { v: PanelView; px: number; py: number; i: number }>();
    for (const v of views) {
      const { map, rect: r } = v;
      const here = new Map<number, { px: number; py: number; i: number }>();
      const c = layer.coords;
      for (let i = layer.starts[v.panel]; i < layer.starts[v.panel + 1]; i++) {
        const s = series[i];
        for (const k of [0, 2]) {
          const px = map.ox + c[i * 4 + k] * map.sx;
          const py = map.oy + c[i * 4 + k + 1] * map.sy;
          if (!(px >= r.x - 0.5 && px <= r.x + r.w + 0.5) || !Number.isFinite(py)) continue;
          const had = here.get(s);
          if (!had || px > had.px) here.set(s, { px, py, i });
        }
      }
      for (const [s, h] of here) {
        if (hidden(layer, s)) continue;
        const had = best.get(s);
        const better = !had || v.rect.x > had.v.rect.x + 0.5 || (Math.abs(v.rect.x - had.v.rect.x) <= 0.5 && v.rect.y < had.v.rect.y);
        if (better) best.set(s, { v, ...h });
      }
    }
    for (const [s, b] of best) {
      const r = b.v.rect;
      const text = ends.names[s] ?? "";
      const w = measure(text);
      const ay = Math.min(r.y + r.h, Math.max(r.y, b.py));
      const x = Math.max(r.x + 2, Math.min(b.px + END_GAP, r.x + r.w - 2 - w));
      const k = b.i * 4;
      const col = layer.set.colors;
      out.push({ panel: b.v.panel, x, y: ay, ax: b.px, ay, text, color: `rgb(${col[k]},${col[k + 1]},${col[k + 2]})`, w, layer: li, series: s, legend: ends.legend ?? null });
    }
  });
  // in each panel, apart from each other
  const byPanel = new Map<number, EndLabel[]>();
  for (const l of out) byPanel.set(l.panel, [...(byPanel.get(l.panel) ?? []), l]);
  const kept: EndLabel[] = [];
  for (const [p, ls] of byPanel) {
    const r = views.find((v) => v.panel === p)!.rect;
    for (const i of spread(ls, r.y + fs / 2, r.y + r.h - fs / 2, fs + 2, 2 * fs)) kept.push(ls[i]);
  }
  return kept;
}

/** Labels' middles moved apart to at least `gap` from where they want to be (`y`), inside
 * `lo`..`hi`: down past the one above, then (crowded at the bottom) up again. A label that
 * would end up more than `far` from its place is left out (too far to tell whose it is; as
 * many as fit, then, in a crowd). Returns the indices kept, in order of y. */
export function spread(ls: { y: number }[], lo: number, hi: number, gap: number, far: number): number[] {
  const order = ls.map((_, i) => i).sort((a, b) => ls[a].y - ls[b].y);
  const want = ls.map((l) => l.y);
  const kept: number[] = [];
  let last = -Infinity;
  for (const i of order) {
    const y = Math.max(want[i], lo, last + gap);
    if (y - want[i] > far || y > hi + far) continue;
    ls[i].y = y;
    last = y;
    kept.push(i);
  }
  let next = Infinity;
  for (let k = kept.length - 1; k >= 0; k--) {
    const l = ls[kept[k]];
    l.y = Math.min(l.y, hi, next - gap);
    next = l.y;
  }
  return kept;
}

/** A value on its line (`contour(z=)`): where its middle is and which way its line runs, in
 * the data, so that it stays on its line as the panel zooms; its room in px. */
export interface LineLabel {
  panel: number;
  /** The layer (index in scene.layers). */
  layer: number;
  x: number;
  y: number;
  dx: number;
  dy: number;
  w: number;
  h: number;
  text: string;
  color: string;
  alpha: number;
}

/** A value's size on its line, as a share of the text's. */
export const LABEL_SIZE = 0.9;
/** Room between a value and the ends of its line (px). */
const LABEL_PAD = 3;
/** A long line has its value about this often (px). */
const LABEL_EVERY = 320;
/** Lines are looked at every so many px. */
const STEP = 4;
/** The line seen on either side of its value, at least (steps). */
const STUB = 3;
/** The most a line may be longer than the straight way under its value (a share). */
const BEND = 0.04;

/** A box turned about its middle (px). */
export interface Turned {
  x: number;
  y: number;
  angle: number;
  w: number;
  h: number;
}

/** Where a value is at a panel's scales: turned as its line runs there, never upside down. */
export function labelBox(l: LineLabel, map: PanelMap): Turned {
  return { x: map.ox + l.x * map.sx, y: map.oy + l.y * map.sy, angle: upright(Math.atan2(l.dy * map.sy, l.dx * map.sx)), w: l.w, h: l.h };
}

const upright = (a: number): number => (a > Math.PI / 2 ? a - Math.PI : a <= -Math.PI / 2 ? a + Math.PI : a);

/** The share t0..t1 of the way from (ax, ay) to (bx, by) in a box (none: t0 above t1). */
function inside(ax: number, ay: number, bx: number, by: number, x0: number, y0: number, x1: number, y1: number): [number, number] {
  let t0 = 0;
  let t1 = 1;
  for (const [a, d, lo, hi] of [[ax, bx - ax, x0, x1], [ay, by - ay, y0, y1]]) {
    if (d === 0) {
      if (a < lo || a > hi) return [1, 0];
      continue;
    }
    const p = (lo - a) / d;
    const q = (hi - a) / d;
    t0 = Math.max(t0, Math.min(p, q));
    t1 = Math.min(t1, Math.max(p, q));
  }
  return [t0, t1];
}

/** A line in view: a point every STEP px (x, y in turn, from the panel's corner). */
interface Run {
  layer: number;
  level: number;
  first: number;
  xy: number[];
}

/** A layer's lines as they run through a panel. */
function runsOf(layer: LayerData, li: number, v: PanelView, hidden: (i: number) => boolean): Run[] {
  const out: Run[] = [];
  const c = layer.coords;
  const levels = layer.lineSeries!;
  const { map, rect: r } = v;
  let run: Run | null = null;
  let left = STEP; // to the next point
  for (let i = layer.starts[v.panel]; i < layer.starts[v.panel + 1]; i++) {
    const k = i * 4;
    if (run && (levels[i] !== run.level || c[k] !== c[k - 2] || c[k + 1] !== c[k - 1])) run = null;
    const ax = map.ox + c[k] * map.sx - r.x;
    const ay = map.oy + c[k + 1] * map.sy - r.y;
    const bx = map.ox + c[k + 2] * map.sx - r.x;
    const by = map.oy + c[k + 3] * map.sy - r.y;
    const [t0, t1] = inside(ax, ay, bx, by, 0, 0, r.w, r.h);
    if (!(t0 <= t1) || hidden(i)) {
      run = null;
      continue;
    }
    if (t0 > 0) run = null;
    const x0 = ax + t0 * (bx - ax);
    const y0 = ay + t0 * (by - ay);
    if (!run) {
      run = { layer: li, level: levels[i], first: i, xy: [x0, y0] };
      out.push(run);
      left = STEP;
    }
    const len = Math.hypot(bx - ax, by - ay) * (t1 - t0);
    const ux = len ? ((bx - ax) * (t1 - t0)) / len : 0;
    const uy = len ? ((by - ay) * (t1 - t0)) / len : 0;
    let at = left;
    for (; at <= len; at += STEP) run.xy.push(x0 + at * ux, y0 + at * uy);
    left = at - len;
    if (t1 < 1) run = null;
  }
  return out;
}

/** Whether two turned boxes overlap (separating axes). */
export function overlap(a: Turned, b: Turned): boolean {
  if (Math.hypot(a.x - b.x, a.y - b.y) > (Math.hypot(a.w, a.h) + Math.hypot(b.w, b.h)) / 2) return false;
  for (const t of [a.angle, a.angle + Math.PI / 2, b.angle, b.angle + Math.PI / 2]) {
    const c = Math.cos(t);
    const s = Math.sin(t);
    let reach = 0;
    for (const o of [a, b]) {
      const oc = Math.cos(o.angle);
      const os = Math.sin(o.angle);
      reach += (Math.abs(oc * c + os * s) * o.w + Math.abs(oc * s - os * c) * o.h) / 2;
    }
    if (Math.abs((a.x - b.x) * c + (a.y - b.y) * s) >= reach) return false;
  }
  return true;
}

/** The values written on the lines in a panel: where a line is straight, level and away
 * from the panel's edges, clear of other values, other lines and itself further on. Longer
 * lines first; a line with no such place has none (zooming in makes room). `measure`: a
 * text's width at `fs * LABEL_SIZE`. */
export function lineLabels(layers: LayerData[], v: PanelView, measure: (text: string) => number, fs: number, hidden: (layer: LayerData, i: number) => boolean = () => false): LineLabel[] {
  const runs = layers.flatMap((l, li) => (l.lineSeries && !l.spec.context ? runsOf(l, li, v, (i) => hidden(l, i)) : []));
  if (!runs.length) return [];
  const { rect: r, map } = v;
  const h = fs * LABEL_SIZE;
  // the lines' points by the square they are in
  const size = 16;
  const wide = Math.ceil(r.w / size) + 2;
  const squares = new Map<number, number[]>();
  runs.forEach((run, n) => {
    for (let k = 0; k < run.xy.length; k += 2) {
      const at = (Math.floor(run.xy[k + 1] / size) + 1) * wide + Math.floor(run.xy[k] / size) + 1;
      const list = squares.get(at);
      if (list) list.push(run.xy[k], run.xy[k + 1], n, k / 2);
      else squares.set(at, [run.xy[k], run.xy[k + 1], n, k / 2]);
    }
  });
  const crossed = (b: Turned, n: number, from: number, to: number): boolean => {
    const c = Math.cos(b.angle);
    const s = Math.sin(b.angle);
    const reach = Math.hypot(b.w, b.h) / 2;
    for (let j = Math.floor((b.y - reach) / size); j <= (b.y + reach) / size; j++) {
      for (let i = Math.max(-1, Math.floor((b.x - reach) / size)); i <= Math.min(wide - 2, (b.x + reach) / size); i++) {
        const list = squares.get((j + 1) * wide + i + 1);
        if (!list) continue;
        for (let k = 0; k < list.length; k += 4) {
          if (list[k + 2] === n && list[k + 3] >= from && list[k + 3] <= to) continue; // (under it: its own)
          const dx = list[k] - b.x;
          const dy = list[k + 1] - b.y;
          if (Math.abs(dx * c + dy * s) < b.w / 2 && Math.abs(-dx * s + dy * c) < b.h / 2) return true;
        }
      }
    }
    return false;
  };
  const widths = new Map<string, number>();
  const placed: Turned[] = [];
  const out: LineLabel[] = [];
  const order = runs.map((_, n) => n).sort((a, b) => runs[b].xy.length - runs[a].xy.length);
  for (const n of order) {
    const { xy, layer: li, level, first } = runs[n];
    const count = xy.length / 2;
    const layer = layers[li];
    const text = layer.spec.line_labels!.names[level];
    let w = widths.get(text);
    if (w === undefined) widths.set(text, (w = measure(text) + 2 * LABEL_PAD));
    const half = Math.ceil(w / 2 / STEP);
    if (count < 2 * half + 2 * STUB) continue; // too short to carry its value and still be seen
    const found: (Turned & { k: number; cost: number })[] = [];
    for (let k = STUB; k + 2 * half < count - STUB; k++) {
      const [ax, ay, mx, my, bx, by] = [xy[2 * k], xy[2 * k + 1], xy[2 * (k + half)], xy[2 * (k + half) + 1], xy[2 * (k + 2 * half)], xy[2 * (k + 2 * half) + 1]];
      const bend = (2 * half * STEP) / Math.max(Math.hypot(bx - ax, by - ay), 1) - 1;
      if (bend > BEND) continue;
      const angle = upright(Math.atan2(by - ay, bx - ax));
      const x = (ax + bx + 2 * mx) / 4;
      const y = (ay + by + 2 * my) / 4;
      const c = Math.abs(Math.cos(angle));
      const s = Math.abs(Math.sin(angle));
      const ex = (w * c + h * s) / 2;
      const ey = (w * s + h * c) / 2;
      const edge = Math.min(x - ex, r.w - x - ex, y - ey, r.h - y - ey);
      if (edge < 2) continue;
      found.push({ x, y, angle, w, h, k, cost: 25 * bend + angle * angle + 4 / (edge + 4) });
    }
    found.sort((a, b) => a.cost - b.cost);
    const most = Math.max(1, Math.round((count * STEP) / LABEL_EVERY));
    const mine: number[] = [];
    const col = layer.set.colors.subarray(first * 4, first * 4 + 4);
    for (const b of found) {
      if (mine.length >= most) break;
      if (mine.some((k) => Math.abs(k - b.k) * STEP < LABEL_EVERY * 0.6)) continue;
      if (placed.some((o) => overlap(o, b)) || crossed(b, n, b.k - 1, b.k + 2 * half + 1)) continue;
      mine.push(b.k);
      placed.push(b);
      out.push({
        panel: v.panel, layer: li, text, w, h,
        x: (b.x + r.x - map.ox) / map.sx, y: (b.y + r.y - map.oy) / map.sy,
        dx: Math.cos(b.angle) / map.sx, dy: Math.sin(b.angle) / map.sy,
        color: `rgb(${col[0]},${col[1]},${col[2]})`, alpha: (col[3] / 255) * layer.spec.opacity,
      });
    }
  }
  return out;
}

/** A panel's segments less what is under a value: `boxes` with their middles in px from the
 * set's own origin (`sx`, `sy`: px per unit). As instances, in order. */
export function lineGaps(set: InstanceSet, start: number, count: number, sx: number, sy: number, boxes: Turned[]): { coords: Float32Array; colors: Uint8Array; count: number } {
  const turned = boxes.map((b) => ({ ...b, c: Math.cos(b.angle), s: Math.sin(b.angle), reach: Math.hypot(b.w, b.h) / 2 }));
  const c = set.coords;
  // (most segments are under none: copied as they are)
  let coords = new Float32Array((count + 64) * 4);
  let colors = new Uint8Array((count + 64) * 4);
  let n = 0;
  const add = (i: number, x0: number, y0: number, x1: number, y1: number): void => {
    if ((n + 1) * 4 > coords.length) {
      const [more, paint] = [new Float32Array(coords.length * 2), new Uint8Array(colors.length * 2)];
      more.set(coords);
      paint.set(colors);
      [coords, colors] = [more, paint];
    }
    const k = n++ * 4;
    coords[k] = x0;
    coords[k + 1] = y0;
    coords[k + 2] = x1;
    coords[k + 3] = y1;
    for (let d = 0; d < 4; d++) colors[k + d] = set.colors[i * 4 + d];
  };
  for (let i = start; i < start + count; i++) {
    const ax = c[i * 4];
    const ay = c[i * 4 + 1];
    const bx = c[i * 4 + 2];
    const by = c[i * 4 + 3];
    const px = ax * sx;
    const py = ay * sy;
    const qx = bx * sx;
    const qy = by * sy;
    let kept: [number, number][] | null = null; // (null: whole)
    for (const b of turned) {
      if ((px < b.x - b.reach && qx < b.x - b.reach) || (px > b.x + b.reach && qx > b.x + b.reach) || (py < b.y - b.reach && qy < b.y - b.reach) || (py > b.y + b.reach && qy > b.y + b.reach)) continue;
      const along = (x: number, y: number): number => (x - b.x) * b.c + (y - b.y) * b.s;
      const across = (x: number, y: number): number => -(x - b.x) * b.s + (y - b.y) * b.c;
      const [t0, t1] = inside(along(px, py), across(px, py), along(qx, qy), across(qx, qy), -b.w / 2, -b.h / 2, b.w / 2, b.h / 2);
      if (!(t0 < t1)) continue;
      const left: [number, number][] = [];
      for (const [u, w] of kept ?? [[0, 1]]) {
        if (u < Math.min(w, t0)) left.push([u, Math.min(w, t0)]);
        if (w > Math.max(u, t1)) left.push([Math.max(u, t1), w]);
      }
      kept = left;
    }
    if (!kept) add(i, ax, ay, bx, by);
    else for (const [u, w] of kept) add(i, ax + u * (bx - ax), ay + u * (by - ay), ax + w * (bx - ax), ay + w * (by - ay));
  }
  return { coords: coords.slice(0, n * 4), colors: colors.slice(0, n * 4), count: n };
}

/** A text label placed by `repel`: its text's left and middle, and (moved away from its
 * point) the line back to it. */
export interface Placed {
  index: number;
  x: number;
  y: number;
  /** The point, when the label is a step away from it (a leader line goes back). */
  leader: { x: number; y: number } | null;
}

/** Where each label goes, keeping clear of the others and of the points labelled: the
 * first spot of several around its point (right, left, above, below, the corners, then
 * farther out, a label's height a step) where it covers no label placed before it, inside
 * the panel; none: left out (zooming in makes room). `d`: the distance from the point (px);
 * `h`: a label's height. */
export function repel(points: { index: number; x: number; y: number; w: number }[], h: number, r: Rect, d: number): Placed[] {
  const boxes = new Grid(32);
  for (const p of points) boxes.add(p.x - 2, p.y - 2, 4, 4);
  const out: Placed[] = [];
  for (const p of points) {
    for (const [ring, k] of SPOTS) {
      const far = d + ring * 1.2 * h;
      const [dx, dy] = k;
      // the text's box: beside the point, centred above or below it, or at a corner
      const left = dx > 0 ? p.x + far : dx < 0 ? p.x - far - p.w : p.x - p.w / 2;
      const top = dy > 0 ? p.y + far : dy < 0 ? p.y - far - h : p.y - h / 2;
      if (left < r.x || left + p.w > r.x + r.w || top < r.y || top + h > r.y + r.h) continue;
      if (boxes.hits(left, top, p.w, h)) continue;
      boxes.add(left, top, p.w, h);
      out.push({ index: p.index, x: left, y: top + h / 2, leader: ring > 0 ? { x: p.x, y: p.y } : null });
      break;
    }
  }
  return out;
}

/** The spots tried around a point, in order: [ring, [dx, dy]]; ring k at d + 1.2 k label
 * heights. */
const DIRS: [number, number][] = [[1, 0], [-1, 0], [0, -1], [0, 1], [1, -1], [-1, -1], [1, 1], [-1, 1]];
const SPOTS: [number, [number, number]][] = [0, 1, 2].flatMap((ring) => DIRS.map((k): [number, [number, number]] => [ring, k]));

/** Boxes in buckets of a square grid, to find those a box overlaps quickly. */
class Grid {
  private cells = new Map<string, [number, number, number, number][]>();
  constructor(private size: number) {}
  private keys(x: number, y: number, w: number, h: number): string[] {
    const out: string[] = [];
    for (let i = Math.floor(x / this.size); i <= Math.floor((x + w) / this.size); i++) for (let j = Math.floor(y / this.size); j <= Math.floor((y + h) / this.size); j++) out.push(`${i},${j}`);
    return out;
  }
  add(x: number, y: number, w: number, h: number): void {
    for (const k of this.keys(x, y, w, h)) {
      const list = this.cells.get(k);
      if (list) list.push([x, y, w, h]);
      else this.cells.set(k, [[x, y, w, h]]);
    }
  }
  hits(x: number, y: number, w: number, h: number): boolean {
    for (const k of this.keys(x, y, w, h)) for (const [bx, by, bw, bh] of this.cells.get(k) ?? []) if (x < bx + bw && bx < x + w && y < by + bh && by < y + h) return true;
    return false;
  }
}
