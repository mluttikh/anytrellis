import { describe, expect, it } from "vitest";
import { fitted } from "../src/core/fit";

const data = (lo: number, hi: number, base: Partial<{ baseLo: boolean; baseHi: boolean }> = {}) => ({ lo, hi, baseLo: false, baseHi: false, ...base });

describe("a range fitted to its data", () => {
  it("has room at each end, none at a bar's base", () => {
    expect(fitted(data(0, 100))).toEqual([-4, 104]);
    expect(fitted(data(0, 100, { baseLo: true }))).toEqual([0, 104]);
    expect(fitted(data(20, 20))).toEqual([19, 21]);
  });

  it("is at least min_span wide, as scales.py makes it", () => {
    expect(fitted(data(-1e-12, 1e-12), 0.02)).toEqual([-0.01, 0.01]);
    expect(fitted(data(20, 20), 0.5)).toEqual([19.75, 20.25]);
    expect(fitted(data(0, 1e-9, { baseLo: true }), 0.5)).toEqual([0, 0.5]);
    expect(fitted(data(-1e-9, 0, { baseHi: true }), 0.5)).toEqual([-0.5, 0]);
    expect(fitted(data(0, 100), 50)).toEqual([-4, 104]);
  });

  it("has its midpoint in the middle, whatever the data", () => {
    expect(fitted(data(20, 100), 0, 0)).toEqual([-108, 108]);
    expect(fitted(data(0, 100, { baseLo: true }), 0, 0)).toEqual([-108, 108]);
    expect(fitted(data(0, 0), 0.5, 0)).toEqual([-0.25, 0.25]);
    expect(fitted(data(20, 20), 0, 20)).toEqual([19, 21]);
  });
});
