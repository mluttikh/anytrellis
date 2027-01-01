import { describe, expect, it } from "vitest";
import { equalBox, fitEqual, linkedPanels } from "../src/core/equal";
import type { TrellisSpec } from "../src/core/types";

const spec = (groups: [number, number][], share: string = "none"): TrellisSpec =>
  ({ x: { share }, y: {}, panels: groups.map(([xg, yg]) => ({ xg, yg })) }) as unknown as TrellisSpec;

describe("equal units", () => {
  it("widen a range about its centre, and only once", () => {
    const at = { link: 0, w: 200, h: 100 };
    const once = fitEqual([{ ...at, x: [0, 10], y: [0, 10] }]);
    expect(once).toEqual([{ x: [-5, 15], y: [0, 10] }]);
    expect(fitEqual([{ ...at, ...once[0] }])).toEqual(once);
  });

  it("are one scale for linked panels, each its own for the others", () => {
    const p = { w: 100, h: 100, y: [0, 10] as [number, number] };
    const [a, b, c] = fitEqual([
      { ...p, link: 0, x: [0, 10] },
      { ...p, link: 0, x: [0, 20] },
      { ...p, link: 1, x: [0, 10] },
    ]);
    expect(a.x).toEqual([-5, 15]);
    expect(b.y).toEqual([-5, 15]);
    expect(c.x).toEqual([0, 10]);
  });

  it("link panels through the ranges they share", () => {
    const groups = (s: TrellisSpec): number => new Set(linkedPanels(s)).size;
    expect(groups(spec([[0, 0], [1, 0], [0, 1], [1, 1]]))).toBe(1); // a grid, by column and row
    expect(groups(spec([[0, 0], [1, 1]]))).toBe(2);
    expect(groups(spec([[0, 0], [1, 1]], "sliced"))).toBe(1);
  });

  it("draw a zoom box in the panel's shape, kept in the panel", () => {
    const panel = { x: 10, y: 10, w: 200, h: 100 };
    expect(equalBox({ x: 60, y: 40, w: 100, h: 10 }, panel)).toEqual({ x: 60, y: 20, w: 100, h: 50 });
    expect(equalBox({ x: 60, y: 12, w: 100, h: 10 }, panel)).toEqual({ x: 60, y: 10, w: 100, h: 50 });
    expect(equalBox({ x: 10, y: 10, w: 200, h: 3 }, panel)).toEqual(panel);
  });
});
