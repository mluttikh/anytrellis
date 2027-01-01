// The range an axis takes when fitted to its data in view: padded, and at least as wide as
// `axis(min_span=)`, with `axis(midpoint=)` in its middle (scales.py: _padded, for the ranges a plot starts with).

/** The room past the data at each end, a share of its range. */
const FIT_PAD = 0.04;

/** Data from lo to hi; an end at a bar's base stays. */
export interface Extent {
  lo: number;
  hi: number;
  baseLo: boolean;
  baseHi: boolean;
}

export function fitted(e: Extent, minSpan = 0, midpoint?: number): [number, number] {
  const { lo, hi } = e;
  if (midpoint !== undefined) {
    const reach = Math.max(Math.abs(lo - midpoint), Math.abs(hi - midpoint));
    const half = Math.max(reach * (1 + 2 * FIT_PAD), minSpan / 2) || Math.abs(midpoint) * 0.05 || 1;
    return [midpoint - half, midpoint + half];
  }
  const span = hi - lo;
  const a = e.baseLo ? lo : lo - FIT_PAD * span;
  const b = e.baseHi ? hi : hi + FIT_PAD * span;
  if (b - a < minSpan) {
    if (e.baseLo) return [lo, lo + minSpan];
    if (e.baseHi) return [hi - minSpan, hi];
    const mid = (lo + hi) / 2;
    return [mid - minSpan / 2, mid + minSpan / 2];
  }
  if (span > 0) return [a, b];
  const d = Math.abs(lo) * 0.05 || 1;
  return [lo - d, hi + d];
}
