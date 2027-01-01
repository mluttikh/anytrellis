// Equal units (`aspect="equal"`): one unit of x as long on screen as one of y. The ranges a
// view asks for stay as they are; where they are drawn they are widened, never squeezed, to
// the units a pixel their group of panels needs (equal.py does the same for images). So a
// view resized twice does not widen twice, and plots that share their zoom tell each other
// what was asked for, not what their own sizes made of it.
import type { TrellisSpec } from "./types";

type Range = [number, number];

const span = (r: Range): number => Math.abs(r[1] - r[0]);

/** `r` made `width` wide about its centre. */
export function about(r: Range, width: number): Range {
  const mid = (r[0] + r[1]) / 2;
  return [mid - width / 2, mid + width / 2];
}

const known = new WeakMap<object, number[]>();

/** Each panel's group of panels at one scale: those that share an x or a y range with each
 * other, straight or through others (a sliced axis: all). */
export function linkedPanels(spec: TrellisSpec): number[] {
  const had = known.get(spec.panels);
  if (had) return had;
  const root = spec.panels.map((_, i) => i);
  const find = (i: number): number => {
    while (root[i] !== i) i = root[i] = root[root[i]];
    return i;
  };
  for (const axis of ["x", "y"] as const) {
    const first = new Map<number, number>();
    const sliced = spec[axis].share === "sliced";
    spec.panels.forEach((p, i) => {
      const g = sliced ? 0 : axis === "x" ? p.xg : p.yg;
      const j = first.get(g);
      if (j === undefined) first.set(g, i);
      else root[find(i)] = find(j);
    });
  }
  const out = root.map((_, i) => find(i));
  known.set(spec.panels, out);
  return out;
}

/** The units a pixel that show both ranges whole in `w` by `h` px. */
export function unitsPerPixel(x: Range, y: Range, w: number, h: number): number {
  return Math.max(span(x) / w, span(y) / h);
}

/** Panels' ranges widened about their centres to equal units, the same in the panels of one
 * `link`. */
export function fitEqual(panels: { link: number; x: Range; y: Range; w: number; h: number }[]): { x: Range; y: Range }[] {
  const per = new Map<number, number>();
  for (const p of panels) per.set(p.link, Math.max(per.get(p.link) ?? 0, unitsPerPixel(p.x, p.y, p.w, p.h)));
  return panels.map((p) => ({ x: about(p.x, per.get(p.link)! * p.w), y: about(p.y, per.get(p.link)! * p.h) }));
}

/** A box drawn `dx` by `dy` from (left, top), made the panel's shape about its centre and
 * kept in the panel: what it will show. */
export function equalBox(box: { x: number; y: number; w: number; h: number }, panel: { x: number; y: number; w: number; h: number }): { x: number; y: number; w: number; h: number } {
  const f = Math.min(1, Math.max(box.w / panel.w, box.h / panel.h));
  const w = f * panel.w;
  const h = f * panel.h;
  const within = (at: number, size: number, lo: number, room: number): number => Math.min(Math.max(at - size / 2, lo), lo + room - size);
  return { x: within(box.x + box.w / 2, w, panel.x, panel.w), y: within(box.y + box.h / 2, h, panel.y, panel.h), w, h };
}
