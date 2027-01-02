// The marks drawn behind a panel's own: the compared panel's (Python: Trellis.compare) and
// the other panels' (facet="exclude"). Python's compared.py says which way each layer's show
// (spec: `compared`); the outlines and the words here are the same as there.

import { type InstanceSet, KIND_CAPSULE } from "./renderers/renderer";
import { panelName } from "./layout";
import type { LayerData, Scene } from "./scene";
import type { TrellisSpec } from "./types";

/** An outline's width (px). */
export const OUTLINE = 1.5;

/** Spans with those that touch or overlap made one. */
function joined(spans: [number, number][]): [number, number][] {
  const out: [number, number][] = [];
  for (const [lo, hi] of [...spans].sort((a, b) => a[0] - b[0] || a[1] - b[1])) {
    const last = out[out.length - 1];
    if (last && lo <= last[1]) last[1] = Math.max(last[1], hi);
    else out.push([lo, hi]);
  }
  return out;
}

/** The lines (x0, y0, x1, y1 each) around the marks `from` to `to`, without their base, and
 * the mark each is of. `alongY`: the bars lie sideways. */
export function outline(how: string, coords: ArrayLike<number>, from: number, to: number, alongY: boolean): { lines: number[]; of: number[] } {
  const lines: number[] = [];
  const of: number[] = [];
  const add = (a: number, b: number, c: number, d: number, i: number): void => {
    if (alongY && how !== "top") lines.push(b, a, d, c);
    else lines.push(a, b, c, d);
    of.push(i);
  };
  const sides: { at: number; right: number; lo: number; hi: number; i: number }[] = [];
  let widest = 0;
  // a stack's bars: the lower one's top is the next one's base, and inside the outline
  const bases = new Set<string>();
  if (how === "steps") for (let i = from; i < to; i++) bases.add(alongY ? `${coords[i * 4 + 1]},${coords[i * 4]}` : `${coords[i * 4]},${coords[i * 4 + 1]}`);
  for (let i = from; i < to; i++) {
    const c = [coords[i * 4], coords[i * 4 + 1], coords[i * 4 + 2], coords[i * 4 + 3]];
    if (how === "top") {
      add(c[0], c[1], c[2], c[3], i);
      continue;
    }
    const [x0, base, x1, top] = alongY ? [c[1], c[0], c[3], c[2]] : c;
    if (!Number.isFinite(x0 + base + x1 + top) || base === top) continue;
    if (!bases.has(`${x0},${top}`)) add(x0, top, x1, top, i);
    if (how === "bars") {
      add(x0, base, x0, top, i);
      add(x1, base, x1, top, i);
      continue;
    }
    widest = Math.max(widest, Math.abs(x1 - x0));
    const [lo, hi] = base < top ? [base, top] : [top, base];
    sides.push({ at: x0, right: 0, lo, hi, i }, { at: x1, right: 1, lo, hi, i });
  }
  // the sides of bars that touch: where one of two neighbours reaches further
  sides.sort((a, b) => a.at - b.at);
  for (let i = 0; i < sides.length; ) {
    let j = i;
    const spans: [number, number][][] = [[], []];
    for (; j < sides.length && sides[j].at - sides[i].at <= 1e-6 * widest; j++) spans[sides[j].right].push([sides[j].lo, sides[j].hi]);
    const ends = spans.flatMap((s) => joined(s).flat()).sort((a, b) => a - b);
    for (let k = 0; k + 1 < ends.length; k += 2) {
      if (ends[k + 1] > ends[k]) add(sides[i].at, ends[k], sides[i].at, ends[k + 1], sides[i].i);
    }
    i = j;
  }
  return { lines, of };
}

/** The outline of a layer's marks of panel `p` as instances to draw (relative to that
 * panel's base, as the layer's), in `color` or (null) each in its mark's. */
export function outlineSet(scene: Scene, layer: LayerData, p: number, alongY: boolean, color: [number, number, number] | null, version: number): InstanceSet {
  const { lines, of } = outline(layer.spec.compared!, layer.coords, layer.starts[p], layer.starts[p + 1], alongY);
  const n = of.length;
  const coords = new Float32Array(n * 4);
  const colors = new Uint8Array(n * 4);
  for (let k = 0; k < n; k++) {
    for (let e = 0; e < 4; e++) coords[k * 4 + e] = lines[k * 4 + e] - (e % 2 ? scene.baseY[p] : scene.baseX[p]);
    for (let c = 0; c < 3; c++) colors[k * 4 + c] = color ? color[c] : layer.set.colors[of[k] * 4 + c];
    colors[k * 4 + 3] = 255;
  }
  return { key: `${layer.set.key}:outline${p}`, version, count: n, coords, colors };
}

export const OUTLINE_KIND = KIND_CAPSULE;

/** What the panels are compared with: a panel's name, or in a grid a row, a column or both
 * (Python: Trellis.compare). With `show`, Python draws the differences from it instead of its
 * marks in grey (a wrap's panel: `panel`). */
export type Show = "marks" | "difference" | "percent";
export type Reference = string | { panel?: string; row?: string; col?: string; show?: Show };

export function howShown(ref: Reference | null): Show {
  return (ref !== null && typeof ref === "object" && ref.show) || "marks";
}

/** The same reference, shown another way (compared.py: shown_as). */
export function shownAs(ref: Reference, show: Show): Reference {
  if (typeof ref === "string") return show === "marks" ? ref : { panel: ref, show };
  const { show: _, ...where } = ref;
  if (show !== "marks") return { ...where, show };
  return where.panel ?? where;
}

/** The panel each panel is compared with (compared.py: references): itself where it is that
 * one, -1 where there is none. Null: nothing to compare with, or not in this plot. */
export function references(spec: TrellisSpec, ref: Reference | null): number[] | null {
  const { grid, panels } = spec;
  if (ref === null || panels.length < 2) return null;
  if (typeof ref === "object" && ref.panel !== undefined) ref = ref.panel;
  if (typeof ref === "string") {
    const at = grid.kind === "grid" ? -1 : panels.findIndex((_, i) => panelName(spec, i) === ref);
    return at < 0 ? null : panels.map(() => at);
  }
  if (grid.kind !== "grid" || (ref.row === undefined && ref.col === undefined)) return null;
  const r = ref.row === undefined ? null : grid.row_labels.indexOf(ref.row);
  const c = ref.col === undefined ? null : grid.col_labels.indexOf(ref.col);
  if (r === -1 || c === -1) return null;
  const page = spec.pages?.groups;
  const key = (i: number, row: number, col: number): string => `${page?.[i] ?? 0},${row},${col}`;
  const at = new Map(panels.map((p, i) => [key(i, p.row, p.col), i]));
  return panels.map((p, i) => at.get(key(i, r ?? p.row, c ?? p.col)) ?? -1);
}

/** The reference in words: "1931 in each column". */
export function referenceName(spec: TrellisSpec, ref: Reference): string {
  if (typeof ref === "string") return ref;
  const { panel, row, col } = ref;
  if (panel !== undefined) return panel;
  if (row !== undefined && col !== undefined) return `${row} · ${col}`;
  if (row !== undefined) return spec.grid.col_labels.length > 1 ? `${row} in each column` : row;
  return spec.grid.row_labels.length > 1 ? `${col} in each row` : `${col}`;
}

/** What panel `index` can be a reference as: in a grid, its row, its column or itself (one
 * choice when the grid has one row or column). */
export function choices(spec: TrellisSpec, index: number): Reference[] {
  const { grid, panels } = spec;
  if (grid.kind !== "grid") return [panelName(spec, index)];
  const row = grid.row_labels[panels[index].row];
  const col = grid.col_labels[panels[index].col];
  if (grid.col_labels.length < 2 && row !== undefined) return [{ row }];
  if (grid.row_labels.length < 2 && col !== undefined) return [{ col }];
  return [{ row }, { col }, { row, col }];
}

export function sameReference(a: Reference | null, b: Reference | null): boolean {
  if (a === null || b === null || typeof a === "string" || typeof b === "string") return a === b;
  return a.panel === b.panel && a.row === b.row && a.col === b.col && howShown(a) === howShown(b);
}

const panelsSaid = (n: number): string => `${n} ${n === 1 ? "panel" : "panels"}`;

/** What the plot says of a comparison: with what, and where that doesn't show among the
 * panels `shown`. Null: none of them has another to be compared with. */
export function comparedNote(scene: Scene, name: string, refs: number[], shown: number[]): string | null {
  const others = shown.filter((p) => refs[p] !== p);
  if (!others.length) return null;
  const own = scene.layers.filter((l) => !l.spec.context);
  const drawn = own.filter((l) => l.spec.compared !== "covered");
  if (own.length && !drawn.length) return `Compared with ${name}, which isn't drawn: these marks would cover it`;
  const extents = new Map<number, [number, number, number, number] | null>();
  const beyond = (lo: number, hi: number, [a, b]: [number, number]): boolean => lo < a - 1e-6 * Math.abs(b - a) || hi > b + 1e-6 * Math.abs(b - a);
  let out = 0;
  let none = 0;
  for (const p of others) {
    const ref = refs[p];
    // (marks Python has still to send aren't missing)
    if (ref < 0 || (drawn.length > 0 && drawn.every((l) => l.starts[ref] === l.starts[ref + 1] && (!l.spec.panels || l.spec.panels.includes(ref))))) {
      none++;
      continue;
    }
    if (!extents.has(ref)) extents.set(ref, extentOf(scene, drawn, ref));
    const e = extents.get(ref);
    if (e && (beyond(e[0], e[1], scene.spec.panels[p].x) || beyond(e[2], e[3], scene.spec.panels[p].y))) out++;
  }
  let said = `Compared with ${name}, in grey`;
  if (drawn.some((l) => l.spec.compared)) said += " with an outline";
  if (out) said += `; not all of it fits the axes of ${panelsSaid(out)}`;
  if (none) said += `; nothing to compare with in ${panelsSaid(none)}`;
  return said;
}

/** What a panel's marks span, of those in its own axes (x from, to, y from, to). */
function extentOf(scene: Scene, layers: LayerData[], p: number): [number, number, number, number] | null {
  const { x: dx, y: dy } = scene.spec.panels[p];
  const ex = 1e-6 * Math.abs(dx[1] - dx[0]);
  const ey = 1e-6 * Math.abs(dy[1] - dy[0]);
  let [x0, x1, y0, y1] = [Infinity, -Infinity, Infinity, -Infinity];
  for (const l of layers) {
    if (l.spec.pin) continue; // (a rug: in pixels)
    for (let k = l.starts[p] * 2; k < l.starts[p + 1] * 2; k++) {
      const x = l.coords[k * 2];
      const y = l.coords[k * 2 + 1];
      if (!(x >= dx[0] - ex && x <= dx[1] + ex && y >= dy[0] - ey && y <= dy[1] + ey)) continue;
      x0 = Math.min(x0, x);
      x1 = Math.max(x1, x);
      y0 = Math.min(y0, y);
      y1 = Math.max(y1, y);
    }
  }
  return x0 > x1 ? null : [x0, x1, y0, y1];
}
