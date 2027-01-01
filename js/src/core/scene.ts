// The spec's data as the renderers want it: per layer, float32 instances relative to each
// panel's base (its initial domain's low end, so float32 keeps precision for times), RGBA
// bytes, and the panel ranges. Also finding the instance nearest the pointer (hover).

import { type InstanceSet, KIND_CAPSULE, KIND_POINT, KIND_RECT, KIND_TRAP } from "./renderers/renderer";
import type { BufferRef, DataSource, MarkLayerSpec, TextLayerSpec, TilesRef, TrellisSpec } from "./types";
import { isMark } from "./types";

export interface LayerData {
  spec: MarkLayerSpec;
  /** Index of the layer in spec.layers. */
  index: number;
  /** x0, y0, x1, y1 per instance, relative to the axis origins (float64). */
  coords: Float64Array;
  starts: Uint32Array;
  set: InstanceSet;
  codes: Uint16Array | null;
  /** Per instance, a number colour's value (null: none). */
  values: Float64Array | Float32Array | null;
  /** Areas: the base at each end of an instance (axis units, relative to the origin). */
  base: Float64Array | null;
  /** Each instance's link key, or null: the layer is not linked. */
  link: Uint32Array | null;
  /** Each instance's group in its family (spec.family), or null. */
  groups: Uint32Array | null;
  /** Each instance's row in spec.tips, or null. */
  tipRows: Uint32Array | null;
  kind: number;
  /** Half the line width or point size (px); 0 for bars. */
  halfWidth: number;
  /** Points of a size column, or a width column's segments: each one's radius, or half its
   * width (px). Null: halfWidth. */
  radii: Float32Array | null;
  /** A dashed line: its patterns (line widths) and each segment's (null: the first). */
  dash: { patterns: number[][]; codes: Uint8Array | null } | null;
  /** A line labelled at its ends: each instance's series. */
  endSeries: Uint16Array | null;
  /** Values written on the lines: each instance's level. */
  lineSeries?: Uint16Array | null;
  /** Drawn in the theme's text colour: the one it has now ("": none yet). */
  ink?: string;
}

/** A text layer: its labels decoded, at points (axis units, relative to the origins). */
export interface TextData {
  spec: TextLayerSpec;
  coords: Float64Array;
  starts: Uint32Array;
  labels: string[];
  colors: Uint8Array | null;
}

export interface Scene {
  spec: TrellisSpec;
  layers: LayerData[];
  texts: TextData[];
  /** Each panel's base: its initial domain's low end on x and y. */
  baseX: Float64Array;
  baseY: Float64Array;
}

let nextVersion = 1;

export function bufferIds(spec: TrellisSpec): string[] {
  const ids: string[] = [];
  for (const l of spec.layers) {
    if (l.type === "text") {
      ids.push(l.coords.id, l.starts.id, l.labels.id, l.offsets.id);
      if (l.colors) ids.push(l.colors.id);
    }
    if (!isMark(l)) continue;
    if ("x" in l.coords) ids.push(l.coords.x.ends.id, l.coords.x.at.id, l.coords.y.ends.id, l.coords.y.at.id);
    else ids.push(l.coords.id);
    ids.push(l.starts.id);
    if (l.color.rgba) ids.push(l.color.rgba.id);
    if (l.color.codes) ids.push(l.color.codes.id);
    if (l.color.values) ids.push(l.color.values.id);
    if (l.color.alphas) ids.push(l.color.alphas.id);
    if (l.link) ids.push(l.link.id);
    if (l.base) ids.push(l.base.id);
    if (l.groups) ids.push(l.groups.id);
    if (l.tip_rows) ids.push(l.tip_rows.id);
    if (l.marker?.shapes) ids.push(l.marker.shapes.id);
    if (l.marker?.sizes) ids.push(l.marker.sizes.id);
    if (l.dash?.codes) ids.push(l.dash.codes.id);
    if (l.widths) ids.push(l.widths.id);
    if (l.end_labels) ids.push(l.end_labels.series.id);
    if (l.line_labels) ids.push(l.line_labels.series.id);
  }
  return ids;
}

function view(source: DataSource, ref: BufferRef): ArrayBufferView {
  const buf = source.get(ref.id);
  const n = ref.count * ref.components;
  switch (ref.dtype) {
    case "float64":
      return new Float64Array(buf, 0, n);
    case "float32":
      return new Float32Array(buf, 0, n);
    case "uint32":
      return new Uint32Array(buf, 0, n);
    case "int32":
      return new Int32Array(buf, 0, n);
    case "uint16":
      return new Uint16Array(buf, 0, n);
    default:
      return new Uint8Array(buf, 0, n);
  }
}

/** A layer's x0, y0, x1, y1 per instance: as sent, or a grid of tiles put together. */
function corners(source: DataSource, ref: BufferRef | TilesRef): Float64Array {
  if (!("x" in ref)) return view(source, ref) as Float64Array;
  const out = new Float64Array(ref.count * 4);
  for (const [k, side] of [ref.x, ref.y].entries()) {
    const ends = view(source, side.ends) as Float64Array;
    const at = view(source, side.at) as Uint8Array | Uint16Array;
    for (let i = 0; i < ref.count; i++) {
      out[i * 4 + k] = ends[at[i] * 2];
      out[i * 4 + k + 2] = ends[at[i] * 2 + 1];
    }
  }
  return out;
}

/** Layers without a colour (contour lines of values) in the theme's text colour, `ink`, as
 * `rgb` bytes: whether any changed. A new set under a key of its own: what is made from the
 * old one (faded, cut) is made again. */
export function inkLines(scene: Scene, ink: string, rgb: () => [number, number, number]): boolean {
  const plain = scene.layers.filter((l) => !l.spec.color.rgba && !l.spec.color.solid && l.ink !== ink);
  if (!plain.length) return false;
  const [r, g, b] = rgb();
  for (const l of plain) {
    const colors = new Uint8Array(l.set.count * 4);
    for (let i = 0; i < l.set.count; i++) colors.set([r, g, b, 255], i * 4);
    const key = l.ink === undefined ? l.set.key : l.set.key.slice(0, l.set.key.lastIndexOf("|"));
    l.set = { ...l.set, key: `${key}|${ink}`, version: nextVersion++, colors };
    l.ink = ink;
  }
  return true;
}

/** The scene of a spec; `previous`: a scene of the same spec with other layers in detail,
 * whose layers that did not change are kept as they are. */
export function buildScene(spec: TrellisSpec, source: DataSource, previous?: Scene | null): Scene {
  const np = spec.panels.length;
  const baseX = new Float64Array(np);
  const baseY = new Float64Array(np);
  spec.panels.forEach((p, i) => {
    baseX[i] = p.x[0];
    baseY[i] = p.y[0];
  });
  const layers: LayerData[] = [];
  spec.layers.forEach((l, index) => {
    if (!isMark(l)) return;
    const kept = previous?.layers.find((old) => old.index === index && old.spec === l);
    if (kept) {
      layers.push(kept);
      return;
    }
    const coords = corners(source, l.coords);
    const starts = view(source, l.starts) as Uint32Array;
    const n = l.count;
    const f32 = new Float32Array(n * 4);
    for (let p = 0; p < np; p++) {
      // a pinned axis (a rug's): pixels from the panel's edge, not data from its base
      const bx = l.pin === "x" ? 0 : baseX[p];
      const by = l.pin === "y" ? 0 : baseY[p];
      for (let i = starts[p]; i < starts[p + 1]; i++) {
        f32[i * 4] = coords[i * 4] - bx;
        f32[i * 4 + 1] = coords[i * 4 + 1] - by;
        f32[i * 4 + 2] = coords[i * 4 + 2] - bx;
        f32[i * 4 + 3] = coords[i * 4 + 3] - by;
      }
    }
    let colors: Uint8Array;
    if (l.color.rgba) colors = view(source, l.color.rgba) as Uint8Array;
    else {
      colors = new Uint8Array(n * 4);
      const [r, g, b, a] = l.color.solid ?? [76, 86, 106, 255]; // (none: inkLines)
      for (let i = 0; i < n; i++) colors.set([r, g, b, a], i * 4);
    }
    if (l.color.alphas) {
      // an opacity column: each mark's, times its colour's alpha (figure.py, alike)
      const alphas = view(source, l.color.alphas) as Uint8Array;
      if (l.color.rgba) colors = colors.slice();
      for (let i = 0; i < n; i++) colors[i * 4 + 3] = Math.floor((colors[i * 4 + 3] * alphas[i] + 127) / 255);
    }
    let base: Float32Array | undefined;
    const b64 = l.base ? (view(source, l.base) as Float64Array) : null;
    if (b64) {
      base = new Float32Array(n * 2);
      for (let p = 0; p < np; p++) {
        for (let i = starts[p]; i < starts[p + 1]; i++) {
          base[i * 2] = b64[i * 2] - baseY[p];
          base[i * 2 + 1] = b64[i * 2 + 1] - baseY[p];
        }
      }
    }
    let kind = l.type === "bars" || l.type === "rect" ? KIND_RECT : l.type === "area" || l.type === "band" ? KIND_TRAP : KIND_CAPSULE;
    const halfWidth = l.type === "line" ? l.width / 2 : l.type === "points" ? l.size / 2 : 0;
    // points of shapes or sizes: each one's shape code and size factor
    let radii: Float32Array | null = null;
    if (l.type === "points" && l.marker) {
      kind = KIND_POINT;
      const shapes = l.marker.shapes ? (view(source, l.marker.shapes) as Uint8Array) : null;
      const sizes = l.marker.sizes ? (view(source, l.marker.sizes) as Float32Array) : null;
      base = new Float32Array(n * 2);
      for (let i = 0; i < n; i++) {
        base[i * 2] = shapes ? shapes[i] : l.marker.shape;
        base[i * 2 + 1] = sizes ? sizes[i] : 1;
      }
      if (sizes) radii = sizes.map((f) => f * halfWidth);
    }
    // a width column's segments: each one's width a share of the layer's (renderer.ts)
    if (kind === KIND_CAPSULE && l.widths) {
      const widths = view(source, l.widths) as Float32Array;
      base = new Float32Array(n * 2);
      for (let i = 0; i < n; i++) base[i * 2 + 1] = widths[i];
      radii = widths.map((f) => f * halfWidth);
    }
    layers.push({
      spec: l,
      index,
      coords,
      starts,
      // the layer's index too: two layers can draw the same data (a density's fill and line)
      set: { key: `${index}:${l.coords.id}:${l.color.rgba?.id ?? l.color.solid?.join(",")}:${l.color.alphas?.id ?? ""}`, version: nextVersion++, count: n, coords: f32, colors, base },
      codes: l.color.codes ? (view(source, l.color.codes) as Uint16Array) : null,
      values: l.color.values ? (view(source, l.color.values) as Float64Array | Float32Array) : null,
      link: l.link ? (view(source, l.link) as Uint32Array) : null,
      groups: l.groups ? (view(source, l.groups) as Uint32Array) : null,
      tipRows: l.tip_rows ? (view(source, l.tip_rows) as Uint32Array) : null,
      base: b64,
      kind,
      halfWidth,
      radii,
      endSeries: l.end_labels ? (view(source, l.end_labels.series) as Uint16Array) : null,
      lineSeries: l.line_labels ? (view(source, l.line_labels.series) as Uint16Array) : null,
      dash: l.dash ? { patterns: l.dash.patterns, codes: l.dash.codes ? (view(source, l.dash.codes) as Uint8Array) : null } : null,
    });
  });
  const decoder = new TextDecoder();
  const texts: TextData[] = [];
  for (const l of spec.layers) {
    if (l.type !== "text") continue;
    const bytes = view(source, l.labels) as Uint8Array;
    const offsets = view(source, l.offsets) as Uint32Array;
    const labels: string[] = new Array(l.count);
    for (let i = 0; i < l.count; i++) labels[i] = decoder.decode(bytes.subarray(offsets[i], offsets[i + 1]));
    texts.push({
      spec: l,
      coords: view(source, l.coords) as Float64Array,
      starts: view(source, l.starts) as Uint32Array,
      labels,
      colors: l.colors ? (view(source, l.colors) as Uint8Array) : null,
    });
  }
  return { spec, layers, texts, baseX, baseY };
}

/** Maps a panel's data (axis units) to CSS px: screen = o + v * s. */
/** Axis units to CSS px: `px = ox + value * sx`, `py = oy + value * sy` (sx below 0: x
 * reversed; sy above 0: y reversed, high at the bottom). */
export interface PanelMap {
  sx: number;
  ox: number;
  sy: number;
  oy: number;
}

/** Where a layer's instances of panel `p` go on screen in `rect` (its map): data mapped by
 * the panel's scales (from the panel's own origin, `baseX`, `baseY`), and a pinned axis
 * (a rug's) in pixels from the panel's left or bottom edge. */
export function layerMap(scene: Scene, spec: MarkLayerSpec, p: number, map: PanelMap, rect: { x: number; y: number; w: number; h: number }): PanelMap {
  const pin = spec.pin;
  return {
    sx: pin === "x" ? 1 : map.sx,
    ox: pin === "x" ? rect.x : map.ox + scene.baseX[p] * map.sx,
    sy: pin === "y" ? -1 : map.sy,
    oy: pin === "y" ? rect.y + rect.h : map.oy + scene.baseY[p] * map.sy,
  };
}

/** A panel's map from its view (`x`, `y`: the axis units shown) to its rect. */
export function panelMap(r: { x: number; y: number; w: number; h: number }, x: [number, number], y: [number, number], reverseX = false, reverseY = false): PanelMap {
  const sx = (reverseX ? -r.w : r.w) / (x[1] - x[0] || 1);
  const sy = (reverseY ? r.h : -r.h) / (y[1] - y[0] || 1);
  return { sx, ox: (reverseX ? r.x + r.w : r.x) - x[0] * sx, sy, oy: (reverseY ? r.y : r.y + r.h) - y[0] * sy };
}

/** The x units between two px, low to high (either way round: x may be reversed). */
export function xUnits(map: PanelMap, a: number, b: number): [number, number] {
  const p = (a - map.ox) / map.sx;
  const q = (b - map.ox) / map.sx;
  return p <= q ? [p, q] : [q, p];
}

/** The y units between two px, low to high. */
export function yUnits(map: PanelMap, a: number, b: number): [number, number] {
  const p = (a - map.oy) / map.sy;
  const q = (b - map.oy) / map.sy;
  return p <= q ? [p, q] : [q, p];
}

export interface Hit {
  layer: LayerData;
  instance: number;
  /** Distance to the pointer (px; 0 inside a bar). */
  distance: number;
}

/** Within this of a point's or a line's edge (px), the pointer is on it. */
const ON_MARK = 3;

/** Whether nothing shows through an instance. */
const solid = (layer: LayerData, i: number): boolean => (layer.spec.opacity ?? 1) * (layer.set.colors[i * 4 + 3] / 255) >= 0.99;

/** Whether a mark starts or ends at a point's place. */
function shared(a: Hit, point: Hit): boolean {
  const c = a.layer.coords;
  const q = point.layer.coords;
  const at = (k: number): boolean => c[a.instance * 4 + k] === q[point.instance * 4] && c[a.instance * 4 + k + 1] === q[point.instance * 4 + 1];
  return at(0) || at(2);
}

/** The mark at a pixel of a panel, or null: none within `radius` px. A point or a line the
 * pointer is on comes before the bars, tiles, areas and bands it is in, over or under them,
 * unless a solid one covers it; then the topmost of those; then the nearest mark. A point
 * the pointer is in comes before a line passing by. `skip`: marks not shown. */
export function pick(scene: Scene, p: number, map: PanelMap, px: number, py: number, radius: number, skip?: (layer: LayerData, i: number) => boolean): Hit | null {
  let near: Hit | null = null; // of all
  let on: Hit | null = null; // of the points and lines the pointer is on
  let dot: Hit | null = null; // of the points it is in
  let fill: Hit | null = null; // the topmost filled mark it is in
  for (let li = scene.layers.length - 1; li >= 0; li--) {
    const layer = scene.layers[li];
    if (layer.spec.context || layer.spec.pin) continue; // a rug: not hovered
    const c = layer.coords;
    const radii = layer.radii;
    const filled = layer.kind === KIND_RECT || layer.kind === KIND_TRAP;
    let covered = false;
    for (let i = layer.starts[p]; i < layer.starts[p + 1]; i++) {
      const size = radii ? radii[i] : layer.halfWidth;
      const reach = radius + size;
      if (!(reach >= 0)) continue; // a point without a size
      const ax = map.ox + c[i * 4] * map.sx;
      const ay = map.oy + c[i * 4 + 1] * map.sy;
      const bx = map.ox + c[i * 4 + 2] * map.sx;
      const by = map.oy + c[i * 4 + 3] * map.sy;
      let d: number;
      let off = NaN; // from the mark's line, where that is not d
      if (layer.kind === KIND_TRAP && layer.set.base) {
        // inside the area: 0; else the nearer end of its top
        const sb = layer.set.base;
        const zero = map.oy + scene.baseY[p] * map.sy;
        const lo = Math.min(ax, bx);
        const hi = Math.max(ax, bx);
        const t = hi > lo ? (px - ax) / (bx - ax) : 0;
        const top = ay + (by - ay) * t;
        const bottom = zero + (sb[i * 2] + (sb[i * 2 + 1] - sb[i * 2]) * t) * map.sy;
        const inside = px >= lo && px <= hi && py >= Math.min(top, bottom) && py <= Math.max(top, bottom);
        d = inside ? 0 : Math.min(Math.hypot(px - ax, py - ay), Math.hypot(px - bx, py - by));
      } else if (layer.kind === KIND_RECT) {
        const dx = Math.max(Math.min(ax, bx) - px, 0, px - Math.max(ax, bx));
        const dy = Math.max(Math.min(ay, by) - py, 0, py - Math.max(ay, by));
        d = Math.hypot(dx, dy);
      } else if (layer.spec.step) {
        // a step line: its levels, each starting at its point (not its risers)
        if (ax === bx && ay !== by) continue;
        const t = bx !== ax ? Math.max(0, Math.min(1, (px - ax) / (bx - ax))) : 0;
        d = Math.hypot(px - (ax + t * (bx - ax)), py - ay);
      } else {
        // the nearest end of a segment: lines report their points
        const da = Math.hypot(px - ax, py - ay);
        d = layer.spec.type === "line" ? Math.min(da, Math.hypot(px - bx, py - by)) : da;
        const ll = (bx - ax) ** 2 + (by - ay) ** 2;
        if (ll > 0 && d <= reach) {
          const t = Math.max(0, Math.min(1, ((px - ax) * (bx - ax) + (py - ay) * (by - ay)) / ll));
          off = Math.hypot(px - (ax + t * (bx - ax)), py - (ay + t * (by - ay)));
        }
      }
      if (!(d <= reach) || skip?.(layer, i)) continue;
      const hit = { layer, instance: i, distance: d };
      if (!near || d < near.distance) near = hit;
      if (filled) {
        if (d > 0) continue;
        fill ??= hit;
        covered ||= solid(layer, i);
      } else if ((off >= 0 ? off : d) <= size + ON_MARK) {
        if (!on || d < on.distance) on = hit;
        if (layer.spec.type === "points" && d <= Math.min(size, radius) && (!dot || d < dot.distance)) dot = hit;
      }
    }
    if (covered) break; // what is under it doesn't show
  }
  // (a line whose own point it is: the one on top, for the values of all its series)
  if (dot && on && !(on.distance === dot.distance && shared(on, dot))) on = dot;
  return on ?? fill ?? near;
}

/** A hit's data point; ``y0`` (``x0``): a bar's or stacked area's base, its value from it. */
export interface HitPoint {
  x: number;
  y: number;
  y0: number;
  x0?: number;
}

/** Bars along y: categories on y and not on x (as Python decides). */
export function barsAlongY(spec: { x: { kind: string }; y: { kind: string } }): boolean {
  return spec.y.kind === "band" && spec.x.kind !== "band";
}

/** The data point of a hit: for a line, the segment end nearer the pointer. */
export function hitPoint(hit: Hit, map: PanelMap, px: number, py: number, horizontal = false): HitPoint {
  const c = hit.layer.coords;
  const i = hit.instance;
  const type = hit.layer.spec.type;
  if (type === "rect") return { x: (c[i * 4] + c[i * 4 + 2]) / 2, y: (c[i * 4 + 1] + c[i * 4 + 3]) / 2, y0: 0 };
  // a bar along y: its end, and its base on x
  if (type === "bars" && horizontal) return { x: c[i * 4 + 2], x0: c[i * 4], y: (c[i * 4 + 1] + c[i * 4 + 3]) / 2, y0: 0 };
  if (hit.layer.kind === KIND_RECT) return { x: (c[i * 4] + c[i * 4 + 2]) / 2, y: c[i * 4 + 3], y0: c[i * 4 + 1] };
  // y0: an area's base there (its value is y - y0); 0 otherwise
  const base = hit.layer.base;
  if ((type === "line" && !hit.layer.spec.step) || type === "area" || type === "band") {
    const da = Math.hypot(px - (map.ox + c[i * 4] * map.sx), py - (map.oy + c[i * 4 + 1] * map.sy));
    const db = Math.hypot(px - (map.ox + c[i * 4 + 2] * map.sx), py - (map.oy + c[i * 4 + 3] * map.sy));
    if (db < da) return { x: c[i * 4 + 2], y: c[i * 4 + 3], y0: base ? base[i * 2 + 1] : 0 };
  }
  return { x: c[i * 4], y: c[i * 4 + 1], y0: base ? base[i * 2] : 0 };
}

/** The y extent of panel `p`'s own marks (not grey context) where x is in [x0, x1]: a line
 * segment crossing an end counts with its y at that end. `base`: the low or high end is a
 * bar's base, which a fit keeps unpadded. Null: nothing there. */
export function yExtent(scene: Scene, p: number, x0: number, x1: number): { lo: number; hi: number; baseLo: boolean; baseHi: boolean } | null {
  let lo = Infinity;
  let hi = -Infinity;
  let baseLo = false;
  let baseHi = false;
  const add = (y: number, base: boolean): void => {
    if (y < lo || (y === lo && base)) {
      lo = y;
      baseLo = base;
    }
    if (y > hi || (y === hi && base)) {
      hi = y;
      baseHi = base;
    }
  };
  for (const layer of scene.layers) {
    if (layer.spec.context || layer.spec.pin) continue; // a rug: its ticks are not data's
    const c = layer.coords;
    const rect = layer.kind === KIND_RECT;
    for (let i = layer.starts[p]; i < layer.starts[p + 1]; i++) {
      let ax = c[i * 4];
      let ay = c[i * 4 + 1];
      let bx = c[i * 4 + 2];
      let by = c[i * 4 + 3];
      if (Math.max(ax, bx) < x0 || Math.min(ax, bx) > x1) continue;
      if (rect) {
        add(ay, layer.spec.type === "bars"); // a bar's base
        add(by, false);
        continue;
      }
      const base = layer.set.base;
      if (base && layer.kind === KIND_TRAP) {
        // an area's base (relative to the panel's): kept unpadded; a band's lower line: padded
        // (a point's base holds its shape and size, a width column's segment its width)
        const area = layer.spec.type === "area";
        add(base[i * 2] + scene.baseY[p], area);
        add(base[i * 2 + 1] + scene.baseY[p], area);
      }
      if (ax !== bx) {
        // clip the segment to [x0, x1]
        if (ax > bx) [ax, ay, bx, by] = [bx, by, ax, ay];
        const slope = (by - ay) / (bx - ax);
        if (ax < x0) [ax, ay] = [x0, ay + (x0 - ax) * slope];
        if (bx > x1) [bx, by] = [x1, by - (bx - x1) * slope];
      }
      add(ay, false);
      add(by, false);
    }
  }
  return lo <= hi && Number.isFinite(lo) && Number.isFinite(hi) ? { lo, hi, baseLo, baseHi } : null;
}
