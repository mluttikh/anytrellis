// Shape, size and dash (Python: channels.py). Points of a shape column are drawn as their
// shape (KIND_POINT: the shaders' distance functions, here as paths for Canvas 2D and the
// legend); a dashed line's segments are cut into dashes, each a capsule, from its pixel
// lengths (so every renderer draws them, and the export alike).

import type { InstanceSet } from "./renderers/renderer";

/** The shapes by code: circle, square, triangle, diamond, plus, cross, triangle-down. */
export const SHAPES = ["circle", "square", "triangle", "diamond", "plus", "cross", "triangle-down"];

// as the shaders (shaders.ts: sdShape) and figure.py draw them, r a circle's radius
const SQUARE = 0.8;
const TRIANGLE = 1.25;
const ARM = 1.05;
const BAR = 0.33;

/** The corners of a shape (not the circle) around x, y, in CSS px. */
export function shapeCorners(code: number, x: number, y: number, r: number): [number, number][] {
  const s = SQUARE * r;
  if (code === 1) return [[x - s, y - s], [x + s, y - s], [x + s, y + s], [x - s, y + s]];
  if (code === 2 || code === 6) {
    const R = TRIANGLE * r;
    const f = code === 2 ? 1 : -1;
    return [[x, y - f * R], [x + R * 0.8660254, y + (f * R) / 2], [x - R * 0.8660254, y + (f * R) / 2]];
  }
  if (code === 3) {
    const d = s * Math.SQRT2;
    return [[x, y - d], [x + d, y], [x, y + d], [x - d, y]];
  }
  if (code === 4 || code === 5) {
    const a = ARM * r;
    const t = BAR * r;
    const plus: [number, number][] = [[-t, -a], [t, -a], [t, -t], [a, -t], [a, t], [t, t], [t, a], [-t, a], [-t, t], [-a, t], [-a, -t], [-t, -t]];
    const k = code === 5 ? Math.SQRT1_2 : 1;
    const q = code === 5 ? Math.SQRT1_2 : 0;
    return plus.map(([u, v]) => [x + u * k - v * q, y + u * q + v * k]);
  }
  return [];
}

/** A shape's path, added to the context's (filled by the caller). */
export function shapePath(ctx: CanvasRenderingContext2D, code: number, x: number, y: number, r: number): void {
  const corners = shapeCorners(code, x, y, r);
  if (!corners.length) {
    ctx.moveTo(x + r, y);
    ctx.arc(x, y, r, 0, Math.PI * 2);
    ctx.closePath();
    return;
  }
  ctx.moveTo(corners[0][0], corners[0][1]);
  for (let i = 1; i < corners.length; i++) ctx.lineTo(corners[i][0], corners[i][1]);
  ctx.closePath();
}

/** A pattern of dash and gap lengths in line widths, as px of a line `width` wide: the
 * unit is the width (at least 1 px). */
export function dashPx(pattern: number[], width: number): number[] {
  const unit = Math.max(width, 1);
  return pattern.map((v) => v * unit);
}

/** A dash pattern for capsules: each dash's length less its round caps (a dash shorter than
 * them: a dot), its gap the more. */
function capsulePattern(px: number[], width: number): number[] {
  const out = px.slice();
  for (let k = 0; k + 1 < out.length; k += 2) {
    const on = Math.max(0, out[k] - width);
    out[k + 1] += out[k] - on;
    out[k] = on;
  }
  return out;
}

/** The dashes of instances `start` .. `start + count` of a line's set at these scales (px
 * per axis unit): a capsule each, in the set's coordinates, the pattern carried on along
 * each run of joined segments. `codes`: each segment's pattern (null: the first). */
export function dashPieces(
  set: InstanceSet,
  start: number,
  count: number,
  sx: number,
  sy: number,
  codes: Uint8Array | null,
  patterns: number[][],
  width: number,
): { coords: Float32Array; colors: Uint8Array; base: Float32Array | undefined; count: number } {
  const pats = patterns.map((p) => capsulePattern(dashPx(p, width), width));
  const c = set.coords;
  const out: number[] = [];
  const cols: number[] = [];
  const bases: number[] = []; // a width column's: each dash its segment's
  let k = 0;
  let left = 0;
  let prevX = NaN;
  let prevY = NaN;
  let prevCode = -1;
  const emit = (i: number, x0: number, y0: number, x1: number, y1: number): void => {
    out.push(x0, y0, x1, y1);
    cols.push(set.colors[i * 4], set.colors[i * 4 + 1], set.colors[i * 4 + 2], set.colors[i * 4 + 3]);
    if (set.base) bases.push(set.base[i * 2], set.base[i * 2 + 1]);
  };
  for (let i = start; i < start + count; i++) {
    const ax = c[i * 4];
    const ay = c[i * 4 + 1];
    const bx = c[i * 4 + 2];
    const by = c[i * 4 + 3];
    const code = codes ? codes[i] : 0;
    const pat = pats[code] ?? [];
    const len = Math.hypot((bx - ax) * sx, (by - ay) * sy);
    if (!Number.isFinite(len)) {
      prevCode = -1;
      continue;
    }
    if (!pat.length) {
      emit(i, ax, ay, bx, by);
      prevCode = -1;
      continue;
    }
    if (!(ax === prevX && ay === prevY && code === prevCode)) {
      k = 0;
      left = pat[0];
    }
    prevX = bx;
    prevY = by;
    prevCode = code;
    let pos = 0;
    for (let guard = 0; guard < 1e6; guard++) {
      const step = Math.min(left, len - pos);
      if (k % 2 === 0) {
        const t0 = len > 0 ? pos / len : 0;
        const t1 = len > 0 ? (pos + step) / len : 0;
        emit(i, ax + (bx - ax) * t0, ay + (by - ay) * t0, ax + (bx - ax) * t1, ay + (by - ay) * t1);
      }
      pos += step;
      left -= step;
      if (left > 1e-9) break; // the segment ends inside this dash or gap
      k = (k + 1) % pat.length;
      left = pat[k];
      if (pos >= len) break; // at the segment's end: the next element starts the next one
    }
  }
  return { coords: new Float32Array(out), colors: new Uint8Array(cols), base: set.base ? new Float32Array(bases) : undefined, count: out.length / 4 };
}

/** An arrowhead's strokes from its tip, either side of the segment (radians). */
export const ARROW_ANGLE = Math.PI / 6;

/** An arrowhead's length (px) on a line `width` px wide (figure.py: arrow_heads). */
export function arrowLength(width: number): number {
  return 6 + 2 * width;
}

/** Segments' arrowheads at their end, start or both (`which`), at a panel's scales: each
 * head two strokes back from its tip, `arrowLength` of the segment's width long (at most
 * 0.6 of the segment), in its colour and width (its base: a width column's). */
export function arrowHeads(
  set: InstanceSet,
  start: number,
  count: number,
  sx: number,
  sy: number,
  which: "start" | "end" | "both",
  width: number,
): { coords: Float32Array; colors: Uint8Array; base: Float32Array | undefined; count: number } {
  const c = set.coords;
  const out: number[] = [];
  const cols: number[] = [];
  const bases: number[] = [];
  const cos = Math.cos(ARROW_ANGLE);
  const sin = Math.sin(ARROW_ANGLE);
  const head = (i: number, tx: number, ty: number, fx: number, fy: number): void => {
    // the tip (t) and the way back along the segment (to f), in px
    const dx = (fx - tx) * sx;
    const dy = (fy - ty) * sy;
    const len = Math.hypot(dx, dy);
    if (!(len > 0) || !Number.isFinite(len)) return;
    const own = set.base && set.base[i * 2 + 1] > 0 ? width * set.base[i * 2 + 1] : width;
    const reach = Math.min(arrowLength(own), 0.6 * len);
    const ux = dx / len;
    const uy = dy / len;
    for (const s of [1, -1]) {
      const wx = (ux * cos - s * uy * sin) * reach;
      const wy = (s * ux * sin + uy * cos) * reach;
      out.push(tx, ty, tx + wx / sx, ty + wy / sy);
      cols.push(set.colors[i * 4], set.colors[i * 4 + 1], set.colors[i * 4 + 2], set.colors[i * 4 + 3]);
      if (set.base) bases.push(set.base[i * 2], set.base[i * 2 + 1]);
    }
  };
  for (let i = start; i < start + count; i++) {
    const ax = c[i * 4];
    const ay = c[i * 4 + 1];
    const bx = c[i * 4 + 2];
    const by = c[i * 4 + 3];
    if (which !== "start") head(i, bx, by, ax, ay);
    if (which !== "end") head(i, ax, ay, bx, by);
  }
  return { coords: new Float32Array(out), colors: new Uint8Array(cols), base: set.base ? new Float32Array(bases) : undefined, count: out.length / 4 };
}

/** Room left between two points of a swarm (px). */
export const SWARM_GAP = 1;

/** The furthest a swarm's points go from their band's middle (a share of the band). */
export const SWARM_REACH = 0.45;

/** A beeswarm across a band (channels.py: swarm): each point's offset (px) from the band's
 * middle, from its place along the value axis `v` (px) and its radius `r` (px). In value
 * order, each point goes where it touches no point placed before it, nearest the middle (of
 * two as near, the positive side); none further than `max` (those held at it, the band
 * full). */
export function swarm(v: ArrayLike<number>, r: ArrayLike<number>, max: number): Float64Array {
  const n = v.length;
  const order = Array.from({ length: n }, (_, i) => i).sort((a, b) => v[a] - v[b] || a - b);
  const off = new Float64Array(n);
  const placed: number[] = [];
  let widest = 0;
  for (const i of order) {
    // the points placed that it could touch: those close enough along the value axis
    const near: number[] = [];
    for (let k = placed.length - 1; k >= 0; k--) {
      const j = placed[k];
      const dv = v[i] - v[j];
      if (dv >= r[i] + widest + SWARM_GAP) break;
      if (dv < r[i] + r[j] + SWARM_GAP) near.push(j);
    }
    const spots = [0];
    for (const j of near) {
      const d = r[i] + r[j] + SWARM_GAP;
      const dv = v[i] - v[j];
      const w = Math.sqrt(d * d - dv * dv);
      spots.push(off[j] + w, off[j] - w);
    }
    spots.sort((a, b) => Math.abs(a) - Math.abs(b) || b - a);
    let at = spots[spots.length - 1];
    for (const c of spots) {
      let free = true;
      for (const j of near) {
        const d = r[i] + r[j] + SWARM_GAP;
        const dv = v[i] - v[j];
        const dx = c - off[j];
        if (dx * dx + dv * dv < d * d - 1e-6) {
          free = false;
          break;
        }
      }
      if (free) {
        at = c;
        break;
      }
    }
    off[i] = Math.max(-max, Math.min(max, at));
    placed.push(i);
    widest = Math.max(widest, r[i]);
  }
  return off;
}

/** What a legend entry's swatch shows: a shape, a dash, a size. */
export interface Glyph {
  color: string;
  shape?: number;
  /** Dash and gap lengths in line widths ([] solid). */
  dash?: number[];
  lineWidth?: number;
  /** A point's diameter (px). */
  size?: number;
  /** A solid line's width (px): a width column's entry. */
  width?: number;
}

/** A swatch's width and height (CSS px). */
export function glyphBox(g: Glyph): [number, number] {
  if (g.dash) return [22, 10];
  if (g.width !== undefined) return [22, Math.max(10, Math.ceil(g.width) + 2)];
  if (g.size !== undefined) return [Math.max(10, g.size + 2), Math.max(10, g.size + 2)];
  return [10, 10];
}

/** A legend entry's swatch, its box's top left at x, y. */
export function drawGlyph(ctx: CanvasRenderingContext2D, g: Glyph, x: number, y: number): void {
  const [w, h] = glyphBox(g);
  ctx.save();
  ctx.fillStyle = g.color;
  ctx.strokeStyle = g.color;
  if (g.dash) {
    const lw = Math.max(1, Math.min(4, g.lineWidth ?? 1.5));
    ctx.lineWidth = lw;
    ctx.lineCap = "round";
    const dash = capsulePattern(dashPx(g.dash, lw), lw);
    ctx.setLineDash(dash.map((v, i) => (i % 2 === 0 ? Math.max(v, 0.001) : v)));
    ctx.beginPath();
    ctx.moveTo(x + lw / 2, y + h / 2);
    ctx.lineTo(x + w - lw / 2, y + h / 2);
    ctx.stroke();
    ctx.setLineDash([]);
  }
  if (g.width !== undefined) {
    ctx.lineWidth = g.width;
    ctx.lineCap = "round";
    ctx.beginPath();
    ctx.moveTo(x + g.width / 2, y + h / 2);
    ctx.lineTo(x + w - g.width / 2, y + h / 2);
    ctx.stroke();
  }
  if (g.shape !== undefined || g.size !== undefined) {
    const r = g.size !== undefined ? g.size / 2 : g.dash ? 3 : 4;
    ctx.beginPath();
    shapePath(ctx, g.shape ?? 0, x + w / 2, y + h / 2, r);
    ctx.fill();
  }
  ctx.restore();
}
