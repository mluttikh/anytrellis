// Whether a page's code can draw a plot that Python put in it. A site keeps a copy of the
// code (save_bundle), so an old copy can meet newer plots.

/** The plots' data this code reads (plot.py: SPEC_VERSION), and the earliest it still does.
 * 2: compressed in a page (transport.ts: unpack). */
export const SPEC_VERSION = 2;
export const SPEC_OLDEST = 1;

/** Whether version `a` is later than `b` ("0.13.0", "0.13.1.dev2": its numbers). */
export function later(a: string, b: string): boolean {
  const numbers = (v: string): number[] => (/^\d+(\.\d+)*/.exec(v)?.[0] ?? "0").split(".").map(Number);
  const [x, y] = [numbers(a), numbers(b)];
  for (let i = 0; i < Math.max(x.length, y.length); i++) {
    const d = (x[i] ?? 0) - (y[i] ?? 0);
    if (d) return d > 0;
  }
  return false;
}
