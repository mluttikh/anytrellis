// Ticks (ticks.ts) as figure.py places them, on the same cases (tick-cases.json, written by
// tests/test_ticks.py, which checks figure.py on them): Talbot's extended steps, a step of
// the axis's own (`every`), ticks given and the 8 px floor between ticks.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { extendedStep, minorTicks, periodTicks, ticks } from "../src/core/ticks";
import type { AxisKind, TimeEvery } from "../src/core/types";

interface Case {
  kind: AxisKind;
  lo: number;
  hi: number;
  origin: number;
  count: number;
  pixels: number;
  every?: number | TimeEvery;
  given?: [number, string][];
  nth?: number;
  period?: boolean;
  minor?: number | boolean | number[];
  want: [number, string][];
  minors?: number[];
}

const CASES = JSON.parse(readFileSync(join(__dirname, "tick-cases.json"), "utf8")) as Case[];

describe("ticks", () => {
  it("are figure.py's, on every case", () => {
    const wrong = CASES.filter((c) => {
      const place = c.period ? periodTicks : ticks;
      const got = place(c.kind, c.lo, c.hi, c.origin, c.count, null, null, { pixels: c.pixels, every: c.every ?? null, given: c.given ?? null, nth: c.nth ?? null });
      // the same labels at the same places (numpy's log10 and Math.log10 may differ in the last bit)
      const near = (a: number, b: number): boolean => Math.abs(a - b) <= 1e-12 * Math.max(1, Math.abs(a), Math.abs(b));
      if (got.length !== c.want.length || got.some((t, i) => t.label !== c.want[i][1] || !near(t.value, c.want[i][0]))) return true;
      if (c.minor === undefined || !c.minors) return false;
      // minor ticks (axis(minor=)), between the ticks (not the periods)
      const major = ticks(c.kind, c.lo, c.hi, c.origin, c.count, null, null, { pixels: c.pixels, every: c.every ?? null, given: c.given ?? null, nth: c.nth ?? null });
      const minor = minorTicks(c.kind, c.lo, c.hi, c.origin, major, c.pixels, c.minor);
      return minor.length !== c.minors.length || minor.some((v, i) => !near(v, (c.minors as number[])[i]));
    });
    expect(wrong.slice(0, 3)).toEqual([]);
    expect(CASES.length).toBeGreaterThan(500);
  });

  it("step as Talbot et al.'s example does", () => {
    expect(extendedStep(6, 4)).toBe(2);
    expect(ticks("number", 0, 1, 0, 4, null, null, { pixels: 150 }).map((t) => t.label)).toEqual(["0.00", "0.25", "0.50", "0.75", "1.00"]);
  });
});
