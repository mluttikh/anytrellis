// A selection: a brush, an interval on x, on y or on both, in axis units (the spec's,
// relative to the axis origins). Without a panel it holds in every panel alike, as one
// predicate on the data (Vega-Lite's interval selection, resolved globally): the same
// range compared across panels. In one panel (what a brush drawn on a linked plot is), it
// selects there, and link keys (Trellis(link=)) grow it to every mark sharing a key with a
// selected one, in all panels: brush some countries in 1955 and follow them in every year.
//
// A mark meets the brush: a point inside it; a line segment with either end inside; a bar
// or rect overlapping it (an area: like a line; a band: overlapping it). Grey context layers
// are never selected.
// A summary mark drawn as several layers (a box: body, lines, outliers) selects a box
// whole: what meets its body or its lines.
// Clicking legend entries selects their colours: the marks of those colours (and, with a
// range too, only those meeting it); marks coloured by another column, or by none, fade.
// Dragging on a number colour's legend (or clicking a stepped one's bin) selects a range of
// its values, the same way.
// A lasso is a polygon (its x and y: its bounding box) and selects as a brush does, a point
// inside it by the even-odd rule, a bar or rect it overlaps. A click selects the marks within
// `near` of the point clicked (each in its panel), as a brush that small would.
// selection.py (and figure.py) select the same marks.

import { KIND_RECT } from "./renderers/renderer";
import type { LayerData, Scene } from "./scene";
import type { LegendSpec } from "./types";

export type Range = [number, number];

export interface Brush {
  x: Range | null;
  y: Range | null;
  /** The panel it selects in (index in spec.panels), or null/absent: every panel. */
  panel?: number | null;
  /** Only marks of these colours: levels of the category legend `index` (spec.legends),
   * or, of a number legend, values in `range`. */
  legend?: LegendChoice | null;
  /** A lasso: its corners (axis units), in order; x and y are their bounding box. */
  lasso?: [number, number][] | null;
  /** Marks clicked: the points, each [x, y, panel or null: every panel] (axis units), in
   * place of x and y. */
  at?: [number, number, number | null][] | null;
  /** How far from a point clicked a mark may be, on x and on y (axis units). */
  near?: [number, number] | null;
  /** The brushes of other panels, the one made first at the front, when they are combined
   * (Trellis(combine="all")): what is selected is in all of them. The legend's colours narrow
   * each. */
  and?: Brush[];
}

/** A range of a number legend's values; an end null: no end (past the scale's limits; JSON
 * has no infinity). */
export type LegendRange = [number | null, number | null];

export interface LegendChoice {
  index: number;
  levels: number[];
  range?: LegendRange | null;
}

/** A legend's range as numbers, low to high: an end null is infinite (selection.py:
 * legend_range). */
export function legendRange(r: LegendRange): Range {
  return sorted([r[0] ?? -Infinity, r[1] ?? Infinity]);
}

/** Whether a legend's range stops short of its high end: an edge between two steps of a
 * stepped scale, whose values have the colour of the step above (selection.py:
 * ends_before). */
export function endsBefore(lg: LegendSpec | undefined, r: LegendRange): boolean {
  const [lo, hi] = legendRange(r);
  return lo < hi && !!lg?.breaks?.slice(1, -1).includes(hi);
}

/** The range of values bin `bin` of a stepped legend stands for: an end bin of a scale
 * with limits, also those beyond. */
export function binRange(lg: LegendSpec, bin: number): LegendRange {
  const breaks = lg.breaks!;
  const last = breaks.length - 2;
  return [bin === 0 && lg.open?.[0] ? null : breaks[bin], bin === last && lg.open?.[1] ? null : breaks[bin + 1]];
}

/** The range after a click on a bin, `have` chosen before: the bin's (again: none), or with
 * `add` the range widened to it. */
export function toggleBin(have: LegendRange | null, lg: LegendSpec, bin: number, add: boolean): LegendRange | null {
  const range = binRange(lg, bin);
  if (!have) return range;
  const [a, b] = legendRange(have);
  const [c, d] = legendRange(range);
  const end = (v: number): number | null => (Number.isFinite(v) ? v : null);
  if (add) return [end(Math.min(a, c)), end(Math.max(b, d))];
  return a === c && b === d ? null : range;
}

/** Whether a legend choice chooses anything: entries, or a range. */
export function chooses(legend: LegendChoice | null | undefined): boolean {
  return !!legend && (legend.levels.length > 0 || !!legend.range);
}

/** A brush that selects something: a range, a lasso, marks clicked, or legend entries. */
export function selects(brush: Brush | null): boolean {
  return !!brush && (!!brush.x || !!brush.y || !!brush.at?.length || chooses(brush.legend));
}

/** Whether a brush selects somewhere: a range, a lasso or marks clicked (not colours only). */
function located(brush: Brush): boolean {
  return !!brush.x || !!brush.y || !!brush.at?.length;
}

/** The brushes combined in one (the one made last at the end), or itself alone; each with
 * the legend's colours chosen (selection.py: brush_parts). */
export function brushParts(brush: Brush | null): Brush[] {
  if (!brush) return [];
  const { and, ...last } = brush;
  if (!and?.length) return [last];
  return [...and, last].filter(located).map((p) => ({ ...p, legend: brush.legend ?? null }));
}

/** The panel a brush was made in (marks clicked: theirs), or null: every panel. */
export function brushPanel(brush: Brush): number | null {
  if (!brush.at?.length) return brush.panel ?? null;
  return brush.at.every((p) => p[2] === brush.at![0][2]) ? brush.at[0][2] : null;
}

/** `brush` with `part` in place of what it selects in `panel` (null: nothing there now); the
 * other panels' stay (selection.py: with_part). */
export function withPart(brush: Brush | null, part: Brush | null, panel: number | null): Brush | null {
  const kept = brushParts(brush)
    .filter((p) => located(p) && brushPanel(p) !== panel)
    .map(({ legend: _, ...p }) => p);
  const legend = (part ?? brush)?.legend ?? null;
  if (!part || !located(part)) {
    const last = kept.pop();
    if (!last) return legend ? { x: null, y: null, panel: null, legend } : null;
    part = { ...last, legend };
  }
  return kept.length ? { ...part, and: kept } : part;
}

/** `brush` with these legend entries chosen (null: none): where it selects stays. */
export function withLegend(brush: Brush | null, legend: LegendChoice | null): Brush {
  return { ...(brush ?? { x: null, y: null, panel: null }), legend };
}

/** Whether a point is inside a polygon, by the even-odd rule: a ray to the right crosses an
 * edge when its ends lie either side of the point's y (one at or under it, the other over
 * it) and it meets the edge right of the point (selection.py: in_polygon). */
export function inPolygon(x: number, y: number, poly: [number, number][]): boolean {
  let inside = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const [xi, yi] = poly[i];
    const [xj, yj] = poly[j];
    if (yi === yj) continue;
    if (yi > y !== yj > y && x < ((y - yi) * (xj - xi)) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
}

/** Whether a box (x0 <= x1, y0 <= y1) overlaps a polygon: a corner inside it, one of its
 * corners inside the box, or an edge of each crossing (selection.py: boxes_meet_polygon). */
export function boxMeetsPolygon(x0: number, x1: number, y0: number, y1: number, poly: [number, number][]): boolean {
  if (inPolygon(x0, y0, poly) || inPolygon(x0, y1, poly) || inPolygon(x1, y0, poly) || inPolygon(x1, y1, poly)) return true;
  for (const [vx, vy] of poly) if (vx >= x0 && vx <= x1 && vy >= y0 && vy <= y1) return true;
  const sides: [number, number, number, number][] = [[x0, y0, x1, y0], [x1, y0, x1, y1], [x1, y1, x0, y1], [x0, y1, x0, y0]];
  const side = (ox: number, oy: number, ux: number, uy: number, vx: number, vy: number): number => Math.sign((ux - ox) * (vy - oy) - (uy - oy) * (vx - ox));
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const [px, py] = poly[j];
    const [qx, qy] = poly[i];
    for (const [ax, ay, bx, by] of sides) {
      if (side(px, py, qx, qy, ax, ay) * side(px, py, qx, qy, bx, by) < 0 && side(ax, ay, bx, by, px, py) * side(ax, ay, bx, by, qx, qy) < 0) return true;
    }
  }
  return false;
}

/** A path with fewer corners (Ramer-Douglas-Peucker): each left out within `tol` (px) of
 * the line between the corners kept either side of it. */
export function simplify(path: [number, number][], tol: number): [number, number][] {
  if (path.length < 3) return path;
  const keep = new Uint8Array(path.length);
  keep[0] = keep[path.length - 1] = 1;
  const stack: [number, number][] = [[0, path.length - 1]];
  while (stack.length) {
    const [a, b] = stack.pop()!;
    const [ax, ay] = path[a];
    const [bx, by] = path[b];
    const len = Math.hypot(bx - ax, by - ay);
    let far = -1;
    let at = -1;
    for (let i = a + 1; i < b; i++) {
      const [px, py] = path[i];
      const d = len > 0 ? Math.abs((bx - ax) * (ay - py) - (ax - px) * (by - ay)) / len : Math.hypot(px - ax, py - ay);
      if (d > far) [far, at] = [d, i];
    }
    if (at >= 0 && far > tol) {
      keep[at] = 1;
      stack.push([a, at], [at, b]);
    }
  }
  return path.filter((_, i) => keep[i]);
}

/** Where a brush selects: its ranges in its panel (and its lasso), or a box round each point
 * clicked, in the point's panel. */
interface Region {
  x0: number;
  x1: number;
  y0: number;
  y1: number;
  panel: number | null;
  lasso: [number, number][] | null;
}

function regionsOf(brush: Brush): Region[] {
  if (brush.at?.length) {
    const [nx, ny] = (brush.near ?? [0, 0]).map(Math.abs);
    return brush.at.map(([x, y, panel]) => ({ x0: x - nx, x1: x + nx, y0: y - ny, y1: y + ny, panel: panel ?? null, lasso: null }));
  }
  const [x0, x1] = brush.x ? sorted(brush.x) : [-Infinity, Infinity];
  const [y0, y1] = brush.y ? sorted(brush.y) : [-Infinity, Infinity];
  return [{ x0, x1, y0, y1, panel: brush.panel ?? null, lasso: brush.lasso && brush.lasso.length >= 3 ? brush.lasso : null }];
}

/** The legend entries chosen after a click on entry `level` of legend `index`: alone (again:
 * none), or with `add` (Shift, Cmd or Ctrl) added to or taken from those chosen. */
export function toggleLegend(current: Brush["legend"], index: number, level: number, add: boolean): Brush["legend"] {
  const chosen = current?.index === index ? current.levels : [];
  let levels: number[];
  if (add) levels = chosen.includes(level) ? chosen.filter((l) => l !== level) : [...chosen, level].sort((a, b) => a - b);
  else levels = chosen.length === 1 && chosen[0] === level ? [] : [level];
  return levels.length ? { index, levels } : null;
}

export interface Selection {
  /** Per layer of the scene: 1 where the instance is selected (null: a context layer). */
  masks: (Uint8Array | null)[];
  selected: number;
  total: number;
  /** Of several brushes combined: how many link keys are in all. */
  keys?: number;
}

/** The marks a brush selects, grown by link keys; of several combined, those in all. */
export function select(scene: Scene, brush: Brush): Selection {
  const parts = brushParts(brush);
  const all = parts.map((p) => selectOne(scene, p)).reduce(inBoth);
  if (parts.length > 1) {
    const keys = new Set<number>();
    scene.layers.forEach((layer, li) => {
      const mask = all.masks[li];
      if (mask && layer.link) for (let i = 0; i < mask.length; i++) if (mask[i]) keys.add(layer.link[i]);
    });
    all.keys = keys.size;
  }
  return all;
}

function selectOne(scene: Scene, brush: Brush): Selection {
  const regions = regionsOf(brush);
  const clicked = !!brush.at?.length;
  const legend = chooses(brush.legend) ? brush.legend! : null;
  const chosen = new Uint8Array(65536);
  for (const l of legend?.levels ?? []) chosen[l] = 1;
  const [v0, v1] = legend?.range ? legendRange(legend.range) : [-Infinity, Infinity];
  const short = !!legend?.range && endsBefore(scene.spec.legends[legend.index], legend.range);
  const masks: (Uint8Array | null)[] = [];
  const keys = new Set<number>();
  let linked = false;
  for (const layer of scene.layers) {
    if (layer.spec.context) {
      masks.push(null);
      continue;
    }
    const c = layer.coords;
    const n = layer.set.count;
    const mask = new Uint8Array(n);
    const rect = layer.kind === KIND_RECT;
    const band = layer.spec.type === "band" ? layer.base : null;
    const pin = layer.spec.pin; // a rug: its data axis only (by a lasso's extent), not clicked
    // legend entries chosen: only the marks of their colours, or (a number colour's range)
    // of the values in it; none in another legend's colours
    const mine = !!legend && layer.spec.color.legend === legend.index;
    const codes = mine && legend!.levels.length ? layer.codes : null;
    const values = mine && legend!.range ? layer.values : null;
    // values rounded to 32 bits: the range's ends too, so a value at an end stays in it
    const at = values instanceof Float32Array ? Math.fround : (v: number): number => v;
    const [low, high] = [at(v0), at(v1)];
    for (const { x0, x1, y0, y1, panel: p, lasso } of regions) {
      const from = p === null ? 0 : (layer.starts[p] ?? 0);
      const to = (legend && !codes && !values) || (pin && clicked) ? from : p === null ? n : (layer.starts[p + 1] ?? 0);
      const inside = (x: number, y: number): boolean => x >= x0 && x <= x1 && y >= y0 && y <= y1 && (!lasso || inPolygon(x, y, lasso));
      for (let i = from; i < to; i++) {
        if (mask[i]) continue;
        if (codes && !chosen[codes[i]]) continue;
        if (values && !(values[i] >= low && (short ? values[i] < high : values[i] <= high))) continue;
        const ax = c[i * 4];
        const ay = c[i * 4 + 1];
        const bx = c[i * 4 + 2];
        const by = c[i * 4 + 3];
        let hit: boolean;
        if (pin) {
          hit = pin === "y" ? ax >= x0 && ax <= x1 : ay >= y0 && ay <= y1;
        } else if (band || rect) {
          // a bar or rect overlapping it; a piece of band, from its lower line to its upper
          const lo = band ? Math.min(ay, by, band[i * 2], band[i * 2 + 1]) : Math.min(ay, by);
          const hi = band ? Math.max(ay, by, band[i * 2], band[i * 2 + 1]) : Math.max(ay, by);
          const l = Math.min(ax, bx);
          const r = Math.max(ax, bx);
          hit = r >= x0 && l <= x1 && hi >= y0 && lo <= y1 && (!lasso || boxMeetsPolygon(l, r, lo, hi, lasso));
        } else hit = inside(ax, ay) || inside(bx, by);
        if (hit) mask[i] = 1;
      }
    }
    if (layer.link) {
      linked = true;
      for (let i = 0; i < n; i++) if (mask[i]) keys.add(layer.link[i]);
    }
    masks.push(mask);
  }
  if (linked && keys.size) {
    scene.layers.forEach((layer, li) => {
      const mask = masks[li];
      if (!mask || !layer.link) return;
      for (let i = 0; i < mask.length; i++) if (keys.has(layer.link[i])) mask[i] = 1;
    });
  }
  // a summary's parts (a box's body and lines): a group selected in one, in all of them
  const families = new Map<number, Set<number>>();
  scene.layers.forEach((layer, li) => {
    const mask = masks[li];
    const f = layer.spec.family;
    if (!mask || f === null || f === undefined || !layer.groups) return;
    const set = families.get(f) ?? new Set<number>();
    for (let i = 0; i < mask.length; i++) if (mask[i]) set.add(layer.groups[i]);
    families.set(f, set);
  });
  scene.layers.forEach((layer, li) => {
    const mask = masks[li];
    const f = layer.spec.family;
    const set = f === null || f === undefined ? undefined : families.get(f);
    if (!mask || !set?.size || !layer.groups) return;
    for (let i = 0; i < mask.length; i++) if (set.has(layer.groups[i])) mask[i] = 1;
  });
  let selected = 0;
  let total = 0;
  for (const m of masks) {
    if (!m) continue;
    total += m.length;
    for (let i = 0; i < m.length; i++) selected += m[i];
  }
  return { masks, selected, total };
}

/** Colours for drawing a selection: everything faded, and the selected marks again on top
 * (the others transparent there). */
export function selectionColors(layer: LayerData, mask: Uint8Array, dim: Uint8Array | null): { dim: Uint8Array; hi: Uint8Array } {
  const src = layer.set.colors;
  const n = layer.set.count;
  let faded = dim;
  if (!faded) {
    faded = new Uint8Array(n * 4);
    for (let i = 0; i < n; i++) {
      faded[i * 4] = src[i * 4];
      faded[i * 4 + 1] = src[i * 4 + 1];
      faded[i * 4 + 2] = src[i * 4 + 2];
      faded[i * 4 + 3] = Math.round(src[i * 4 + 3] * FADED);
    }
  }
  const hi = new Uint8Array(n * 4);
  for (let i = 0; i < n; i++) {
    if (!mask[i]) continue;
    hi[i * 4] = src[i * 4];
    hi[i * 4 + 1] = src[i * 4 + 1];
    hi[i * 4 + 2] = src[i * 4 + 2];
    hi[i * 4 + 3] = src[i * 4 + 3];
  }
  return { dim: faded, hi };
}

/** What another plot's selection highlights here (a linked plot): per layer of the spec,
 * a mask of its instances, the selected share of each bar (filled from its base), or null:
 * drawn as it is. */
export interface Highlight {
  /** Per spec layer; `of`: the id of the coords it is for (a layer in detail). */
  layers: (({ mask: Uint8Array } | { fraction: Float32Array }) & { of?: string | null } | null)[];
}

/** A highlight as a selection of the scene's layers, or null when it fits none of them (a
 * spec that changed since: Python sends the new one). A bar's share: selected if above 0. */
export function highlighted(scene: Scene | null, h: Highlight): { selection: Selection; fractions: (Float32Array | null)[] } | null {
  if (!scene) return null;
  const masks: (Uint8Array | null)[] = [];
  const fractions: (Float32Array | null)[] = [];
  let selected = 0;
  let total = 0;
  let any = false;
  scene.layers.forEach((layer) => {
    const given = h.layers[layer.index];
    const entry = given && (!given.of || given.of === layer.spec.coords.id) ? given : null;
    const n = layer.set.count;
    let mask: Uint8Array | null = null;
    let fraction: Float32Array | null = null;
    if (entry && "mask" in entry && entry.mask.length === n) mask = entry.mask;
    else if (entry && "fraction" in entry && entry.fraction.length === n) {
      fraction = entry.fraction;
      mask = new Uint8Array(n);
      for (let i = 0; i < n; i++) mask[i] = fraction[i] > 0 ? 1 : 0;
    }
    if (mask && !layer.spec.context) {
      any = true;
      total += n;
      for (let i = 0; i < n; i++) selected += mask[i];
    } else mask = null;
    masks.push(mask);
    fractions.push(mask ? fraction : null);
  });
  return any ? { selection: { masks, selected, total }, fractions } : null;
}

/** The marks in two selections of the same scene (a layer without one: the other's). */
export function inBoth(a: Selection, b: Selection): Selection {
  let selected = 0;
  let total = 0;
  const masks = a.masks.map((m, i) => {
    const other = b.masks[i];
    const mask = m && other ? m.map((v, k) => v & other[k]) : (m ?? other);
    if (mask) {
      total += mask.length;
      for (let k = 0; k < mask.length; k++) selected += mask[k];
    }
    return mask;
  });
  return { masks, selected, total };
}

/** Bars filled to a share of their height: each from its base (y0) up. */
export function filled(coords: Float32Array, fraction: Float32Array): Float32Array {
  const out = new Float32Array(coords);
  for (let i = 0; i < fraction.length; i++) {
    const y0 = coords[i * 4 + 1];
    out[i * 4 + 3] = y0 + Math.min(1, Math.max(0, fraction[i])) * (coords[i * 4 + 3] - y0);
  }
  return out;
}

/** How much of its opacity an unselected mark keeps. */
export const FADED = 0.15;

function sorted(r: Range): Range {
  return r[0] <= r[1] ? r : [r[1], r[0]];
}
