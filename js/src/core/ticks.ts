// Axis ticks and their labels: numbers (the step Talbot, Lin and Hanrahan's extended method
// scores best for the view's width), times (calendar steps in UTC, the wall-clock time
// Python sent), bands (one tick per category, thinned to fit), log scales
// (decades, with 2 and 5 between when there is room; within a decade, round values), and
// sqrt and symlog scales (round values, or symlog's decades either side of 0, thinned where
// the scale crowds them).

import { axisFormat } from "./format";
import type { AxisKind, AxisSpec, TimeEvery } from "./types";

export interface Tick {
  /** Position in axis units (relative to the origin). */
  value: number;
  label: string;
}

/** Ticks are never closer than this (px): Heer and Bostock (CHI 2010) found gridlines
 * under 8 px apart cost accuracy. */
export const MIN_GAP = 8;

/** What `axis()` gives an axis's ticks beyond their number (Python: figure.ticks). */
export interface TickOptions {
  /** The axis's length (px), for the floor of MIN_GAP between ticks (0: none). */
  pixels?: number;
  /** A step: in the axis's values, or a time step (`axis(every=)`). */
  every?: number | TimeEvery | null;
  /** Ticks given, in axis units relative to the origin, each labelled
   * (`axis(ticks=)`); while fewer than two are in view, automatic ones fill in. */
  given?: [number, string][] | null;
  /** Every nth tick labelled, the others' labels "" (`axis(labels="every n")`). */
  nth?: number | null;
}

/** The px between ticks an axis asks for (`axis(spacing=)`): 80 along x, 36 along y. */
export function spacingOf(ax: AxisSpec, along: "x" | "y"): number {
  return ax.spacing ?? (along === "x" ? 80 : 36);
}

/** The tick options of an axis drawn `pixels` long. */
export function tickOptions(ax: AxisSpec, pixels: number): TickOptions {
  return { pixels, every: ax.every ?? null, given: ax.ticks ?? null, nth: ax.nth ?? null };
}

/** Whether an axis's numbers are a transformed scale's units (Python: transforms.py). */
export function isTransformed(kind: AxisKind): boolean {
  return kind === "log" || kind === "sqrt" || kind === "symlog";
}

/** A transformed axis's units as the values they stand for (others: as they are). */
export function untransform(kind: AxisKind, u: number): number {
  if (kind === "log") return Math.pow(10, u);
  if (kind === "sqrt") return Math.sign(u) * u * u;
  if (kind === "symlog") return Math.sign(u) * (Math.pow(10, Math.abs(u)) - 1);
  return u;
}

/** Values in a transformed axis's units (NaN: not on its scale). */
export function transform(kind: AxisKind, v: number): number {
  if (kind === "log") return v > 0 ? Math.log10(v) : NaN;
  if (kind === "sqrt") return v >= 0 ? Math.sqrt(v) : NaN;
  if (kind === "symlog") return Math.sign(v) * Math.log10(1 + Math.abs(v));
  return v;
}

/** How many steps a y axis of `h` px divides [lo, hi] into: one per `spacing` px; bands,
 * one per label height (about 15 px). */
export function yTickCount(kind: AxisKind, lo: number, hi: number, h: number, spacing = 36): number {
  if (kind !== "band") return Math.max(2, Math.floor(h / spacing));
  const shown = Math.max(1, hi - lo);
  return Math.max(2, Math.floor(shown / Math.max(1, Math.ceil(15 / (h / shown)))));
}

/** Ticks for [lo, hi] (axis units relative to `origin`), dividing it into about `count`
 * steps, labelled by `format` when one is given (format.ts: a d3-format or strftime
 * string); `opts`: a step or ticks of the axis's own, and its length for MIN_GAP. */
export function ticks(kind: AxisKind, lo: number, hi: number, origin: number, count: number, levels: string[] | null = null, format: string | null = null, opts: TickOptions = {}): Tick[] {
  const auto = (): Tick[] => {
    const out = placedTicks(kind, lo, hi, origin, count, levels, opts);
    const f = axisFormat(kind, format);
    if (!f) return out;
    return out.map((t) => ({ value: t.value, label: f(untransform(kind, t.value + origin)) }));
  };
  const out = opts.given ? givenTicks(opts.given, lo, hi, opts.pixels ?? 0, auto) : auto();
  const n = opts.nth ?? 1;
  if (n <= 1) return out;
  const at = opts.given ? out.map((_, i) => i) : ordinals(kind, out, origin);
  return out.map((t, i) => (floorMod(at[i], n) === 0 ? t : { value: t.value, label: "" }));
}

/** Each tick's place on its step's grid, counted from a fixed point so that panning keeps
 * the same ones labelled (`labels="every n"`): a category's index; a number's multiple of
 * the step; a time's month (monthly steps and longer) or multiple of the step since 1970;
 * other axes' ticks, their place in view. */
function ordinals(kind: AxisKind, ts: Tick[], origin: number): number[] {
  if (ts.length < 2) return ts.map(() => 0);
  const step = ts[1].value - ts[0].value;
  if (kind === "band") return ts.map((t) => Math.round(t.value));
  if (kind === "number") return ts.map((t) => Math.round(t.value / step));
  if (kind === "time") {
    const dates = ts.map((t) => new Date(t.value + origin));
    if (step >= 28 * DAY && dates.every((d, i) => (ts[i].value + origin) % DAY === 0 && d.getUTCDate() === 1)) {
      const months = dates.map((d) => d.getUTCFullYear() * 12 + d.getUTCMonth());
      return months.map((m) => Math.round(m / (months[1] - months[0])));
    }
    return ts.map((t) => Math.round((t.value + origin) / step));
  }
  return ts.map((_, i) => i);
}

/** A time axis's labels in the middle of their periods (`axis(period=True)`): each tick's
 * label halfway to the next labelled tick (with every nth labelled, n ticks on), those
 * halfway points in [lo, hi]; the ticks themselves mark the periods' bounds. */
export function periodTicks(kind: AxisKind, lo: number, hi: number, origin: number, count: number, levels: string[] | null = null, format: string | null = null, opts: TickOptions = {}): Tick[] {
  const span = hi - lo;
  if (!(span > 0)) return [];
  const wide = ticks(kind, lo - span, hi + span, origin, count * 3, levels, format, { ...opts, pixels: (opts.pixels ?? 0) * 3 });
  const out: Tick[] = [];
  for (let i = 0; i < wide.length; i++) {
    if (!wide[i].label) continue;
    let j = i + 1;
    while (j < wide.length && !wide[j].label) j++;
    if (j >= wide.length) break;
    const mid = (wide[i].value + wide[j].value) / 2;
    if (mid >= lo && mid <= hi) out.push({ value: mid, label: wide[i].label });
  }
  return out;
}

/** The given ticks in view, none closer than MIN_GAP (a tick kept when far enough from the
 * one kept before it); fewer than two in view: the automatic ones, those near a given one
 * left out, around it. None given: none. */
function givenTicks(given: [number, string][], lo: number, hi: number, pixels: number, auto: () => Tick[]): Tick[] {
  if (!(hi > lo) || !Number.isFinite(lo) || !Number.isFinite(hi) || given.length === 0) return [];
  const slack = (hi - lo) * 1e-9;
  const shown = given.filter(([v]) => v >= lo - slack && v <= hi + slack).map(([value, label]) => ({ value, label }));
  shown.sort((a, b) => a.value - b.value);
  if (shown.length >= 2) {
    const least = pixels > 0 ? (MIN_GAP * (hi - lo)) / pixels : 0;
    const kept: Tick[] = [];
    for (const t of shown) if (!kept.length || t.value - kept[kept.length - 1].value >= least - 1e-12) kept.push(t);
    return kept;
  }
  const filled = auto();
  const step = filled.length >= 2 ? filled[1].value - filled[0].value : hi - lo;
  const out = filled.filter((t) => shown.every((g) => Math.abs(g.value - t.value) >= step / 2));
  return [...out, ...shown].sort((a, b) => a.value - b.value);
}

function placedTicks(kind: AxisKind, lo: number, hi: number, origin: number, count: number, levels: string[] | null, opts: TickOptions): Tick[] {
  if (!(hi > lo) || !Number.isFinite(lo) || !Number.isFinite(hi)) return [];
  count = Math.max(1, count);
  const pixels = opts.pixels ?? 0;
  const least = pixels > 0 ? (MIN_GAP * (hi - lo)) / pixels : 0;
  const every = opts.every ?? null;
  const shift = (out: Tick[]): Tick[] => out.map((t) => ({ value: t.value - origin, label: t.label }));
  if (kind === "band") return bandTicks(lo, hi, levels ?? [], count);
  if (kind === "time") {
    if (Array.isArray(every)) return shift(timeTicksBy(lo + origin, hi + origin, timeEvery(every, least)));
    return shift(timeTicks(lo + origin, hi + origin, count));
  }
  if (kind === "log") return shift(logTicks(lo + origin, hi + origin, count));
  if (kind === "sqrt" || kind === "symlog") {
    if (typeof every === "number") return shift(everyScaleTicks(kind, lo + origin, hi + origin, every, least));
    return shift(scaleTicks(kind, lo + origin, hi + origin, count));
  }
  let step: number;
  if (typeof every === "number" && every > 0) {
    step = every < least ? every * Math.ceil(least / every - 1e-9) : every;
  } else {
    step = extendedStep(hi - lo, count + 1, least);
  }
  const first = Math.ceil(lo / step - 1e-9);
  const last = Math.floor(hi / step + 1e-9);
  const out: Tick[] = [];
  const decimals = stepDecimals(step);
  for (let i = first; i <= last && out.length < 1000; i++) {
    const v = i * step || 0; // not -0
    out.push({ value: v, label: formatNumber(v + origin, step, decimals) });
  }
  return out;
}

/** The decimals that write a step's multiples exactly (0.25: 2; 20: 0), at most 12. */
export function stepDecimals(step: number): number {
  for (let d = 0; d < 12; d++) {
    const x = step * Math.pow(10, d);
    if (Math.abs(x - Math.round(x)) < 1e-6 * Math.max(1, Math.abs(x))) return d;
  }
  return 12;
}

/** `a` modulo `b`, floored as R's `%%` (labeling's own). */
function floorMod(a: number, b: number): number {
  return a - Math.floor(a / b) * b;
}

const Q = [1, 5, 2, 2.5, 4, 3];
const W = [0.25, 0.2, 0.5, 0.05];
const EXTENDED = new Map<string, number>();

/** The step Talbot, Lin and Hanrahan's extended method (InfoVis 2010; R's
 * labeling::extended, ggplot2's default) scores best for `m` labels over a range `span`
 * wide starting at 0, none under `least`. From the width alone, so panning never changes it;
 * the ticks are its multiples in view. Steps of 1, 5, 2, 2.5, 4 and 3 times a power of ten,
 * or every jth of them; scored 0.25 simplicity, 0.2 coverage, 0.5 density, 0.05 legibility. */
export function extendedStep(span: number, m: number, least = 0): number {
  if (!(span > 0) || !Number.isFinite(span)) return 1;
  m = Math.max(2, m);
  const key = `${span} ${m} ${least}`;
  const known = EXTENDED.get(key);
  if (known !== undefined) return known;
  const dmin = 0;
  const dmax = span;
  const n = Q.length;
  let bestScore = -2;
  let best = 0;
  outer: for (let j = 1; ; j++) {
    for (let i = 0; i < n; i++) {
      const q = Q[i];
      const sm = 1 - i / (n - 1) - j + 1;
      if (W[0] * sm + W[1] + W[2] + W[3] < bestScore) break outer;
      for (let k = 2; ; k++) {
        const dm = k >= m ? 2 - (k - 1) / (m - 1) : 1;
        if (W[0] * sm + W[1] + W[2] * dm + W[3] < bestScore) break;
        const delta = (dmax - dmin) / (k + 1) / j / q;
        for (let z = Math.ceil(Math.log10(delta)); ; z++) {
          const step = j * q * Math.pow(10, z);
          const cm = coverageMax(dmin, dmax, step * (k - 1));
          if (W[0] * sm + W[1] * cm + W[2] * dm + W[3] < bestScore) break;
          if (step < least) continue;
          const minStart = Math.floor(dmax / step) * j - (k - 1) * j;
          const maxStart = Math.ceil(dmin / step) * j;
          for (let start = minStart; start <= maxStart; start++) {
            const lmin = start * (step / j);
            const lmax = lmin + step * (k - 1);
            // simplicity: an early step, few skipped, 0 among the labels
            const rest = floorMod(lmin, step);
            const zero = (rest < step * 1e-10 || step - rest < step * 1e-10) && lmin <= 0 && lmax >= 0;
            const s = 1 - i / (n - 1) - j + (zero ? 1 : 0);
            // coverage: the labels' ends near the range's
            const c = 1 - (0.5 * ((dmax - lmax) ** 2 + (dmin - lmin) ** 2)) / (0.1 * (dmax - dmin)) ** 2;
            // density: as many labels a unit as m asks for
            const r = (k - 1) / (lmax - lmin);
            const rt = (m - 1) / (Math.max(lmax, dmax) - Math.min(dmin, lmin));
            const g = 2 - Math.max(r / rt, rt / r);
            const score = W[0] * s + W[1] * c + W[2] * g + W[3];
            if (score > bestScore) {
              bestScore = score;
              best = step;
            }
          }
        }
      }
    }
  }
  const out = best > 0 ? best : niceStep(span, m - 1);
  if (EXTENDED.size > 2000) EXTENDED.clear();
  EXTENDED.set(key, out);
  return out;
}

function coverageMax(dmin: number, dmax: number, span: number): number {
  const range = dmax - dmin;
  if (span <= range) return 1;
  const half = (span - range) / 2;
  return 1 - (0.5 * (2 * half * half)) / (0.1 * range) ** 2;
}

/** A sqrt or symlog axis's ticks at multiples of `every` (its values), none closer than
 * `least` (its units): a tick kept when far enough from the one kept before it. */
function everyScaleTicks(kind: "sqrt" | "symlog", lo: number, hi: number, every: number, least: number): Tick[] {
  const a = untransform(kind, lo);
  const b = untransform(kind, hi);
  if (!(every > 0)) return [];
  const step = every * Math.max(1, Math.ceil((b - a) / every / 2000));
  const decimals = stepDecimals(step);
  const out: Tick[] = [];
  for (let i = Math.ceil(a / step - 1e-9); i * step <= b + step * 1e-9 && out.length < 1000; i++) {
    const v = i * step || 0;
    if (kind === "sqrt" && v < 0) continue;
    const u = transform(kind, v);
    if (u < lo - 1e-9 || u > hi + 1e-9) continue;
    if (out.length && u - out[out.length - 1].value < least - 1e-12) continue;
    out.push({ value: u, label: formatNumber(v, step, decimals) });
  }
  return out;
}

/** A 1, 2 or 5 times a power of ten step giving about `count` steps over `span`. */
export function niceStep(span: number, count: number): number {
  const raw = span / count;
  const power = Math.pow(10, Math.floor(Math.log10(raw)));
  const f = raw / power;
  const nice = f < 1.5 ? 1 : f < 3.5 ? 2 : f < 7.5 ? 5 : 10;
  return nice * power;
}

export function formatNumber(v: number, step: number, decimals: number): string {
  if (Math.abs(v) < step * 1e-6) v = 0;
  const a = Math.abs(v);
  if (a >= 1e5 && step >= 1e3) {
    const [div, suffix] = a >= 1e12 ? [1e12, "T"] : a >= 1e9 ? [1e9, "G"] : a >= 1e6 ? [1e6, "M"] : [1e3, "k"];
    const d = stepDecimals(step / div);
    return `${(v / div).toFixed(Math.min(d, 6))}${suffix}`;
  }
  return v.toFixed(Math.min(decimals, 12)).replace("-", "−");
}

/** A value at the precision of its axis (tooltips): `span` the visible range; as `format`
 * says when one is given. */
export function formatValue(kind: AxisKind, v: number, origin: number, span: number, levels: string[] | null = null, format: string | null = null): string {
  const f = axisFormat(kind, format);
  if (f) return f(untransform(kind, v + origin));
  if (kind === "band") return levels?.[Math.round(v)] ?? "";
  if (kind === "time") return formatTime(v + origin, span / 200);
  if (kind === "log") {
    // the value, as precise as a 200th of the view's (log) span there
    const value = Math.pow(10, v + origin);
    const step = value * (Math.pow(10, span / 200) - 1) || value * 1e-6;
    const decimals = Math.max(0, -Math.floor(Math.log10(step) + 1e-9));
    return trimZeros(formatNumber(value, step, Math.min(decimals, 12)));
  }
  if (kind === "sqrt" || kind === "symlog") {
    // the value, as precise as a 200th of the view's span (in its units) there
    const u = v + origin;
    const value = untransform(kind, u);
    return formatAmount(value, Math.abs(untransform(kind, u + span / 200) - value));
  }
  const step = span / 1000 || 1;
  const decimals = Math.max(0, -Math.floor(Math.log10(step) + 1e-9));
  return trimZeros(formatNumber(v + origin, step, Math.min(decimals, 6)));
}

/** A value as written in a tooltip or on an axis readout: to the view's precision, without
 * the zeros that only pad it ("1975", not "1975.00"); ticks keep theirs, to line up. */
function trimZeros(text: string): string {
  return text.replace(/\.(\d*?)0+([kMGT]?)$/, (_, kept: string, suffix: string) => (kept ? `.${kept}` : "") + suffix);
}

/** A bar's or a stacked area's own value, from `base` to `top` (axis units): on a
 * transformed axis, the difference of the values they stand for. */
export function formatHeight(kind: AxisKind, top: number, base: number, origin: number, span: number, format: string | null = null): string {
  if (!isTransformed(kind)) return formatValue(kind, top - base, origin, span, null, format);
  const value = untransform(kind, top + origin) - untransform(kind, base + origin);
  const f = axisFormat(kind, format);
  if (f) return f(value);
  return formatAmount(value, Math.abs(untransform(kind, top + origin + span / 200) - untransform(kind, top + origin)));
}

/** A value (not in axis units: a bar's height on a transformed axis) to the precision
 * `step`. */
export function formatAmount(value: number, step: number): string {
  const s = step > 0 && Number.isFinite(step) ? step : Math.abs(value) * 1e-6 || 1e-6;
  const decimals = Math.max(0, -Math.floor(Math.log10(s) + 1e-9));
  return trimZeros(formatNumber(value, s, Math.min(decimals, 12)));
}

/** Ticks of a sqrt or symlog axis over [lo, hi] (its units), none closer than 0.4 of an
 * even step: round values (1-2-5 steps of the values, the finest that are not crowded); a
 * symlog axis spanning a decade or more, 0 and the decades either side (with 2 and 5
 * between when there is room), thinned where they crowd: a tick is kept when far enough
 * from those kept before it, 0 first, then the decades, then the rest from small to large. */
function scaleTicks(kind: "sqrt" | "symlog", lo: number, hi: number, count: number): Tick[] {
  const found: { value: number; label: string; rank: number }[] = [];
  const gap = ((hi - lo) / count) * 0.4;
  const add = (v: number, label: string, rank: number): void => {
    const u = transform(kind, v);
    if (u >= lo - 1e-9 && u <= hi + 1e-9) found.push({ value: u, label, rank });
  };
  if (kind === "symlog" && hi - lo >= 1) {
    const decades = hi - lo;
    const every = Math.max(1, Math.ceil(decades / count));
    const mults = every === 1 && decades * 3 <= count * 1.5 ? [1, 2, 5] : [1];
    add(0, "0", 0);
    const top = Math.ceil(Math.max(Math.abs(lo), Math.abs(hi)));
    for (let e = 0; e <= top && found.length < 1000; e++) {
      if (e % every !== 0) continue;
      for (const m of mults) {
        const v = m * Math.pow(10, e);
        const label = formatNumber(v, v, Math.max(0, -Math.floor(Math.log10(v) + 1e-9)));
        add(v, label, m === 1 ? 1 : 2);
        add(-v, "−" + label, m === 1 ? 1 : 2);
      }
    }
  } else {
    const a = untransform(kind, lo);
    const b = untransform(kind, hi);
    for (let c = count; c >= 1; c--) {
      found.length = 0;
      const step = niceStep(b - a, c);
      const decimals = Math.max(0, -Math.floor(Math.log10(step) + 1e-9));
      for (let i = Math.ceil(a / step - 1e-9); i * step <= b + step * 1e-9 && found.length < 1000; i++) {
        const v = i * step || 0;
        if (kind === "sqrt" && v < 0) continue;
        add(v, formatNumber(v, step, decimals), v === 0 ? 0 : 2);
      }
      if (found.every((t, k) => k === 0 || t.value - found[k - 1].value >= gap - 1e-12)) break;
    }
  }
  const order = found.slice().sort((p, q) => p.rank - q.rank || Math.abs(p.value) - Math.abs(q.value) || p.value - q.value);
  const kept: typeof found = [];
  for (const t of order) {
    if (kept.every((k) => Math.abs(k.value - t.value) >= gap - 1e-12)) kept.push(t);
  }
  return kept.sort((p, q) => p.value - q.value).map((t) => ({ value: t.value, label: t.label }));
}

/** Log ticks over [lo, hi] (log10 units): decades (every few when there are many), with
 * 2 and 5 between when they fit; less than a decade: round values, evenly spaced. */
function logTicks(lo: number, hi: number, count: number): Tick[] {
  const out: Tick[] = [];
  const label = (v: number): string => formatNumber(v, v, Math.max(0, -Math.floor(Math.log10(v) + 1e-9)));
  if (hi - lo < 1) {
    const a = Math.pow(10, lo);
    const b = Math.pow(10, hi);
    const step = niceStep(b - a, count);
    const decimals = Math.max(0, -Math.floor(Math.log10(step) + 1e-9));
    for (let i = Math.ceil(a / step - 1e-9); i * step <= b * (1 + 1e-12) && out.length < 1000; i++) {
      const v = i * step;
      if (v > 0) out.push({ value: Math.log10(v), label: formatNumber(v, step, decimals) });
    }
    return out;
  }
  const decades = hi - lo;
  const every = Math.max(1, Math.ceil(decades / count));
  const mults = every === 1 && decades * 3 <= count * 1.5 ? [1, 2, 5] : [1];
  for (let e = Math.floor(lo); e <= Math.ceil(hi) && out.length < 1000; e++) {
    if (e % every !== 0) continue;
    for (const m of mults) {
      const value = Math.log10(m) + e;
      if (value >= lo - 1e-9 && value <= hi + 1e-9) out.push({ value, label: label(m * Math.pow(10, e)) });
    }
  }
  return out;
}

/** Minor ticks closer than this (px) are left out; those given cover at most one px in this. */
const MINOR_GAP = 5;

/** Minor ticks between the major ones (axis units relative to `origin`), at least
 * MINOR_GAP px apart over the axis's `pixels`, none where a major one is. A log axis (unless
 * `minor` is false): every decade the ticks skip, and 2 to 9 times each. A number or time
 * axis with `minor` (`axis(minor=)`): each step cut into `minor` parts, or as many as suit
 * it (true): numbers 1, 2, 2.5, 3, 4, 5 into 5, 4, 5, 3, 4, 5; a fixed time step into the
 * next round time (a week into days, a day into 6 hours); months into months, a year into
 * quarters. Ticks given unevenly: each gap cut alike. Other axes: none. Positions given
 * (`axis(minor=[...])`): these, on any axis (givenMinors). */
export function minorTicks(kind: AxisKind, lo: number, hi: number, origin: number, major: Tick[], pixels: number, minor: number | boolean | number[] | null = null): number[] {
  if (!(hi > lo)) return [];
  if (Array.isArray(minor)) return givenMinors(lo, hi, major, pixels, minor);
  if (kind === "number" || kind === "time") return minor ? stepMinors(kind, lo, hi, origin, major, pixels, minor) : [];
  if (kind !== "log" || minor === false) return [];
  const a = lo + origin;
  const b = hi + origin;
  const taken = new Set(major.map((t) => Math.round((t.value + origin) * 1e6)));
  const pick = (mults: number[]): number[] => {
    const out: number[] = [];
    for (let e = Math.floor(a); e <= Math.ceil(b) && out.length < 2000; e++) {
      for (const m of mults) {
        const v = e + Math.log10(m);
        if (v >= a && v <= b && !taken.has(Math.round(v * 1e6))) out.push(v - origin);
      }
    }
    return out;
  };
  const fine = pick([1, 2, 3, 4, 5, 6, 7, 8, 9]);
  // the closest pair of a decade's lines: 9 and 10, log10(10/9) of a decade apart
  if ((pixels / (b - a)) * Math.log10(10 / 9) >= 5) return fine;
  const decades = pick([1]);
  return (pixels / (b - a)) >= 5 ? decades : [];
}

/** Minor ticks at the positions given (in order), all in view but those on a major one; none
 * when their 1 px lines cover more than a fifth of the axis. A tight cluster counts once, as
 * the band it looks like, so it doesn't take the others away (decision 0024). */
function givenMinors(lo: number, hi: number, major: Tick[], pixels: number, given: number[]): number[] {
  const perPx = pixels / (hi - lo);
  const edge = (hi - lo) * 1e-9;
  const out: number[] = [];
  let covered = 0;
  for (const v of given) {
    if (v < lo - edge || v > hi + edge || major.some((m) => Math.abs(m.value - v) * perPx < 0.5)) continue;
    if (out.length) {
      covered += Math.min((v - out[out.length - 1]) * perPx, 1);
      if (covered * MINOR_GAP > pixels) return [];
    }
    out.push(v);
  }
  return out;
}

/** How many parts a number step cuts into by itself: by its first digit (1: 5, 2: 4, 2.5:
 * 5, 3: 3, 4: 4, 5: 5; others: 2). */
export function numberParts(step: number): number {
  const f = step / Math.pow(10, Math.floor(Math.log10(step) + 1e-9));
  const parts: [number, number][] = [[1, 5], [2, 4], [2.5, 5], [3, 3], [4, 4], [5, 5], [10, 5]];
  for (const [q, n] of parts) if (Math.abs(f - q) < 1e-6) return n;
  return 2;
}

/** How many parts a fixed time step (ms) cuts into by itself: the fewest (3 to 12) that
 * make a round step (FIXED), else halves, else none. */
function fixedParts(step: number): number {
  for (let n = 3; n <= 12; n++) if (FIXED.includes(step / n)) return n;
  return Number.isInteger(step / 2) && step >= 2 ? 2 : 0;
}

/** A number or time axis's minor ticks (minorTicks). */
function stepMinors(kind: AxisKind, lo: number, hi: number, origin: number, major: Tick[], pixels: number, minor: number | true): number[] {
  if (major.length < 2) return [];
  const vals = major.map((t) => t.value);
  const perPx = pixels / (hi - lo);
  const out: number[] = [];
  const between = (a: number, step: number, n: number, from: number, to: number): void => {
    const sub = step / n;
    if (!(n >= 2) || sub * perPx < MINOR_GAP) return;
    for (let k = Math.ceil((from - a) / sub - 1e-9); a + k * sub <= to + sub * 1e-9 && out.length < 2000; k++) {
      if (((k % n) + n) % n !== 0) out.push(a + k * sub);
    }
  };
  if (kind === "time") {
    const ts = vals.map((v) => v + origin);
    const dates = ts.map((t) => new Date(t));
    const gap = ts[1] - ts[0];
    if (gap >= 28 * DAY && dates.every((d, i) => ts[i] % DAY === 0 && d.getUTCDate() === 1)) {
      // months: cut into whole months
      const index = dates.map((d) => d.getUTCFullYear() * 12 + d.getUTCMonth());
      const months = index[1] - index[0];
      const n = minor === true ? (months % 12 === 0 ? (months === 12 ? 4 : numberParts(months / 12)) : months > 1 ? months : 0) : minor;
      if (!(n >= 2) || months % n !== 0) return [];
      const sub = months / n;
      if (sub * 28 * DAY * perPx < MINOR_GAP) return [];
      const first = new Date(lo + origin);
      for (let m = first.getUTCFullYear() * 12 + first.getUTCMonth(); out.length < 2000; m++) {
        const t = Date.UTC(Math.floor(m / 12), ((m % 12) + 12) % 12, 1);
        if (t > hi + origin) break;
        const k = m - index[0];
        if (t >= lo + origin && ((k % sub) + sub) % sub === 0 && ((k % months) + months) % months !== 0) out.push(t - origin);
      }
      return out;
    }
    between(vals[0], gap, minor === true ? fixedParts(gap) : minor, lo, hi);
    return out;
  }
  const gaps = vals.slice(1).map((v, i) => v - vals[i]);
  const even = gaps.every((g) => Math.abs(g - gaps[0]) <= 1e-9 * Math.abs(gaps[0]));
  if (even) {
    between(vals[0], gaps[0], minor === true ? numberParts(gaps[0]) : minor, lo, hi);
  } else {
    // ticks given unevenly: each gap cut alike
    gaps.forEach((g, i) => {
      if (g > 0) between(vals[i], g, minor === true ? numberParts(g) : minor, vals[i], vals[i + 1]);
    });
  }
  return out;
}

function bandTicks(lo: number, hi: number, levels: string[], count: number): Tick[] {
  const first = Math.max(0, Math.ceil(lo));
  const last = Math.min(levels.length - 1, Math.floor(hi));
  const n = last - first + 1;
  if (n <= 0) return [];
  const every = Math.max(1, Math.ceil(n / count));
  const out: Tick[] = [];
  for (let i = first; i <= last; i += every) out.push({ value: i, label: levels[i] });
  return out;
}

const SECOND = 1000;
const MINUTE = 60 * SECOND;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** Fixed steps (ms) up to a week; then calendar months and years. */
const FIXED = [
  1, 2, 5, 10, 20, 50, 100, 200, 500,
  SECOND, 2 * SECOND, 5 * SECOND, 15 * SECOND, 30 * SECOND,
  MINUTE, 2 * MINUTE, 5 * MINUTE, 15 * MINUTE, 30 * MINUTE,
  HOUR, 3 * HOUR, 6 * HOUR, 12 * HOUR,
  DAY, 2 * DAY, 7 * DAY,
];

/** A time step: fixed (ms), or calendar months or years. */
type TimeStep = { fixed: number } | { months: number } | { years: number };

/** A time step given (`axis(every=)`), as many times itself as keeps its ticks `least` ms
 * apart. */
function timeEvery(every: TimeEvery, least: number): TimeStep {
  const [unit, n] = every;
  const length = unit === "fixed" ? n : unit === "months" ? n * 28 * DAY : n * 365 * DAY;
  const k = length > 0 && length < least ? Math.ceil(least / length - 1e-9) : 1;
  return unit === "fixed" ? { fixed: n * k } : unit === "months" ? { months: n * k } : { years: n * k };
}

/** The time steps from 1 ms to `most` ms, smallest first, each with its length (ms). */
function timeSteps(most: number): [TimeStep, number][] {
  const out: [TimeStep, number][] = FIXED.map((ms) => [{ fixed: ms }, ms]);
  for (const months of [1, 2, 3, 6]) out.push([{ months }, months * 30 * DAY]);
  for (let p = 1; ; p *= 10) {
    for (const m of [1, 2, 5]) out.push([{ years: m * p }, m * p * 365.25 * DAY]);
    if (p * 365.25 * DAY > most) return out;
  }
}

/** Time ticks over [lo, hi]: the calendar step nearest the span over `count` (d3's way: a
 * week of data in a small panel gets 2-day ticks, not one weekly one), smaller while it
 * gives fewer than two ticks. */
function timeTicks(lo: number, hi: number, count: number): Tick[] {
  const target = (hi - lo) / count;
  const steps = timeSteps(target * 10);
  let best = 0;
  steps.forEach(([, ms], i) => {
    if (Math.abs(Math.log(ms / target)) < Math.abs(Math.log(steps[best][1] / target))) best = i;
  });
  let out = timeTicksBy(lo, hi, steps[best][0]);
  for (let i = best - 1; out.length < 2 && i >= 0; i--) out = timeTicksBy(lo, hi, steps[i][0]);
  return out;
}

function timeTicksBy(lo: number, hi: number, step: TimeStep): Tick[] {
  const out: Tick[] = [];
  if ("fixed" in step) {
    const fixed = step.fixed;
    // weeks start on Mondays (1970-01-01 was a Thursday)
    const shift = fixed % (7 * DAY) === 0 ? 4 * DAY : 0;
    for (let t = Math.ceil((lo - shift) / fixed) * fixed + shift; t <= hi && out.length < 1000; t += fixed) {
      out.push({ value: t, label: timeLabel(t, fixed) });
    }
    return out;
  }
  if ("months" in step) {
    const d = new Date(lo);
    for (let y = d.getUTCFullYear(), m = d.getUTCMonth(); out.length < 1000; m++) {
      if (m === 12) {
        m = 0;
        y++;
      }
      const t = Date.UTC(y, m, 1);
      if (t > hi) break;
      if (t >= lo && m % step.months === 0) out.push({ value: t, label: m === 0 ? String(y) : MONTHS[m] });
    }
    return out;
  }
  const y0 = Math.ceil(new Date(lo).getUTCFullYear() / step.years) * step.years;
  for (let y = y0; out.length < 1000; y += step.years) {
    const t = Date.UTC(y, 0, 1);
    if (t > hi) break;
    if (t >= lo) out.push({ value: t, label: String(y) });
  }
  return out;
}

function pad(n: number, width = 2): string {
  return String(n).padStart(width, "0");
}

function timeLabel(t: number, step: number): string {
  const d = new Date(t);
  const hm = `${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}`;
  const day = `${MONTHS[d.getUTCMonth()]} ${d.getUTCDate()}`;
  if (step < SECOND) return `${hm}:${pad(d.getUTCSeconds())}.${pad(d.getUTCMilliseconds(), 3)}`;
  if (step < MINUTE) return `${hm}:${pad(d.getUTCSeconds())}`;
  if (step < DAY) return t % DAY === 0 ? day : hm;
  return day;
}

/** A moment, as precise as `resolution` (ms) needs. */
export function formatTime(t: number, resolution: number): string {
  const d = new Date(t);
  const date = `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}`;
  if (resolution >= DAY) return date;
  const hm = `${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}`;
  if (resolution >= MINUTE) return `${date} ${hm}`;
  if (resolution >= SECOND) return `${date} ${hm}:${pad(d.getUTCSeconds())}`;
  return `${date} ${hm}:${pad(d.getUTCSeconds())}.${pad(d.getUTCMilliseconds(), 3)}`;
}
