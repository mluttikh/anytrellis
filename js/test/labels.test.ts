import { describe, expect, it } from "vitest";
import type { PanelView } from "../src/core/drawing";
import { END_GAP, endLabels, labelBox, lineGaps, lineLabels, overlap, repel, spread } from "../src/core/labels";
import type { InstanceSet } from "../src/core/renderers/renderer";
import type { LayerData } from "../src/core/scene";

const rect = { x: 0, y: 0, w: 200, h: 100 };

describe("labels at the ends of lines", () => {
  it("moves labels apart and leaves out those too far from their lines", () => {
    const ls = [50, 51, 52, 200].map((y) => ({ y }));
    const kept = spread(ls, 0, 300, 10, 15);
    expect(kept).toEqual([0, 1, 3]); // the third would move 20 px
    const crowd = [95, 95, 95].map((y) => ({ y }));
    for (const i of spread(crowd, 0, 100, 10, 30)) expect(crowd[i].y).toBeLessThanOrEqual(100);
  });

  it("names each series once, at its last point in the rightmost panel", () => {
    // two panels side by side, a series each of two segments in both
    const coords = new Float32Array([0, 0, 1, 1, 1, 1, 2, 0, 0, 1, 1, 2, 1, 2, 2, 2]);
    const colors = new Uint8Array(16).fill(255);
    const layer = {
      spec: { end_labels: { names: ["a", "b"], series: { id: "s", dtype: "uint16", count: 4 }, legend: 0 } },
      endSeries: new Uint16Array([0, 0, 1, 1]),
      coords,
      starts: new Uint32Array([0, 4, 4]),
      set: { colors },
    } as unknown as LayerData;
    const map = (ox: number) => ({ ox, oy: 90, sx: 40, sy: -40 });
    const views = [0, 1].map((p): PanelView => ({ panel: p, rect: { x: p * 300, y: 0, w: 200, h: 100 }, map: map(p * 300 + 10), x: [0, 4], y: [0, 2] }));
    // the second panel's slice: the same instances, shown there too
    (layer as unknown as { starts: Uint32Array }).starts = new Uint32Array([0, 4, 8]);
    (layer as unknown as { coords: Float32Array }).coords = new Float32Array([...coords, ...coords]);
    (layer as unknown as { endSeries: Uint16Array }).endSeries = new Uint16Array([0, 0, 1, 1, 0, 0, 1, 1]);
    const out = endLabels([layer], views, (t) => t.length * 6, 12);
    expect(out.map((e) => [e.text, e.panel]).sort()).toEqual([["a", 1], ["b", 1]]);
    const a = out.find((e) => e.text === "a")!;
    expect(a.ax).toBe(300 + 10 + 2 * 40);
    expect(a.x).toBe(a.ax + END_GAP);
    expect(a.legend).toBe(0);
    const hidden = endLabels([layer], views, (t) => t.length * 6, 12, (_, s) => s === 0);
    expect(hidden.map((e) => e.text)).toEqual(["b"]);
  });
});

describe("labels kept apart (repel)", () => {
  it("places labels right of their point first, then around it, inside the panel", () => {
    const pts = [0, 1, 2, 3].map((i) => ({ index: i, x: 100, y: 50, w: 40 }));
    const placed = repel(pts, 10, rect, 4);
    expect(placed[0]).toEqual({ index: 0, x: 104, y: 50, leader: null });
    expect(placed[1].x).toBe(100 - 4 - 40); // left
    const boxes = placed.map((p) => [p.x, p.y - 5, 40, 10]);
    boxes.forEach((a, i) => {
      for (const b of boxes.slice(i + 1)) expect(a[0] < b[0] + b[2] && b[0] < a[0] + a[2] && a[1] < b[1] + b[3] && b[1] < a[1] + a[3]).toBe(false);
    });
  });

  it("leaves out labels with no room, and draws a line back from farther out", () => {
    const pts = Array.from({ length: 30 }, (_, i) => ({ index: i, x: 100, y: 50, w: 40 }));
    const placed = repel(pts, 10, rect, 4);
    expect(placed.length).toBeGreaterThan(4);
    expect(placed.length).toBeLessThan(30);
    expect(placed.some((p) => p.leader !== null)).toBe(true);
    for (const p of placed) expect(p.x >= 0 && p.x + 40 <= 200 && p.y - 5 >= 0 && p.y + 5 <= 100).toBe(true);
  });
});

/** Lines of values, each a list of points, at px = x, py = 100 - y (in a 200 x 100 panel). */
function valued(...lines: [number, number][][]): { layer: LayerData; view: PanelView } {
  const segs = lines.flatMap((pts, level) => pts.slice(1).map((p, k) => ({ c: [...pts[k], ...p], level })));
  const colors = new Uint8Array(segs.length * 4).fill(255);
  const layer = {
    spec: { opacity: 0.5, line_labels: { names: lines.map((_, i) => `${i * 10}`) } },
    coords: Float64Array.from(segs.flatMap((s) => s.c)),
    starts: Uint32Array.from([0, segs.length]),
    lineSeries: Uint16Array.from(segs.map((s) => s.level)),
    set: { key: "a", version: 1, count: segs.length, coords: Float32Array.from(segs.flatMap((s) => s.c)), colors },
  } as unknown as LayerData;
  return { layer, view: { panel: 0, rect, map: { ox: 0, oy: 100, sx: 1, sy: -1 }, x: [0, 200], y: [0, 100] } as PanelView };
}
const line = (y: number, n = 50): [number, number][] => Array.from({ length: n + 1 }, (_, i) => [(200 * i) / n, y]);
const ring = (r: number, n = 90): [number, number][] => Array.from({ length: n + 1 }, (_, i) => [100 + r * Math.cos((i / n) * 2 * Math.PI), 50 + r * Math.sin((i / n) * 2 * Math.PI)]);
const measure = (t: string): number => t.length * 6;

describe("values written on lines", () => {
  it("writes one on each line with room, turned along it, in its colour", () => {
    const { layer, view } = valued(line(20), [[10, 30], [110, 90]]);
    const labels = lineLabels([layer], view, measure, 12);
    expect(labels.map((l) => l.text).sort()).toEqual(["0", "10"]);
    const flat = labelBox(labels.find((l) => l.text === "0")!, view.map);
    expect(flat.y).toBeCloseTo(80);
    expect(flat.angle).toBeCloseTo(0);
    expect(labelBox(labels.find((l) => l.text === "10")!, view.map).angle).toBeCloseTo(-Math.atan2(60, 100)); // up to the right
    expect(labels[0].alpha).toBe(0.5);
  });

  it("none where lines are too close, too bent or too short", () => {
    const close = valued(line(50), line(53), line(56));
    expect(lineLabels([close.layer], close.view, measure, 12).map((l) => l.text).sort()).toEqual([]);
    const bent = valued(ring(8));
    expect(lineLabels([bent.layer], bent.view, measure, 12)).toEqual([]);
    const short = valued([[50, 50], [62, 50]]);
    expect(lineLabels([short.layer], short.view, measure, 12)).toEqual([]);
  });

  it("covers no other value and no other line, whatever the scale", () => {
    for (const scale of [0.6, 1, 2, 7]) {
      const { layer, view } = valued(...[10, 18, 27, 38, 48].map((r) => ring(r)));
      view.map = { ox: 100 - 100 * scale, oy: 50 + 50 * scale, sx: scale, sy: -scale } as PanelView["map"];
      const boxes = lineLabels([layer], view, measure, 12).map((l) => labelBox(l, view.map));
      boxes.forEach((a, i) => {
        for (const b of boxes.slice(i + 1)) expect(overlap(a, b)).toBe(false);
        expect(a.x > 0 && a.x < 200 && a.y > 0 && a.y < 100).toBe(true);
      });
      if (scale === 1) expect(boxes.length).toBeGreaterThan(1);
    }
  });

  it("opens the line under a value, and nowhere else", () => {
    const { layer, view } = valued([[0, 50], [200, 50]], line(20));
    const box = { x: 100, y: -50, angle: 0, w: 20, h: 10 }; // (px from the set's own origin)
    const cut = lineGaps(layer.set as InstanceSet, 0, layer.set.count, view.map.sx, view.map.sy, [box]);
    expect(cut.count).toBe(layer.set.count + 1);
    expect([...cut.coords.slice(0, 8)]).toEqual([0, 50, 90, 50, 110, 50, 200, 50]);
    const two = lineGaps(layer.set as InstanceSet, 0, 1, 1, -1, [box, { ...box, x: 40 }]);
    expect([...two.coords].filter((_, i) => i % 2 === 0)).toEqual([0, 30, 50, 90, 110, 200]);
  });
});
