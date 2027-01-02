import { describe, expect, it, vi } from "vitest";
import { fileName, fontAttributes, paint, SvgContext, svgMessage } from "../src/core/export";
import { crowdedRight, gridAxes, labelEnd } from "../src/core/drawing";
import { type Layout, layout, place, wrapLabel, xLabelMode } from "../src/core/layout";
import { LOOKS, lookOf } from "../src/core/look";
import { pageLabels, pageList, panelOrder } from "../src/core/pages";
import { type Scene, bufferIds, buildScene, hitPoint, pick, yExtent } from "../src/core/scene";
import { BufferStore, embeddedSource, unpack } from "../src/core/transport";
import { LinkGroup, type LinkState, chosenKeys, combinedText, linkHighlight, readLink } from "../src/core/savedlink";
import { markStops, nextStop } from "../src/core/stops";
import { ease, motionFrom, placeBy, tween } from "../src/core/motion";
import { type Brush, FADED, type Highlight, boxMeetsPolygon, brushPanel, brushParts, filled, highlighted, inPolygon, select, selectionColors, selects, simplify, toggleBin, toggleLegend, withLegend, withPart } from "../src/core/selection";
import { KIND_CAPSULE, KIND_POINT, KIND_RECT, KIND_TRAP } from "../src/core/renderers/renderer";
import { ARROW_ANGLE, SHAPES, arrowHeads, arrowLength, dashPieces, shapeCorners, swarm } from "../src/core/channels";
import { drawMarks } from "../src/core/renderers/canvas2d";
import { deviceClip, fitDpr } from "../src/core/renderers/renderer";
import { formatHeight, formatNumber, formatValue, minorTicks, niceStep, ticks } from "../src/core/ticks";
import type { MarkLayerSpec, PanelSpec, PanelStat, Paging, TrellisSpec } from "../src/core/types";

const DAY = 86_400_000;

describe("fitDpr", () => {
  it("draws at the screen's resolution, or as sharp as the canvas may be", () => {
    expect(fitDpr(900, 600, 2, 8192)).toBe(2);
    expect(fitDpr(900, 12_590, 2, 8192) * 12_590).toBeCloseTo(8192);
    expect(fitDpr(9000, 600, 3, 16_384) * 9000).toBeCloseTo(16_384);
    expect(fitDpr(0, 0, 1.5, 8192)).toBe(1.5);
  });
});

describe("ticks", () => {
  it("steps by 1, 2 or 5 times a power of ten", () => {
    expect(niceStep(10, 5)).toBe(2);
    expect(niceStep(1, 4)).toBe(0.2);
    expect(niceStep(700, 5)).toBe(100);
    expect(ticks("number", 0, 10, 0, 5).map((t) => t.value)).toEqual([0, 2, 4, 6, 8, 10]);
  });

  it("labels relative to the origin", () => {
    const t = ticks("number", -1, 1, 1000, 2);
    expect(t.map((x) => x.label)).toEqual(["999", "1000", "1001"]);
  });

  it("formats large numbers with suffixes and minus signs", () => {
    expect(formatNumber(2_500_000, 500_000, 0)).toBe("2.5M");
    expect(formatNumber(-3, 1, 0)).toBe("−3");
    expect(formatNumber(1e-12, 0.1, 1)).toBe("0.0");
  });

  it("puts time ticks on calendar days, weeks starting Monday, and months", () => {
    const origin = Date.UTC(2026, 2, 1);
    const days = ticks("time", 0, 5 * DAY, origin, 5);
    expect(days.map((t) => t.label)).toEqual(["Mar 1", "Mar 2", "Mar 3", "Mar 4", "Mar 5", "Mar 6"]);
    const weeks = ticks("time", 0, 28 * DAY, origin, 4);
    for (const t of weeks) expect(new Date(t.value + origin).getUTCDay()).toBe(1);
    const months = ticks("time", 0, 365 * DAY, Date.UTC(2026, 0, 1), 6);
    expect(months.map((t) => t.label)).toEqual(["2026", "Mar", "May", "Jul", "Sep", "Nov", "2027"]);
  });

  it("takes the nearest time step, and at least two ticks", () => {
    // a week in a small panel: 2-day ticks, not the one weekly tick rounding up gave
    const week = ticks("time", 0, 7 * DAY, Date.UTC(2026, 2, 1), 3);
    expect(week.map((t) => t.label)).toEqual(["Mar 2", "Mar 4", "Mar 6", "Mar 8"]);
    // two days asked for one tick: still two
    expect(ticks("time", 0.3 * DAY, 1.9 * DAY, Date.UTC(2026, 2, 1), 1).length).toBeGreaterThanOrEqual(2);
  });

  it("thins band ticks to fit", () => {
    const levels = Array.from({ length: 12 }, (_, i) => `L${i}`);
    expect(ticks("band", -0.5, 11.5, 0, 12, levels)).toHaveLength(12);
    expect(ticks("band", -0.5, 11.5, 0, 4, levels).map((t) => t.label)).toEqual(["L0", "L3", "L6", "L9"]);
  });

  it("puts log ticks on decades, with 2 and 5 between when they fit", () => {
    const labels = (lo: number, hi: number, count: number) => ticks("log", lo, hi, 0, count).map((t) => t.label);
    expect(labels(0, 3, 5)).toEqual(["1", "10", "100", "1000"]);
    expect(labels(0, 1, 6)).toEqual(["1", "2", "5", "10"]);
    expect(labels(-2, 0, 6)).toEqual(["0.01", "0.02", "0.05", "0.1", "0.2", "0.5", "1"]);
    expect(labels(0, 8, 4)).toEqual(["1", "100", "10000", "1M", "100M"]);
    expect(labels(Math.log10(20), Math.log10(60), 4)).toEqual(["20", "30", "40", "50", "60"]);
    for (const t of ticks("log", Math.log10(20), Math.log10(60), 0, 4)) expect(Number.isFinite(t.value)).toBe(true);
    expect(formatValue("log", 2, 0, 3)).toBe("100");
    // between the labelled decades: the skipped ones, and 2 to 9 times each with room
    const major = ticks("log", 0, 8, 0, 4);
    expect(minorTicks("log", 0, 8, 0, major, 100)).toEqual([1, 3, 5, 7]);
    const fine = minorTicks("log", 0, 1, 0, ticks("log", 0, 1, 0, 6), 400).map((v) => Math.round(10 ** v));
    expect(fine).toEqual([3, 4, 6, 7, 8, 9]);
    expect(minorTicks("number", 0, 1, 0, [], 400)).toEqual([]);
    expect(formatValue("log", Math.log10(1234.5), 0, 0.5)).toBe("1235");
  });

  it("puts sqrt ticks on round values and symlog's on decades either side of 0", () => {
    const labels = (kind: "sqrt" | "symlog", lo: number, hi: number, count: number) => ticks(kind, lo, hi, 0, count).map((t) => t.label);
    // (figure.py: test_sqrt_and_symlog_ticks_as_the_browser_writes_them)
    expect(labels("sqrt", 0, 10, 8)).toEqual(["0", "10", "20", "30", "40", "50", "60", "70", "80", "90", "100"]);
    expect(labels("sqrt", 0, 10, 4)).toEqual(["0", "20", "40", "60", "80", "100"]);
    expect(labels("sqrt", -0.4, 10.4, 5)).toEqual(["0", "20", "40", "60", "80", "100"]);
    expect(labels("symlog", -3.1, 3.1, 8)).toEqual(["−1000", "−100", "−10", "0", "10", "100", "1000"]);
    expect(labels("symlog", 0, 6.1, 6)).toEqual(["0", "100", "10000", "1M"]);
    expect(labels("symlog", -0.2, 0.3, 5)).toEqual(["−0.4", "−0.2", "0.0", "0.2", "0.4", "0.6", "0.8"]);
    for (const t of ticks("sqrt", 0, 10, 0, 8)) expect(t.value).toBeCloseTo(Math.sqrt(Number(t.label)));
    expect(ticks("sqrt", 0, 10, 0, 8, null, ".1f")[1].label).toBe("10.0");
    expect(formatValue("sqrt", 3, 0, 10)).toBe("9");
    expect(formatValue("symlog", -2, 0, 4)).toBe("−99");
    expect(formatHeight("sqrt", 4, 3, 0, 10)).toBe("7");
    expect(formatHeight("number", 4, 3, 0, 10)).toBe("1");
    expect(formatValue("number", 1975, 0, 50)).toBe("1975");
    expect(formatValue("number", 2.5, 0, 10)).toBe("2.5");
    expect(formatValue("number", 2.5e6, 0, 1e7)).toBe("2.5M");
  });

  it("formats values at the precision of the view", () => {
    expect(formatValue("band", 2, 0, 1, ["a", "b", "c"])).toBe("c");
    expect(formatValue("time", DAY / 2, Date.UTC(2026, 0, 1), DAY)).toBe("2026-01-01 12:00");
    expect(formatValue("number", 1.23456, 0, 10)).toBe("1.23");
  });
});

function panel(row: number, col: number, xg = 0, yg = 0): PanelSpec {
  return { row, col, label: "", keys: [], x: [0, 1], y: [0, 1], xg, yg };
}

function spec(panels: PanelSpec[], rows: number, cols: number, kind: "grid" | "wrap" = "wrap"): TrellisSpec {
  return {
    version: 1,
    title: "",
    grid: { kind, rows, cols, row_labels: kind === "grid" ? ["r0", "r1"] : [], col_labels: kind === "grid" ? ["c0", "c1"] : [], row_title: "", col_title: "" },
    panels,
    x: { kind: "number", levels: null, origin: 0, share: "all", title: "" },
    y: { kind: "number", levels: null, origin: 0, share: "all", title: "" },
    layers: [],
    legends: [],
    height: null,
    panel_height: 100,
  };
}

const opts = { width: 600, fontSize: 12, measure: (t: string) => t.length * 7 };

describe("nested strips", () => {
  const keyed = (row: number, col: number, keys: string[]): PanelSpec => ({ ...panel(row, col), keys, label: keys.join(" · ") });

  it("span the columns and rows of a grid sharing a level", () => {
    const s = spec([0, 1, 2].flatMap((c) => [panel(0, c), panel(1, c)]), 2, 3, "grid");
    s.grid = { ...s.grid, col_labels: ["A · x", "A · y", "B · x"], col_keys: [["A", "x"], ["A", "y"], ["B", "x"]], row_labels: ["n · 1", "n · 2"], row_keys: [["n", "1"], ["n", "2"]] };
    const l = layout(s, opts);
    const top = l.strips.filter((t) => t.side === "top");
    const [a, b] = top.filter((t) => t.rect.y === top[0].rect.y);
    expect([a.label, b.label]).toEqual(["A", "B"]);
    const cols = l.panels.filter((p) => p.rect.y === l.panels[0].rect.y).map((p) => p.rect);
    expect(a.rect.x).toBe(cols[0].x);
    expect(a.rect.x + a.rect.w).toBe(cols[1].x + cols[1].w); // A over its two columns
    expect(top.filter((t) => t.rect.y > a.rect.y).map((t) => t.label)).toEqual(["x", "y", "x"]);
    const right = l.strips.filter((t) => t.side === "right");
    const outer = right.filter((t) => t.label === "n");
    expect(outer).toHaveLength(1); // n over both rows, outermost on the right
    expect(Math.min(...right.map((t) => t.rect.x))).toBeLessThan(outer[0].rect.x);
    expect(right.filter((t) => t.label !== "n").map((t) => t.label)).toEqual(["1", "2"]);
    // joined: a strip a column and a row, as before
    s.grid.strips = "joined";
    const j = layout(s, opts);
    expect(j.strips.map((t) => t.label)).toEqual(["A · x", "A · y", "B · x", "n · 1", "n · 2"]);
    expect(l.panels[0].rect.y).toBeGreaterThan(j.panels[0].rect.y); // two strips high
  });

  it("span a wrap's panels side by side in a row", () => {
    const s = spec([keyed(0, 0, ["north", "a"]), keyed(0, 1, ["north", "b"]), keyed(0, 2, ["south", "a"]), keyed(1, 0, ["south", "b"])], 2, 3);
    const l = layout(s, opts);
    expect(l.panels.map((p) => p.label)).toEqual(["a", "b", "a", "b"]);
    expect(l.strips.map((t) => t.label)).toEqual(["north", "south", "south"]);
    const north = l.strips[0].rect;
    expect(north.x + north.w).toBe(l.panels[1].rect.x + l.panels[1].rect.w);
    expect(north.y + north.h + 1).toBe(l.panels[0].strip!.y); // over the panels' own strips
    s.grid.strips = "joined";
    expect(layout(s, opts).panels.map((p) => p.label)).toEqual(["north · a", "north · b", "south · a", "south · b"]);
  });
});

describe("a grid's blank cells and panels' own strips", () => {
  // a triangle: (0,0) (0,1) over (1,1), the cell below (0,0) left out (empty="blank")
  const triangle = (): TrellisSpec => spec([panel(0, 0), panel(0, 1), panel(1, 1)], 2, 2, "grid");

  it("draws both axes into a blank cell, the x labels short of the y labels", () => {
    const l = layout(triangle(), opts);
    const [corner, , diagonal] = l.panels;
    expect([corner.showX, diagonal.showY]).toEqual([true, true]);
    expect(diagonal.rect.x).toBe(l.panels[1].rect.x); // no gutter: the labels go in the cell
    expect(crowdedRight(l, corner)).toBe(false);
    expect(labelEnd(l, corner)).toBe(diagonal.yAxis!.x - 6); // "10" over "4": not drawn
    expect(labelEnd(l, diagonal)).toBe(Infinity);
  });

  it("gives each panel a strip of its own naming it, and no others", () => {
    const s = triangle();
    s.grid.strip_label = true;
    s.panels = s.panels.map((p, i) => ({ ...p, keys: ["r", String(i)], strip: `step ${i}` }));
    const l = layout(s, opts);
    expect(l.strips).toEqual([]);
    expect(l.panels.map((b) => b.label)).toEqual(["step 0", "step 1", "step 2"]);
    for (const b of l.panels) expect(b.strip!.y + b.strip!.h + 1).toBe(b.rect.y);
    // the x labels of the panel above the blank cell: short of the strip right of it
    const [corner, , diagonal] = l.panels;
    expect(labelEnd(l, corner)).toBe(diagonal.strip!.x - 6);
    // opened: its own strip's text too
    expect(layout(s, { ...opts, focused: 2 }).panels[0].label).toBe("step 2");
  });

  it("pages a grid with the same blank cells on every page, so turning them moves nothing", () => {
    const s = spec([panel(0, 0), panel(0, 1), panel(1, 1), panel(0, 0), panel(0, 1), panel(1, 1)], 2, 2, "grid");
    s.pages = { rows: 2, cols: 2, stats: [], grid: true, groups: [0, 0, 0, 1, 1, 1], levels: ["a", "b"] };
    const [a, b] = [[0, 1, 2], [3, 4, 5]].map((page) => layout(s, { ...opts, page }));
    expect(b.panels.map((p) => p.index)).toEqual([3, 4, 5]);
    expect(b.panels.map((p) => p.rect)).toEqual(a.panels.map((p) => p.rect));
    expect(labelEnd(b, b.panels[0])).toBe(b.panels[2].yAxis!.x - 6); // the blank cell's axes
  });
});

describe("layout", () => {
  it("labels only the outer panels when scales are shared", () => {
    const l = layout(spec([panel(0, 0), panel(0, 1), panel(1, 0), panel(1, 1)], 2, 2), opts);
    expect(l.panels.map((p) => p.showX)).toEqual([false, false, true, true]);
    expect(l.panels.map((p) => p.showY)).toEqual([true, false, true, false]);
    expect(l.yAxisWidth[1]).toBe(0);
  });

  it("labels every panel when scales are free", () => {
    const l = layout(spec([panel(0, 0, 0, 0), panel(0, 1, 1, 1), panel(1, 0, 2, 2), panel(1, 1, 3, 3)], 2, 2), opts);
    expect(l.panels.every((p) => p.showX && p.showY)).toBe(true);
  });

  it("labels the x axis of a panel above an empty cell of a wrap", () => {
    const l = layout(spec([panel(0, 0), panel(0, 1), panel(0, 2), panel(1, 0)], 2, 3), opts);
    expect(l.panels.map((p) => p.showX)).toEqual([false, true, true, true]);
  });

  it("draws that axis into the empty cell, keeping the rows evenly spaced", () => {
    const full = layout(spec([panel(0, 0), panel(0, 1), panel(0, 2), panel(1, 0), panel(1, 1), panel(1, 2)], 2, 3), opts);
    const l = layout(spec([panel(0, 0), panel(0, 1), panel(0, 2), panel(1, 0)], 2, 3), opts);
    expect(l.panels[3].rect.y).toBe(full.panels[3].rect.y);
    expect(l.height).toBe(full.height);
    // the axis fits in the space the empty cell leaves
    const above = l.panels[2].rect;
    expect(l.panels[3].strip!.y + l.panels[3].rect.h - (above.y + above.h)).toBeGreaterThan(l.xAxisHeight);
  });

  it("knows where x labels would run into the next panel's", () => {
    // a wrap's bottom row: each x axis next to another; the last panel's has room on its right
    const l = layout(spec([panel(0, 0), panel(0, 1), panel(0, 2)], 1, 3), opts);
    expect(l.panels.map((b) => crowdedRight(l, b))).toEqual([true, true, false]);
    // free y scales: the next panel's y axis between them, so room enough
    const free = layout(spec([panel(0, 0, 0, 0), panel(0, 1, 1, 1)], 1, 2), opts);
    expect(free.panels.map((b) => crowdedRight(free, b))).toEqual([false, false]);
    // over a wrap's empty cells: the axes drawn into them, the last row's alone
    const wrap = layout(spec([panel(0, 0), panel(0, 1), panel(0, 2), panel(1, 0)], 2, 3), opts);
    const drawn = wrap.panels.filter((b) => b.showX);
    expect(drawn.map((b) => b.index)).toEqual([1, 2, 3]);
    expect(drawn.map((b) => crowdedRight(wrap, b))).toEqual([true, false, false]);
  });

  it("gives the legend a wrap's empty cells, below the axes drawn into them", () => {
    const l = layout(spec([panel(0, 0), panel(0, 1), panel(0, 2), panel(1, 0)], 2, 3), opts);
    const spare = l.spare!;
    const [, b, c, d] = l.panels.map((p) => p.rect);
    expect(spare.x).toBeGreaterThan(d.x + d.w);
    expect(spare.x + spare.w).toBe(c.x + c.w);
    expect(spare.y).toBeGreaterThanOrEqual(b.y + b.h + l.xAxisHeight);
    expect(spare.y + spare.h).toBe(d.y + d.h);
    const full = layout(spec([panel(0, 0), panel(0, 1), panel(1, 0), panel(1, 1)], 2, 2), opts);
    expect(full.spare).toBeNull();
    expect(layout(spec([panel(0, 0), panel(1, 1)], 2, 2, "grid"), opts).spare).toBeNull();
  });

  it("puts y labels into an empty cell on the left, with no gutter", () => {
    const l = layout(spec([panel(0, 0), panel(0, 1), panel(1, 1)], 2, 2, "grid"), opts);
    expect(l.panels.map((p) => p.showY)).toEqual([true, false, true]);
    expect(l.yAxisWidth[1]).toBe(0);
  });

  it("fits the panels in the width, with equal sizes and no overlap", () => {
    const l = layout(spec([panel(0, 0), panel(0, 1), panel(1, 0), panel(1, 1)], 2, 2, "grid"), opts);
    const [a, b, c] = l.panels.map((p) => p.rect);
    expect(a.w).toBe(b.w);
    expect(a.h).toBe(100);
    expect(b.x).toBeGreaterThanOrEqual(a.x + a.w);
    expect(c.y).toBeGreaterThanOrEqual(a.y + a.h);
    expect(l.strips.filter((s) => s.side === "right")).toHaveLength(2);
    const right = Math.max(...l.strips.map((s) => s.rect.x + s.rect.w));
    expect(right).toBeLessThanOrEqual(600);
    expect(l.height).toBeGreaterThan(c.y + c.h);
  });

  it("knows where each axis is drawn, for zooming one axis there", () => {
    const l = layout(spec([panel(0, 0), panel(0, 1), panel(1, 0), panel(1, 1)], 2, 2), opts);
    const [a, , c] = l.panels;
    expect(a.xAxis).toBeNull(); // shared x: only the bottom row draws it
    expect(c.xAxis).toEqual({ x: c.rect.x, y: c.rect.y + c.rect.h, w: c.rect.w, h: l.xAxisHeight });
    expect(a.yAxis!.x + a.yAxis!.w).toBe(a.rect.x);
    expect(a.yAxis!.w).toBeGreaterThan(0);
    expect(l.panels[1].yAxis).toBeNull();
    const one = layout(spec([panel(0, 0), panel(0, 1)], 1, 2), { ...opts, focused: 1 });
    expect(one.panels[0].xAxis).not.toBeNull();
    expect(one.panels[0].yAxis).not.toBeNull();
  });

  it("puts a strip over every panel of a wrap", () => {
    const l = layout(spec([panel(0, 0), panel(0, 1)], 1, 2), opts);
    for (const p of l.panels) expect(p.strip!.y + p.strip!.h).toBeLessThanOrEqual(p.rect.y);
  });

  it("makes room for the y labels a tall panel draws", () => {
    // 5 ticks over 0-4.2G step by 1G (labels 1.0G); a 300 px panel draws 8, by 0.5G: 500M
    const tall = (s: TrellisSpec) => ({ ...s, panel_height: 300, panels: s.panels.map((q) => ({ ...q, y: [0, 4.2e9] as [number, number] })) });
    const widest = (h: number) => Math.max(...ticks("number", 0, 4.2e9, 0, Math.floor(h / 36)).map((t) => t.label.length * 7));
    const l = layout(tall(spec([panel(0, 0), panel(0, 1)], 1, 2)), opts);
    expect(l.panels[0].rect.h).toBe(300);
    expect(l.yAxisWidth[0]).toBeGreaterThanOrEqual(widest(300) + 4);
    const one = layout(tall(spec([panel(0, 0), panel(0, 1)], 1, 2)), { ...opts, focused: 0, height: 600 });
    expect(one.yAxisWidth[0]).toBeGreaterThanOrEqual(widest(one.panels[0].rect.h) + 4);
  });
});

function layer(type: MarkLayerSpec["type"], coords: number[], kind: number, halfWidth: number, context = false) {
  const n = coords.length / 4;
  return {
    spec: { type, context } as MarkLayerSpec,
    index: 0,
    coords: new Float64Array(coords),
    starts: new Uint32Array([0, n]),
    set: { key: "k", version: 1, count: n, coords: new Float32Array(coords), colors: new Uint8Array(n * 4) },
    codes: null,
    link: null as Uint32Array | null,
    groups: null as Uint32Array | null,
    tipRows: null as Uint32Array | null,
    base: null as Float64Array | null,
    kind,
    halfWidth,
  };
}

describe("pick", () => {
  const map = { sx: 10, ox: 0, sy: -10, oy: 100 }; // x px = 10x, y px = 100 - 10y

  it("finds the nearest point within the radius", () => {
    const scene = { layers: [layer("points", [1, 1, 1, 1, 5, 5, 5, 5], KIND_CAPSULE, 2)] } as unknown as Scene;
    expect(pick(scene, 0, map, 52, 50, 4)?.instance).toBe(1);
    expect(pick(scene, 0, map, 30, 30, 4)).toBeNull();
  });

  it("is inside a bar, and skips context layers", () => {
    const bars = layer("bars", [0, 0, 2, 5], KIND_RECT, 0);
    const context = layer("points", [1, 2, 1, 2], KIND_CAPSULE, 3, true);
    const scene = { layers: [bars, context] } as unknown as Scene;
    const hit = pick(scene, 0, map, 10, 80, 4)!;
    expect(hit.layer).toBe(bars);
    expect(hit.distance).toBe(0);
  });

  describe("over and under filled marks", () => {
    // a tile from (0, 0) to (10, 10), and a point of radius 3 px at (5, 5): pixel (50, 50)
    const tile = (alpha: number, opacity = 1) => {
      const l = layer("rect", [0, 0, 10, 10], KIND_RECT, 0);
      l.spec.opacity = opacity;
      l.set.colors[3] = alpha;
      return l;
    };
    const point = () => layer("points", [5, 5, 5, 5], KIND_CAPSULE, 3);
    const at = (layers: unknown[], px: number, py: number, skip?: Parameters<typeof pick>[6]) => pick({ layers } as unknown as Scene, 0, map, px, py, 10, skip);

    it("a point is found on top of a tile, on it or 3 px from its edge", () => {
      const [under, dot] = [tile(255), point()];
      expect(at([under, dot], 52, 51)?.layer).toBe(dot);
      expect(at([under, dot], 55.9, 50)?.layer).toBe(dot);
      expect(at([under, dot], 56.1, 50)?.layer).toBe(under); // near it: the tile's value
    });

    it("and under one that it shows through, not under a solid one", () => {
      const dot = point();
      for (const clear of [tile(255, 0.25), tile(60)]) expect(at([dot, clear], 52, 51)?.layer).toBe(dot);
      const cover = tile(255);
      expect(at([dot, cover], 52, 51)?.layer).toBe(cover);
      expect(at([dot, cover, tile(60)], 52, 51)?.layer).not.toBe(dot);
    });

    it("the topmost of two filled marks", () => {
      const [a, b] = [tile(60), tile(60)];
      expect(at([a, b], 20, 20)?.layer).toBe(b);
    });

    it("a line over a tile only where the pointer is on it", () => {
      const line = layer("line", [4, 5, 6, 5], KIND_CAPSULE, 1);
      const under = tile(255);
      expect(at([under, line], 46, 53)?.layer).toBe(line);
      expect(at([under, line], 46, 55)?.layer).toBe(under);
      expect(at([line], 46, 55)?.layer).toBe(line); // with nothing under it: near is enough
    });

    it("a point the pointer is in, before a line passing closer by", () => {
      const line = layer("line", [5.2, 4.9, 9, 4.9], KIND_CAPSULE, 1);
      const dot = point();
      expect(at([dot, line], 52, 51)?.layer).toBe(dot);
      const through = layer("line", [5, 5, 9, 5], KIND_CAPSULE, 1); // its own point: the one on top
      expect(at([dot, through], 51, 50)?.layer).toBe(through);
      expect(at([through, dot], 51, 50)?.layer).toBe(dot);
    });

    it("passes over marks not shown", () => {
      const [dot, other] = [point(), point()];
      expect(at([dot, other], 50, 50, (l) => l === (other as unknown))?.layer).toBe(dot);
      const cover = tile(255);
      expect(at([dot, cover], 50, 50, (l) => l === (cover as unknown))?.layer).toBe(dot);
    });
  });

  it("follows a step line's levels and shows the point each starts at", () => {
    // step="post" through (0, 1), (1, 2), (3, 5): levels, risers and the last point
    const steps = layer("line", [0, 1, 1, 1, 1, 2, 3, 2, 1, 2, 1, 1, 3, 5, 3, 2, 3, 5, 3, 5], KIND_CAPSULE, 1);
    steps.spec.step = "post";
    const scene = { layers: [steps] } as unknown as Scene;
    const level = pick(scene, 0, map, 25, 80, 4)!; // x 2.5 on the level at 2
    expect(level.instance).toBe(1);
    expect(hitPoint(level, map, 25, 80)).toEqual({ x: 1, y: 2, y0: 0 });
    const end = pick(scene, 0, map, 9, 87, 4)!; // by the riser at x 1: the level at 1
    expect(end.instance).toBe(0);
    expect(hitPoint(end, map, 9, 87)).toEqual({ x: 0, y: 1, y0: 0 }); // its point, not its end
    expect(pick(scene, 0, map, 30, 65, 4)).toBeNull(); // half way up the riser at x 3
    const last = pick(scene, 0, map, 30, 50, 4)!;
    expect(hitPoint(last, map, 30, 50)).toEqual({ x: 3, y: 5, y0: 0 });
  });
});

describe("yExtent", () => {
  it("clips a line to the x window, at its y there", () => {
    // a segment from (0, 0) to (10, 10), and one from (10, 10) to (20, 0)
    const line = layer("line", [0, 0, 10, 10, 10, 10, 20, 0], KIND_CAPSULE, 1);
    const scene = { layers: [line] } as unknown as Scene;
    expect(yExtent(scene, 0, 2, 5)).toMatchObject({ lo: 2, hi: 5 });
    expect(yExtent(scene, 0, 5, 15)).toMatchObject({ lo: 5, hi: 10 });
    expect(yExtent(scene, 0, 30, 40)).toBeNull();
  });

  it("keeps bars' base, and skips context layers", () => {
    const bars = layer("bars", [0, 0, 2, 5, 4, 0, 6, 3], KIND_RECT, 0);
    const context = layer("points", [5, 100, 5, 100], KIND_CAPSULE, 3, true);
    const scene = { layers: [bars, context] } as unknown as Scene;
    expect(yExtent(scene, 0, 3, 7)).toEqual({ lo: 0, hi: 3, baseLo: true, baseHi: false });
  });

  it("reads only an area's base as y: not a point's shape and size, or a segment's width", () => {
    // points at y 50 and 60 with shapes 6 and sizes 0.5; a line at y 40 with widths 0.2
    const points = layer("points", [1, 50, 1, 50, 2, 60, 2, 60], KIND_POINT, 4);
    points.set = { ...points.set, base: new Float32Array([6, 0.5, 6, 0.5]) } as typeof points.set;
    const line = layer("line", [0, 40, 3, 40], KIND_CAPSULE, 2);
    line.set = { ...line.set, base: new Float32Array([0, 0.2]) } as typeof line.set;
    const scene = { layers: [points, line], baseY: [0] } as unknown as Scene;
    expect(yExtent(scene, 0, 0, 3)).toMatchObject({ lo: 40, hi: 60 });
  });
});

describe("select", () => {
  it("selects points inside, segments with an end inside, bars overlapping", () => {
    const points = layer("points", [1, 1, 1, 1, 5, 5, 5, 5], KIND_CAPSULE, 2);
    const line = layer("line", [0, 0, 2, 2, 2, 2, 9, 9], KIND_CAPSULE, 1);
    const bars = layer("bars", [3, 0, 4, 8], KIND_RECT, 0);
    const scene = { layers: [points, line, bars] } as unknown as Scene;
    const s = select(scene, { x: [0.5, 3.5], y: null });
    expect([...s.masks[0]!]).toEqual([1, 0]);
    expect([...s.masks[1]!]).toEqual([1, 1]); // the second segment starts at x = 2
    expect([...s.masks[2]!]).toEqual([1]);
    expect(s.selected).toBe(4);
    expect(s.total).toBe(5);
    expect(select(scene, { x: [6, 7], y: [6, 7] }).selected).toBe(0);
  });

  it("grows by link keys across layers, and skips context", () => {
    const a = { ...layer("points", [1, 1, 1, 1, 5, 5, 5, 5], KIND_CAPSULE, 2), link: new Uint32Array([7, 8]) };
    const b = { ...layer("points", [9, 9, 9, 9], KIND_CAPSULE, 2), link: new Uint32Array([7]) };
    const context = layer("points", [1, 1, 1, 1], KIND_CAPSULE, 2, true);
    const scene = { layers: [a, b, context] } as unknown as Scene;
    const s = select(scene, { x: [0, 2], y: null });
    expect([...s.masks[0]!]).toEqual([1, 0]);
    expect([...s.masks[1]!]).toEqual([1]); // key 7, far from the brush
    expect(s.masks[2]).toBeNull();
  });

  it("in one panel, selects there and the link follows the keys into the others", () => {
    // panel 0: keys 7 (x 1) and 8 (x 5); panel 1: keys 7 (x 1) and 8 (x 9)
    const l = { ...layer("points", [1, 1, 1, 1, 5, 5, 5, 5, 1, 1, 1, 1, 9, 9, 9, 9], KIND_CAPSULE, 2), link: new Uint32Array([7, 8, 7, 8]) };
    l.starts = new Uint32Array([0, 2, 4]);
    const scene = { layers: [l] } as unknown as Scene;
    expect([...select(scene, { x: [4, 10], y: null, panel: 1 }).masks[0]!]).toEqual([0, 1, 0, 1]);
    expect([...select(scene, { x: [4, 10], y: null }).masks[0]!]).toEqual([0, 1, 0, 1]);
    const unlinked = { ...l, link: null };
    expect([...select({ layers: [unlinked] } as unknown as Scene, { x: [4, 10], y: null, panel: 1 }).masks[0]!]).toEqual([0, 0, 0, 1]);
  });

  it("selects a box whole: what meets its body selects its lines, in its family only", () => {
    // two boxes: bodies at x 0..1 and 2..3; their whiskers (lines) above, at x 0.5 and 2.5
    const body = { ...layer("rect", [0, 1, 1, 2, 2, 1, 3, 2], KIND_RECT, 0), groups: new Uint32Array([0, 1]) };
    body.spec = { ...body.spec, family: 4 };
    const lines = { ...layer("line", [0.5, 2, 0.5, 5, 2.5, 2, 2.5, 5], KIND_CAPSULE, 1), groups: new Uint32Array([0, 1]) };
    lines.spec = { ...lines.spec, family: 4 };
    const other = { ...layer("line", [2.5, 4, 2.5, 5], KIND_CAPSULE, 1), groups: new Uint32Array([0]) };
    other.spec = { ...other.spec, family: 9 };
    const scene = { layers: [body, lines, other] } as unknown as Scene;
    const s = select(scene, { x: [2.2, 2.8], y: [1.2, 1.5] }); // inside the second body only
    expect([...s.masks[0]!]).toEqual([0, 1]);
    expect([...s.masks[1]!]).toEqual([0, 1]); // its whisker, though no end is in the brush
    expect([...s.masks[2]!]).toEqual([0]); // another family's group 0: not selected
  });

  it("fades the rest and draws the selected on top", () => {
    const l = layer("points", [1, 1, 1, 1, 5, 5, 5, 5], KIND_CAPSULE, 2);
    l.set.colors.set([10, 20, 30, 200, 40, 50, 60, 255]);
    const { dim, hi } = selectionColors(l as never, new Uint8Array([0, 1]), null);
    expect(dim[3]).toBe(Math.round(200 * FADED));
    expect([...hi]).toEqual([0, 0, 0, 0, 40, 50, 60, 255]);
  });
});

describe("legend entries", () => {
  // points coloured by legend 0: levels 0, 1, 2; a plain line; a layer coloured by legend 1
  const coloured = () => {
    const points = { ...layer("points", [1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3], KIND_CAPSULE, 2), codes: new Uint16Array([0, 1, 2]) };
    points.spec = { ...points.spec, color: { legend: 0 } } as MarkLayerSpec;
    const plain = layer("line", [0, 0, 9, 9], KIND_CAPSULE, 1);
    plain.spec = { ...plain.spec, color: { legend: null } } as MarkLayerSpec;
    const other = { ...layer("points", [1, 1, 1, 1], KIND_CAPSULE, 2), codes: new Uint16Array([1]) };
    other.spec = { ...other.spec, color: { legend: 1 } } as MarkLayerSpec;
    return { spec: { legends: [{}, {}] }, layers: [points, plain, other] } as unknown as Scene;
  };

  it("select the marks of their colours, and with a range only those in it", () => {
    const s = select(coloured(), { x: null, y: null, legend: { index: 0, levels: [1, 2] } });
    expect([...s.masks[0]!]).toEqual([0, 1, 1]);
    expect([...s.masks[1]!]).toEqual([0]); // no colour column: faded
    expect([...s.masks[2]!]).toEqual([0]); // another legend's colours: faded
    const both = select(coloured(), { x: [2.5, 9], y: null, legend: { index: 0, levels: [1, 2] } });
    expect([...both.masks[0]!]).toEqual([0, 0, 1]);
  });

  it("a number colour's range: the marks of values in it", () => {
    const scene = coloured();
    const points = scene.layers[0] as unknown as { values: Float64Array | null; codes: Uint16Array | null };
    points.values = new Float64Array([0.5, 1.5, 2.5]);
    points.codes = null;
    const s = select(scene, { x: null, y: null, legend: { index: 0, levels: [], range: [2, 1] } });
    expect([...s.masks[0]!]).toEqual([0, 1, 0]); // either way round
    expect([...s.masks[1]!]).toEqual([0]); // no colour column: faded
    expect([...s.masks[2]!]).toEqual([0]); // another legend's colours: faded
    expect(selects({ x: null, y: null, legend: { index: 0, levels: [], range: [1, 2] } })).toBe(true);
  });

  it("values of 32 bits: the range's ends are rounded as they are, and stay in it", () => {
    const scene = coloured();
    const points = scene.layers[0] as unknown as { values: Float32Array; codes: Uint16Array | null };
    points.values = new Float32Array([0.1, 0.2, 0.7]);
    points.codes = null;
    const s = select(scene, { x: null, y: null, legend: { index: 0, levels: [], range: [0.2, 0.7] } });
    expect([...s.masks[0]!]).toEqual([0, 1, 1]);
  });

  it("a stepped scale's range: up to the next step's edge, which is that step's", () => {
    const scene = coloured();
    const points = scene.layers[0] as unknown as { values: Float64Array | null; codes: Uint16Array | null };
    points.values = new Float64Array([0.2, 0.3, 0.4]);
    points.codes = null;
    const of = (range: [number, number]) => [...select(scene, { x: null, y: null, legend: { index: 0, levels: [], range } }).masks[0]!];
    expect(of([0.2, 0.3])).toEqual([1, 1, 0]); // a gradient: both ends
    (scene.spec.legends[0] as { breaks?: number[] }).breaks = [0.2, 0.3, 0.4];
    expect(of([0.2, 0.3])).toEqual([1, 0, 0]);
    expect(of([0.3, 0.4])).toEqual([0, 1, 1]); // the last step holds its edge
    expect(of([0.3, 0.3])).toEqual([0, 1, 0]); // one value
  });

  it("a range with no end: the values beyond a scale's limits, not the missing ones", () => {
    const scene = coloured();
    const points = scene.layers[0] as unknown as { values: Float64Array | null; codes: Uint16Array | null };
    points.values = new Float64Array([-9, 9, Number.NaN]);
    points.codes = null;
    const of = (range: [number | null, number | null]) => [...select(scene, { x: null, y: null, legend: { index: 0, levels: [], range } }).masks[0]!];
    expect(of([1, null])).toEqual([0, 1, 0]);
    expect(of([null, 1])).toEqual([1, 0, 0]);
    expect(of([null, null])).toEqual([1, 1, 0]);
  });

  it("toggle a bin: an end bin of a scale with limits has no end", () => {
    const lg = { title: "v", kind: "bins" as const, colors: [], breaks: [-2, -1, 1, 2], open: [true, true] as [boolean, boolean] };
    expect(toggleBin(null, lg, 2, false)).toEqual([1, null]);
    expect(toggleBin([1, null], lg, 2, false)).toBeNull();
    expect(toggleBin([1, null], lg, 1, true)).toEqual([-1, null]);
    expect(toggleBin([1, null], lg, 0, true)).toEqual([null, null]);
    expect(toggleBin(null, { ...lg, open: undefined }, 2, false)).toEqual([1, 2]);
  });

  it("toggle: a click picks one (again: none), Shift adds and takes away", () => {
    expect(toggleLegend(null, 0, 2, false)).toEqual({ index: 0, levels: [2] });
    expect(toggleLegend({ index: 0, levels: [2] }, 0, 2, false)).toBeNull();
    expect(toggleLegend({ index: 0, levels: [2] }, 0, 1, true)).toEqual({ index: 0, levels: [1, 2] });
    expect(toggleLegend({ index: 0, levels: [1, 2] }, 0, 1, true)).toEqual({ index: 0, levels: [2] });
    expect(toggleLegend({ index: 0, levels: [1, 2] }, 1, 0, true)).toEqual({ index: 1, levels: [0] }); // another legend
    expect(selects({ x: null, y: null, legend: { index: 0, levels: [] } })).toBe(false);
    expect(selects({ x: null, y: null, legend: { index: 0, levels: [0] } })).toBe(true);
  });
});

describe("a linked plot's highlight", () => {
  it("selects the masked marks and fills bars to their share", () => {
    const points = { ...layer("points", [1, 1, 1, 1, 5, 5, 5, 5], KIND_CAPSULE, 2), index: 0 };
    const bars = { ...layer("bars", [0, 0, 1, 10, 1, 0, 2, 4], KIND_RECT, 0), index: 2 };
    const scene = { layers: [points, bars] } as unknown as Scene;
    const h = highlighted(scene, { layers: [{ mask: new Uint8Array([0, 1]) }, null, { fraction: new Float32Array([0.25, 0]) }] });
    expect([...h!.selection.masks[0]!]).toEqual([0, 1]);
    expect([...h!.selection.masks[1]!]).toEqual([1, 0]);
    expect(h!.selection.selected).toBe(2);
    expect([...filled(bars.set.coords, h!.fractions[1]!)]).toEqual([0, 0, 1, 2.5, 1, 0, 2, 0]);
  });

  it("leaves out what no longer fits the layers (an older spec)", () => {
    const points = layer("points", [1, 1, 1, 1], KIND_CAPSULE, 2);
    const scene = { layers: [points] } as unknown as Scene;
    expect(highlighted(scene, { layers: [{ mask: new Uint8Array([1, 1, 1]) }] })).toBeNull();
    expect(highlighted(scene, { layers: [null] })).toBeNull();
  });

  it("leaves a layer in detail alone when the mask is for other data", () => {
    const points = layer("points", [1, 1, 1, 1], KIND_CAPSULE, 2);
    points.spec = { ...points.spec, coords: { id: "detail" } } as MarkLayerSpec;
    const scene = { layers: [points] } as unknown as Scene;
    expect(highlighted(scene, { layers: [{ mask: new Uint8Array([1]), of: "start" }] })).toBeNull();
    expect(highlighted(scene, { layers: [{ mask: new Uint8Array([1]), of: "detail" }] })!.selection.selected).toBe(1);
  });
});

describe("layers in detail", () => {
  const ref = (id: string, dtype: "float64" | "uint32", count: number, components = 1) => ({ id, dtype, count, components, byteLength: 0 });
  const line = (id: string, n: number): MarkLayerSpec =>
    ({
      type: "line",
      name: "line",
      count: n,
      coords: ref(id, "float64", n, 4),
      starts: ref(`${id}-starts`, "uint32", 2),
      color: { rgba: null, solid: [0, 0, 0, 255], codes: null, legend: null },
      width: 1,
      size: 1,
      opacity: 1,
      tooltip: false,
      context: false,
    }) as MarkLayerSpec;
  const source = (layers: MarkLayerSpec[]) => {
    const data = new Map<string, ArrayBuffer>();
    for (const l of layers) {
      data.set(l.coords.id, new Float64Array(l.count * 4).fill(1).buffer);
      data.set(l.starts.id, new Uint32Array([0, l.count]).buffer);
    }
    return { has: (id: string) => data.has(id), get: (id: string) => data.get(id)!, ensure: async () => {} };
  };
  const spec = (layers: MarkLayerSpec[]) => ({ panels: [{ ...panel(0, 0), x: [0, 1], y: [0, 1] }], layers }) as unknown as TrellisSpec;

  it("puts a grid of tiles together from its columns and rows", () => {
    const part = (id: string, dtype: string, count: number, components = 1) => ({ id, dtype, count, components, byteLength: 0 });
    const tiles = {
      ...line("unused", 3),
      type: "rect",
      coords: { id: "g", dtype: "float64", count: 3, components: 4, x: { ends: part("xe", "float64", 2, 2), at: part("xa", "uint8", 3) }, y: { ends: part("ye", "float64", 2, 2), at: part("ya", "uint16", 3) } },
    } as unknown as MarkLayerSpec;
    const data: Record<string, ArrayBuffer> = {
      xe: new Float64Array([0, 1, 1, 3]).buffer,
      xa: new Uint8Array([0, 1, 1]).buffer,
      ye: new Float64Array([5, 6, 6, 7]).buffer,
      ya: new Uint16Array([0, 0, 1]).buffer,
      "unused-starts": new Uint32Array([0, 3]).buffer,
    };
    const all = spec([tiles]);
    expect(bufferIds(all).sort()).toEqual(Object.keys(data).sort());
    const scene = buildScene(all, { has: (id) => id in data, get: (id) => data[id], ensure: async () => {} });
    expect([...scene.layers[0].coords]).toEqual([0, 5, 1, 6, 1, 5, 3, 6, 1, 6, 3, 7]);
    expect(scene.layers[0].set.key).toContain("g");
  });

  it("rebuilds only the layers that changed", () => {
    const a = line("a", 3);
    const b = line("b", 5);
    const first = buildScene(spec([a, b]), source([a, b]));
    const b2 = line("b2", 2);
    const next = buildScene(spec([a, b2]), source([a, b, b2]), first);
    expect(next.layers[0]).toBe(first.layers[0]);
    expect(next.layers[1]).not.toBe(first.layers[1]);
    expect(next.layers[1].set.count).toBe(2);
  });

  it("forgets the buffers drawn no more, not those on their way", () => {
    const store = new BufferStore(() => {});
    const put = (id: string) => store.receive({ type: "put", id, chunk: 0, chunks: 1, offset: 0, byteLength: 4 }, new Uint8Array(4));
    put("old");
    put("kept");
    void store.ensure(["coming"]);
    store.prune(new Set(["kept"]));
    expect([store.has("old"), store.has("kept")]).toEqual([false, true]);
    put("coming");
    expect(store.has("coming")).toBe(true);
  });
});

describe("areas", () => {
  // a trapezoid from (0, 4) to (10, 8), down to a base at 2
  const area = () => {
    const l = layer("area", [0, 4, 10, 8], KIND_TRAP, 0);
    l.base = new Float64Array([2, 2]);
    (l.set as { base?: Float32Array }).base = new Float32Array([2, 2]);
    return l;
  };
  const map = { sx: 10, ox: 0, sy: -10, oy: 100 }; // x px = 10x, y px = 100 - 10y

  it("is hovered inside, between its top and its base", () => {
    const scene = { layers: [area()], baseY: new Float64Array([0]) } as unknown as Scene;
    expect(pick(scene, 0, map, 50, 100 - 10 * 4, 4)?.distance).toBe(0); // x 5, y 4
    expect(pick(scene, 0, map, 50, 100 - 10 * 1, 4)).toBeNull(); // below the base
  });

  it("fits y to its top and its base", () => {
    const scene = { layers: [area()], baseY: new Float64Array([0]) } as unknown as Scene;
    expect(yExtent(scene, 0, 0, 5)).toEqual({ lo: 2, hi: 6, baseLo: true, baseHi: false });
  });
});

describe("deviceClip", () => {
  it("scales by the pixel ratio and stays in the canvas", () => {
    expect(deviceClip({ x: 10, y: 10, w: 20, h: 20 }, 2, 1000, 1000)).toEqual([20, 20, 40, 40]);
    expect(deviceClip({ x: -5, y: 0, w: 10, h: 10 }, 1, 100, 100)).toEqual([0, 0, 5, 10]);
    expect(deviceClip({ x: 200, y: 0, w: 10, h: 10 }, 1, 100, 100)).toBeNull();
  });
});

describe("an opened panel", () => {
  it("takes the whole width and height, with both axes and a strip naming it", () => {
    const s = spec([panel(0, 0), panel(0, 1), panel(1, 0)], 2, 2);
    s.panels[1].keys = ["north", "s1"];
    const l = layout(s, { ...opts, focused: 1, height: 400 });
    expect(l.panels).toHaveLength(1);
    const [box] = l.panels;
    expect(box.index).toBe(1);
    expect(box.showX && box.showY).toBe(true);
    expect(box.label).toBe("north · s1");
    expect(box.rect.x + box.rect.w).toBeLessThanOrEqual(600);
    expect(box.rect.w).toBeGreaterThan(500);
    expect(l.height).toBeLessThanOrEqual(402);
    expect(box.strip!.y + box.strip!.h).toBeLessThanOrEqual(box.rect.y);
  });

  it("fills a given height in the grid too (full screen)", () => {
    const s = spec([panel(0, 0), panel(0, 1), panel(1, 0), panel(1, 1)], 2, 2);
    const small = layout(s, opts);
    const full = layout(s, { ...opts, height: 900 });
    expect(full.panels[0].rect.h).toBeGreaterThan(small.panels[0].rect.h);
    expect(Math.abs(full.height - 900)).toBeLessThan(4);
  });
});

describe("panels with a shape (aspect)", () => {
  const shaped = (aspect: number) => ({ ...spec([panel(0, 0), panel(0, 1), panel(1, 0), panel(1, 1)], 2, 2), panel_height: null, aspect });
  const ratio = (r: { w: number; h: number }) => r.h / r.w;

  it("keep it in full screen, narrowed and centred when the screen is too low", () => {
    const low = layout(shaped(1), { ...opts, height: 300 });
    const [a, b] = low.panels;
    expect(ratio(a.rect)).toBeCloseTo(1, 1);
    expect(low.height).toBeLessThanOrEqual(302);
    const left = a.rect.x - low.yAxisWidth[0];
    const right = 600 - (b.rect.x + b.rect.w);
    expect(Math.abs(left - right)).toBeLessThan(16); // centred
    expect(right).toBeGreaterThan(100);
  });

  it("keep it in full screen at the whole width when the screen is high enough", () => {
    const wide = layout(shaped(0.25), { ...opts, height: 900 });
    expect(wide.panels[0].rect).toEqual(layout(shaped(0.25), opts).panels[0].rect);
    expect(wide.height).toBeLessThan(400); // shorter than the screen, not stretched
  });

  it("keep it in an opened panel, within the height given", () => {
    const flat = layout(shaped(0.2), { ...opts, focused: 0, height: 600 });
    expect(flat.panels[0].rect.w).toBeGreaterThan(500);
    expect(ratio(flat.panels[0].rect)).toBeCloseTo(0.2, 2);
    const tall = layout(shaped(2), { ...opts, focused: 0, height: 400 });
    const box = tall.panels[0];
    expect(ratio(box.rect)).toBeCloseTo(2, 1);
    expect(tall.height).toBeLessThanOrEqual(402);
    expect(box.yAxis!.x + box.yAxis!.w).toBe(box.rect.x);
    expect(box.rect.x).toBeGreaterThan(150); // centred
  });

  it("are not kept when a height sets the panels' height", () => {
    const s = { ...shaped(1), panel_height: 100 };
    const full = layout(s, { ...opts, height: 900 });
    expect(full.panels[0].rect.h).toBeGreaterThan(300);
  });
});

describe("exported images", () => {
  const measure = (text: string): number => text.length * 6;
  const svg = (draw: (ctx: CanvasRenderingContext2D) => void): string => {
    const rec = new SvgContext(200, 100, measure);
    draw(rec.context);
    return rec.toString("#ffffff");
  };

  it("takes colours apart into a paint and an opacity, as SVG readers want", () => {
    expect(paint("rgba(31,119,180,0.5)")).toEqual(["rgb(31,119,180)", 0.5]);
    expect(paint("rgb(1, 2, 3)")).toEqual(["rgb(1,2,3)", 1]);
    expect(paint("#1f77b480")).toEqual(["#1f77b4", 128 / 255]);
    expect(paint("#123")).toEqual(["#123", 1]);
    expect(paint("transparent")[1]).toBe(0);
  });

  it("reads a canvas font into SVG font attributes", () => {
    expect(fontAttributes("12px system-ui, sans-serif")).toBe('font-size="12" font-family="system-ui, sans-serif"');
    expect(fontAttributes('600 14.4px "Segoe UI", Roboto')).toBe('font-size="14.4" font-family="&quot;Segoe UI&quot;, Roboto" font-weight="600"');
    expect(fontAttributes("normal 400 12px serif")).toBe('font-size="12" font-family="serif"');
  });

  it("records fills, strokes and text as SVG elements", () => {
    const out = svg((ctx) => {
      ctx.fillStyle = "rgba(255,0,0,0.5)";
      ctx.fillRect(10, 10, 20, 5);
      ctx.strokeStyle = "#0000ff";
      ctx.lineWidth = 2;
      ctx.setLineDash([3, 3]);
      ctx.beginPath();
      ctx.moveTo(0, 0);
      ctx.lineTo(50, 50);
      ctx.stroke();
      ctx.font = "12px sans-serif";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillStyle = "#111111";
      ctx.fillText("a < b & c", 100, 50);
    });
    expect(out).toMatch(/^<svg xmlns="http:\/\/www.w3.org\/2000\/svg" width="200" height="100" viewBox="0 0 200 100">/);
    expect(out).toContain('<rect width="100%" height="100%" fill="#ffffff"/>');
    expect(out).toContain('<path d="M10 10L30 10L30 15L10 15Z" fill="rgb(255,0,0)" fill-opacity="0.5"/>');
    expect(out).toContain('<path d="M0 0L50 50" fill="none" stroke="#0000ff" stroke-width="2" stroke-dasharray="3 3"/>');
    // middle baseline: about 0.35 em down from the alphabetic one
    expect(out).toContain('<text x="100" y="54.2" font-size="12" font-family="sans-serif" text-anchor="middle" fill="#111111">a &lt; b &amp; c</text>');
  });

  it("applies translations and rotations, and globalAlpha", () => {
    const out = svg((ctx) => {
      ctx.save();
      ctx.translate(20, 30);
      ctx.globalAlpha = 0.5;
      ctx.fillStyle = "#000000";
      ctx.fillRect(0, 0, 1, 1);
      ctx.rotate(-Math.PI / 2);
      ctx.fillText("y", 0, 0);
      ctx.restore();
      ctx.fillRect(0, 0, 1, 1);
    });
    expect(out).toContain('<path d="M20 30L21 30L21 31L20 31Z" fill="#000000" fill-opacity="0.5"/>');
    expect(out).toContain('<text transform="matrix(0 -1 1 0 20 30)" x="0" y="0"');
    expect(out).toContain('<path d="M0 0L1 0L1 1L0 1Z" fill="#000"/>'); // restored
  });

  it("opens a clip only around what is drawn in it, and shares its path", () => {
    const out = svg((ctx) => {
      for (let i = 0; i < 2; i++) {
        ctx.save();
        ctx.beginPath();
        ctx.rect(0, 0, 50, 50);
        ctx.clip();
        if (i === 1) ctx.fillRect(5, 5, 10, 10);
        ctx.restore();
      }
      ctx.fillRect(60, 60, 1, 1);
    });
    expect(out.match(/<clipPath/g)?.length).toBe(1);
    expect(out.match(/<g clip-path/g)?.length).toBe(1);
    expect(out).toMatch(/<g clip-path="url\(#c0\)"><path d="M5 5L15 5L15 15L5 15Z" fill="#000"\/><\/g><path d="M60 60/);
  });

  it("draws the marks of a renderer's draws: a run of one colour is one path", () => {
    const set = {
      key: "k",
      version: 1,
      count: 3,
      // two points of one colour, a third of another (zero-length capsules)
      coords: new Float32Array([1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3]),
      colors: new Uint8Array([255, 0, 0, 255, 255, 0, 0, 255, 0, 0, 255, 128]),
    };
    const out = svg((ctx) =>
      drawMarks(ctx, [{ set, start: 0, count: 3, clip: { x: 0, y: 0, w: 200, h: 100 }, sx: 10, ox: 0, sy: -10, oy: 100, kind: KIND_CAPSULE, halfWidth: 3, opacity: 0.85 }]),
    );
    const paths = out.match(/<path d="M[^"]*" fill="none"[^>]*>/g) ?? [];
    expect(paths.length).toBe(2);
    expect(paths[0]).toContain('d="M10 90L10.01 90M20 80L20.01 80"');
    expect(paths[0]).toContain('stroke="rgb(255,0,0)" stroke-width="6" stroke-opacity="0.85" stroke-linecap="round"');
    expect(paths[1]).toContain(`stroke-opacity="${Math.round((128 / 255) * 0.85 * 100) / 100}"`);
  });

  it("names files after the title and the opened panel", () => {
    expect(fileName("Fuel use, by origin", null, "png")).toBe("Fuel-use-by-origin.png");
    expect(fileName("Sales", "Oslo · tea", "svg")).toBe("Sales-Oslo-tea.svg");
    expect(fileName("", null, "png")).toBe("anytrellis.png");
    expect(svgMessage("Copied", 2_500_000)).toContain("large");
    expect(svgMessage("Copied", 40_000)).toBe("Copied as SVG (40 kB)");
  });
});

describe("pages", () => {
  // the same cases as tests/test_pages.py's test_order_filters_then_sorts (Python's order)
  const names = ["north a", "north b", "south a", "south b", "east"];
  const stats: PanelStat[] = [
    { name: "v", kind: "number", values: [3, 1, null, 1, 2], text: [] },
    { name: "zone", kind: "text", values: ["cold", "cold", "warm", "", "warm"], text: [] },
  ];
  const cases: [Paging, number[]][] = [
    [{}, [0, 1, 2, 3, 4]],
    [{ name: "North" }, [0, 1]],
    [{ name: "a north" }, [0]],
    [{ sort: "v" }, [1, 3, 4, 0, 2]],
    [{ sort: "v", descending: true }, [0, 4, 1, 3, 2]],
    [{ sort: "zone" }, [0, 1, 2, 4, 3]],
    [{ sort: "zone", descending: true }, [2, 4, 0, 1, 3]],
    [{ where: { v: [1.5, null] } }, [0, 4]],
    [{ where: { v: [null, 2] } }, [1, 3, 4]],
    [{ where: { zone: "WAR" } }, [2, 4]],
    [{ where: { zone: "", v: [null, null] } }, [0, 1, 2, 3, 4]],
    [{ where: { nothing: [1, 2] } }, [0, 1, 2, 3, 4]],
    [{ name: "south", sort: "v", descending: true }, [3, 2]],
  ];
  it.each(cases)("orders %j as Python does", (paging, expected) => {
    expect(panelOrder(stats, names, paging)).toEqual(expected);
  });

  it("counts pages, at least one", () => {
    const page = { rows: 4, cols: 6, stats: [] };
    const n = (count: number): number[] => Array.from({ length: count }, (_, i) => i);
    expect([pageList(n(0), page).length, pageList(n(24), page).length, pageList(n(25), page).length]).toEqual([1, 1, 2]);
  });

  it("pages page columns' levels apart, as Python does", () => {
    // panels 0-2 of level 0, 3-7 of level 1, 8 of level 2; three a page
    const page = { rows: 1, cols: 3, stats: [], groups: [0, 0, 0, 1, 1, 1, 1, 1, 2], levels: ["a", "b", "c"] };
    const all = [0, 1, 2, 3, 4, 5, 6, 7, 8];
    expect(pageList(all, page)).toEqual([[0, 1, 2], [3, 4, 5], [6, 7], [8]]);
    expect(pageLabels(pageList(all, page), page)).toEqual(["a", "b (1 of 2)", "b (2 of 2)", "c"]);
    // sorted and filtered: each level's panels in the order shown; a level left empty, no page
    expect(pageList([7, 1, 0, 5], page)).toEqual([[1, 0], [7, 5]]);
    expect(pageList([], page)).toEqual([[]]);
    expect(pageLabels([[]], page)).toEqual([""]);
  });

  it("lays out a page's panels in turn, on a page of the same size every time", () => {
    const many = Array.from({ length: 10 }, (_, i) => panel(Math.floor((i % 6) / 3), i % 3));
    const paged = { ...spec(many, 2, 3), pages: { rows: 2, cols: 3, stats: [] } };
    const first = layout(paged, opts);
    expect(first.panels.map((b) => b.index)).toEqual([0, 1, 2, 3, 4, 5]);
    const last = layout(paged, { ...opts, page: [9, 6] });
    expect(last.panels.map((b) => b.index)).toEqual([9, 6]);
    expect(last.panels[0].rect).toEqual(first.panels[0].rect);
    expect(last.panels[1].rect).toEqual(first.panels[1].rect);
    expect(last.height).toBe(first.height); // the page does not shrink
    expect(last.panels.map((b) => b.showX)).toEqual([true, true]); // nothing under them
    expect(last.spare).toBeNull(); // the legend goes under every page alike
    const none = layout(paged, { ...opts, page: [] });
    expect(none.panels).toEqual([]);
    expect(none.height).toBe(first.height);
  });
});

describe("looks", () => {
  const titled = (theme: "minimal" | "framed" | "classic" | undefined): TrellisSpec => {
    const s = spec([panel(0, 0), panel(0, 1)], 1, 2);
    return { ...s, theme, y: { ...s.y, title: "temp" } };
  };

  it("minimal (the default) sets the y title over the plot, classic on its side", () => {
    for (const theme of [undefined, "minimal"] as const) {
      const l = layout(titled(theme), opts);
      expect(l.yTitle!.y).toBeLessThan(l.panels[0].strip!.y);
      expect(l.yTitle!.x).toBeLessThan(l.panels[0].rect.x);
    }
    const c = layout(titled("classic"), opts);
    expect(c.yTitle!.y).toBeGreaterThan(c.panels[0].rect.y); // halfway down the panels
  });

  it("draws the grid across y, and across x too for points", () => {
    const s = titled(undefined);
    expect(gridAxes(s)).toEqual({ x: false, y: true });
    const points = { ...s, layers: [{ type: "points" } as MarkLayerSpec] };
    expect(gridAxes(points)).toEqual({ x: true, y: true });
    expect(gridAxes({ ...s, y: { ...s.y, kind: "band" } })).toEqual({ x: true, y: false });
    expect(gridAxes({ ...s, theme: "classic" })).toEqual({ x: true, y: true });
  });

  it("sets a grid's row labels level, as wide as the longest", () => {
    const s = spec([panel(0, 0), panel(1, 0)], 2, 1, "grid");
    s.grid = { ...s.grid, row_labels: ["short", "a much longer one"] };
    const rows = layout(s, opts).strips.filter((t) => t.side === "right");
    expect(rows.map((t) => t.vertical)).toEqual([false, false]);
    expect(rows[0].rect.w).toBeGreaterThanOrEqual("a much longer one".length * 7);
    const classic = layout({ ...s, theme: "classic" }, opts).strips.filter((t) => t.side === "right");
    expect(classic.map((t) => t.vertical)).toEqual([true, true]);
    expect(classic[0].rect.w).toBeLessThan(rows[0].rect.w);
  });

  it("reads a preset, a partial look over a preset, or the whole look Python sends", () => {
    const s = titled(undefined);
    expect(lookOf(s)).toEqual(LOOKS.minimal);
    expect(lookOf({ ...s, theme: "framed" }).frame).toBe(true);
    const mixed = lookOf({ ...s, theme: { base: "classic", panel_gap: 14 } });
    expect([mixed.panel_fill, mixed.panel_gap]).toEqual([true, 14]);
  });

  it("spaces the panels by the look's gap", () => {
    const gap = (theme: "minimal" | "framed"): number => {
      const [a, b] = layout({ ...titled(theme) }, opts).panels;
      return b.rect.x - (a.rect.x + a.rect.w);
    };
    expect([gap("minimal"), gap("framed")]).toEqual([6, 10]);
  });
});

describe("category labels", () => {
  const measure = (t: string): number => t.length * 7;
  const banded = (levels: string[]): TrellisSpec => {
    const s = spec([panel(0, 0)], 1, 1);
    return { ...s, x: { ...s.x, kind: "band", levels } };
  };

  it("sit side by side when they fit, else on two lines, else at 45 degrees", () => {
    const short = banded(["a", "b", "c"]);
    expect(xLabelMode(short, 300, { fontSize: 12, measure }).mode).toBe("flat");
    const two = banded(["Grand Rapids", "University Farm", "Morris"]);
    const wrap = xLabelMode(two, 300, { fontSize: 12, measure });
    expect(wrap.mode).toBe("wrap");
    const long = banded(["Wisconsin No. 38", "Manchuria", "Svansota", "Peatland", "Glabron", "Trebi"]);
    const angle = xLabelMode(long, 300, { fontSize: 12, measure });
    expect(angle.mode).toBe("angle");
    expect(angle.height).toBeGreaterThan(wrap.height);
    // the layout leaves the axis that much room
    const l = layout({ ...long, panel_height: 100 }, opts);
    const at = xLabelMode(long, l.panels[0].rect.w, { fontSize: 12, measure: opts.measure });
    expect([l.xLabels, l.xAxisHeight]).toEqual([at.mode, at.height]);
    expect(l.xLabels).not.toBe("flat");
  });

  it("wrap at the space nearest the middle", () => {
    expect(wrapLabel("University Farm")).toEqual(["University", "Farm"]);
    expect(wrapLabel("Velvet")).toEqual(["Velvet"]);
  });
});

describe("buffers asked for", () => {
  // the browser asks Python (in a notebook) for the buffers it lacks: every one a layer
  // refers to, wherever it is in it (a number colour's values too), or it cannot draw
  const ref = (id: string) => ({ id, dtype: "float64", count: 1, components: 1, byteLength: 8 });
  const refs = (node: unknown): string[] => {
    if (Array.isArray(node)) return node.flatMap(refs);
    if (!node || typeof node !== "object") return [];
    const o = node as Record<string, unknown>;
    return "id" in o && "dtype" in o ? [String(o.id)] : Object.values(o).flatMap(refs);
  };
  it("are every buffer the layers refer to", () => {
    const mark = {
      type: "points", name: "p", count: 1, coords: ref("coords"), starts: ref("starts"), base: ref("base"),
      link: ref("link"), groups: ref("groups"), tip_rows: ref("tips"),
      color: { rgba: ref("rgba"), solid: null, codes: ref("codes"), legend: 0, values: ref("values") },
    };
    const text = { type: "text", coords: ref("tc"), starts: ref("ts"), labels: ref("tl"), offsets: ref("to"), colors: ref("tcol") };
    const spec = { layers: [mark, text] } as unknown as Parameters<typeof bufferIds>[0];
    expect(bufferIds(spec).sort()).toEqual(refs(spec.layers).sort());
  });
});

describe("shapes and dashes (channels.ts, as channels.py)", () => {
  const set = (coords: number[]) => ({ key: "k", version: 1, count: coords.length / 4, coords: new Float32Array(coords), colors: new Uint8Array((coords.length / 4) * 4).fill(255) });

  it("cuts dashes by length, carrying the pattern on across joined segments", () => {
    // 0..10 then 10..20 px, dashes of 4 and gaps of 4 at width 1: caps take 1 from each dash
    const cut = dashPieces(set([0, 0, 10, 0, 10, 0, 20, 0]), 0, 2, 1, 1, null, [[4, 4]], 1);
    const c = Array.from(cut.coords);
    expect([c[0], c[4], c[8], c[12]]).toEqual([0, 8, 10, 16]);
    expect([c[2], c[6], c[10], c[14]]).toEqual([3, 10, 11, 19]);
  });

  it("draws a dot pattern as zero-length dashes, and a solid one whole", () => {
    const dots = dashPieces(set([0, 0, 9, 0]), 0, 1, 1, 1, null, [[1, 3]], 1);
    expect(dots.count).toBe(3);
    for (let i = 0; i < 3; i++) expect(dots.coords[i * 4]).toBe(dots.coords[i * 4 + 2]);
    expect(dashPieces(set([0, 0, 9, 0]), 0, 1, 1, 1, new Uint8Array([0]), [[]], 1).count).toBe(1);
  });

  it("draws arrowheads as two strokes back from each tip, as channels.py", () => {
    const h = arrowHeads(set([0, 0, 100, 0]), 0, 1, 1, 1, "end", 1.5);
    expect(h.count).toBe(2);
    expect(arrowLength(1.5)).toBe(9);
    const ends = [1, 0].map((i) => [h.coords[i * 4 + 2], h.coords[i * 4 + 3]]);
    for (const [x, y] of ends) {
      expect(x).toBeCloseTo(100 - 9 * Math.cos(ARROW_ANGLE), 4);
      expect(Math.abs(y)).toBeCloseTo(9 * Math.sin(ARROW_ANGLE), 4);
    }
    expect(h.coords[0]).toBe(100);
    expect(arrowHeads(set([0, 0, 100, 0, 0, 0, 0, 50]), 0, 2, 1, 1, "both", 1.5).count).toBe(8);
    expect(arrowHeads(set([5, 5, 5, 5]), 0, 1, 1, 1, "end", 1.5).count).toBe(0);
  });

  it("keeps arrowheads' size in pixels at the panel's scales", () => {
    // 1 unit = 10 px across, -20 px up: the head 9 px long whatever the units
    const h = arrowHeads(set([0, 0, 10, 0]), 0, 1, 10, -20, "end", 1.5);
    const dx = (h.coords[2] - h.coords[0]) * 10;
    const dy = (h.coords[3] - h.coords[1]) * -20;
    expect(Math.hypot(dx, dy)).toBeCloseTo(9, 4);
    // a short segment (3 px): a head of 0.6 of it
    const s = arrowHeads(set([0, 0, 0.3, 0]), 0, 1, 10, 10, "start", 1.5);
    expect(Math.hypot((s.coords[2] - s.coords[0]) * 10, (s.coords[3] - s.coords[1]) * 10)).toBeCloseTo(1.8, 4);
  });

  it("lays a swarm out as channels.py does: side by side, nearest the middle", () => {
    const off = Array.from(swarm([0, 0, 0, 3, 10], [2.5, 2.5, 2.5, 2.5, 2.5], 100));
    const want = [0, 6, -6, 11.196152, 0];
    off.forEach((o, i) => expect(o).toBeCloseTo(want[i], 5));
    // a band too full: the rest held at its edge
    expect(Array.from(swarm([0, 0, 0, 0, 0], [2.5, 2.5, 2.5, 2.5, 2.5], 7))).toEqual([0, 6, -6, 7, -7]);
  });

  it("cuts at the panel's scales, in its axis units", () => {
    // 1 unit = 10 px: a dash of 4 px is 0.3 units less its caps
    const cut = dashPieces(set([0, 0, 1, 0]), 0, 1, 10, 10, null, [[4, 4]], 1);
    expect(cut.coords[2]).toBeCloseTo(0.3);
    expect(cut.coords[4]).toBeCloseTo(0.8);
  });

  it("has shapes' corners as figure.py draws them", () => {
    expect(SHAPES).toEqual(["circle", "square", "triangle", "diamond", "plus", "cross", "triangle-down"]);
    expect(shapeCorners(0, 0, 0, 1)).toEqual([]);
    expect(shapeCorners(1, 0, 0, 1)[0]).toEqual([-0.8, -0.8]);
    expect(shapeCorners(2, 0, 0, 1)[0]).toEqual([0, -1.25]);
    expect(shapeCorners(6, 0, 0, 1)[0]).toEqual([0, 1.25]);
    expect(shapeCorners(4, 0, 0, 1).length).toBe(12);
  });

  it("asks for the buffers of shapes, sizes and dashes", () => {
    const ref = (id: string) => ({ id, dtype: "uint8", count: 1, components: 1, byteLength: 1 });
    const spec = { layers: [{ type: "points", coords: ref("c"), starts: ref("s"), color: { rgba: null, codes: null, solid: [0, 0, 0, 255] }, marker: { shape: 0, shapes: ref("sh"), sizes: ref("sz") } }, { type: "line", coords: ref("c2"), starts: ref("s2"), color: { rgba: null, codes: null, solid: [0, 0, 0, 255] }, dash: { patterns: [[]], codes: ref("d") } }] };
    const ids = bufferIds(spec as unknown as Parameters<typeof bufferIds>[0]);
    expect(ids).toEqual(expect.arrayContaining(["sh", "sz", "d"]));
  });
});

describe("place", () => {
  // the same cells as facets.place in Python (tests/test_layout.py)
  const cells = (n: number, rows: number, cols: number, dir: string): string[] => {
    const out = Array.from({ length: rows }, () => new Array<string>(cols).fill(" "));
    for (let k = 0; k < n; k++) {
      const [r, c] = place(k, rows, cols, dir);
      out[r][c] = String.fromCharCode(97 + k);
    }
    return out.map((r) => r.join(""));
  };
  it("fills a wrap in each direction", () => {
    expect(cells(7, 3, 3, "lt")).toEqual(["abc", "def", "g  "]);
    expect(cells(7, 3, 3, "tl")).toEqual(["adg", "be ", "cf "]);
    expect(cells(7, 3, 3, "rt")).toEqual(["cba", "fed", "  g"]);
    expect(cells(7, 3, 3, "lb")).toEqual(["g  ", "def", "abc"]);
    expect(cells(7, 3, 3, "tr")).toEqual(["gda", " eb", " fc"]);
    expect(cells(7, 3, 3, "br")).toEqual([" fc", " eb", "gda"]);
  });
});

describe("lasso and clicks", () => {
  const triangle: [number, number][] = [[0, 0], [4, 0], [0, 4]];
  it("tests points by the even-odd rule, as selection.py does", () => {
    expect(inPolygon(1, 1, triangle)).toBe(true);
    expect(inPolygon(3, 3, triangle)).toBe(false);
    // a bow tie: its middle crossing, each wing inside
    const bow: [number, number][] = [[0, 0], [2, 2], [4, 0], [4, 4], [2, 2], [0, 4]];
    expect(inPolygon(0.5, 2, bow)).toBe(true);
    expect(inPolygon(2, 0.5, bow)).toBe(false);
  });
  it("finds boxes overlapping a polygon without a corner inside either", () => {
    expect(boxMeetsPolygon(-1, 5, 1, 1.2, triangle)).toBe(true); // a thin box across it
    expect(boxMeetsPolygon(0.5, 1, 0.5, 1, triangle)).toBe(true); // inside
    expect(boxMeetsPolygon(-1, 10, -1, 10, triangle)).toBe(true); // round it
    expect(boxMeetsPolygon(5, 6, 5, 6, triangle)).toBe(false);
  });
  it("simplifies a path to the corners that matter", () => {
    const wiggly: [number, number][] = Array.from({ length: 101 }, (_, i) => [i, i % 2 ? 0.2 : 0]);
    expect(simplify(wiggly, 1)).toEqual([[0, 0], [100, 0]]);
    expect(simplify([[0, 0], [5, 5], [10, 0]], 1)).toHaveLength(3);
  });
  it("selects in a lasso: points inside, bars it meets", () => {
    const points = layer("points", [1, 1, 1, 1, 3, 3, 3, 3], KIND_CAPSULE, 2);
    const bars = layer("bars", [2.5, 0, 3.5, 0.5, 3.5, 3.5, 4, 4], KIND_RECT, 0);
    const scene = { layers: [points, bars] } as unknown as Scene;
    const s = select(scene, { x: [0, 4], y: [0, 4], lasso: triangle });
    expect([...s.masks[0]!]).toEqual([1, 0]);
    expect([...s.masks[1]!]).toEqual([1, 0]); // the first crosses its edge; the second is past it
    expect(selects({ x: null, y: null, at: [[1, 1, null]] })).toBe(true);
  });
  it("selects the marks clicked, each in its panel", () => {
    const l = layer("points", [1, 1, 1, 1, 5, 5, 5, 5, 1, 1, 1, 1, 9, 9, 9, 9], KIND_CAPSULE, 2);
    l.starts = new Uint32Array([0, 2, 4]);
    const scene = { layers: [l] } as unknown as Scene;
    const one = select(scene, { x: null, y: null, at: [[1, 1, 1]], near: [0.01, 0.01] });
    expect([...one.masks[0]!]).toEqual([0, 0, 1, 0]);
    const two = select(scene, { x: null, y: null, at: [[1, 1, 1], [5, 5, 0]], near: [0.01, 0.01] });
    expect([...two.masks[0]!]).toEqual([0, 1, 1, 0]);
    const all = select(scene, { x: null, y: null, at: [[1, 1, null]], near: [0.01, 0.01] });
    expect([...all.masks[0]!]).toEqual([1, 0, 1, 0]);
  });
});

describe("data in a page", () => {
  const bytes = new Uint8Array([1, 2, 3, 250]);
  const plain = btoa(String.fromCharCode(...bytes));
  // zlib.compress(bytes(1000)) in Python
  const zeros = "deflate,eJxjYBgFo2AUDHcAAAPoAAE=";
  it("is read compressed or not", async () => {
    expect([...new Uint8Array(await unpack(plain))]).toEqual([...bytes]);
    const big = new Uint8Array(await unpack(zeros));
    expect(big.length).toBe(1000);
    expect(big.every((v) => v === 0)).toBe(true);
  });
  it("is there once asked for, and read once", async () => {
    const source = embeddedSource({ a: plain, b: zeros });
    expect(source.has("a")).toBe(false);
    await source.ensure(["a", "b"]);
    expect(source.has("a") && source.has("b")).toBe(true);
    const first = source.get("b");
    await source.ensure(["b"]);
    expect(source.get("b")).toBe(first);
  });
  it("fails to load when missing or damaged", async () => {
    await expect(embeddedSource({}).ensure(["a"])).rejects.toThrow("missing data");
    await expect(embeddedSource({ a: zeros.slice(0, 20) }).ensure(["a"])).rejects.toThrow();
  });
  it("says so in a browser that can't unpack it", async () => {
    vi.stubGlobal("DecompressionStream", undefined);
    await expect(unpack(zeros)).rejects.toThrow("too old");
    expect((await unpack(plain)).byteLength).toBe(4);
    vi.unstubAllGlobals();
  });
});

describe("saved links", async () => {
  const b64 = (values: number[]): string => btoa(String.fromCharCode(...new Uint8Array(new Uint32Array(values).buffer)));
  // points: rows 0, 1, 2 (keys 10, 11, 12); a histogram: bar 0 of keys 10, 11; bar 1 of 12, 13
  const points = await readLink({ group: "g", size: 20, layers: [{ keys: b64([10, 11, 12]), ends: null }, null] });
  const hist = await readLink({ group: "g", size: 20, layers: [{ starts: b64([0, 2, 4]), members: b64([10, 11, 12, 13]), share: true }] });
  it("reads the keys and chooses those of the marks selected", () => {
    expect([...points[0]!.keys!]).toEqual([10, 11, 12]);
    const chosen = chosenKeys(points, [new Uint8Array([1, 0, 1]), null], 20);
    expect([...chosen].flatMap((v, k) => (v ? [k] : []))).toEqual([10, 12]);
    const fromBars = chosenKeys(hist, [new Uint8Array([0, 1])], 20);
    expect([...fromBars].flatMap((v, k) => (v ? [k] : []))).toEqual([12, 13]);
  });
  it("highlights marks with a key chosen, and a bar's share", () => {
    const chosen = chosenKeys(points, [new Uint8Array([1, 0, 1]), null], 20);
    const bars = linkHighlight(hist, chosen).layers[0] as { fraction: Float32Array };
    expect([...bars.fraction]).toEqual([0.5, 0.5]);
    const back = linkHighlight(points, chosenKeys(hist, [new Uint8Array([1, 0])], 20));
    expect([...(back.layers[0] as { mask: Uint8Array }).mask]).toEqual([1, 1, 0]);
    expect(back.layers[1]).toBeNull();
  });
  it("lets one plot lead: the others' brushes go, and a plot added late is highlighted", () => {
    const log: string[] = [];
    const view = (name: string, own: (Uint8Array | null)[] | null) => ({
      own,
      selections: () => 1,
      ownSelection() { return this.own; },
      setSelection() { log.push(`${name} cleared`); this.own = null; },
      setHighlight(h: unknown) { log.push(`${name} ${h ? "lit" : "plain"}`); },
      setLinked() {},
    });
    const g = new LinkGroup(20);
    const a = view("a", [new Uint8Array([1, 0, 0]), null]);
    const b = view("b", null);
    g.add(a, points);
    g.add(b, hist);
    g.changed(a);
    expect(log).toEqual(["a plain", "b plain", "b cleared", "a plain", "b lit"]);
    const c = view("c", null);
    g.add(c, points);
    expect(log.at(-1)).toBe("c lit");
    log.length = 0;
    g.clear();
    expect(log).toEqual(["a cleared", "b cleared", "c cleared", "a plain", "b plain", "c plain"]);
  });
  it("combines: each plot is lit by what the others select, and says what is in all", () => {
    const view = (own: number[] | null, layers: number) => ({
      own: own && [new Uint8Array(own), ...Array(layers - 1).fill(null)],
      lit: null as Highlight | null,
      link: null as LinkState | null,
      selections: () => 1,
      ownSelection() { return this.own; },
      setSelection() { this.own = null; },
      setHighlight(h: Highlight | null) { this.lit = h; },
      setLinked(s: LinkState | null) { this.link = s; },
    });
    const g = new LinkGroup(20, "all", "rows");
    const a = view([1, 1, 0], 2); // keys 10, 11
    const b = view(null, 1);
    const c = view(null, 2);
    g.add(a, points);
    g.add(b, hist);
    g.add(c, points);
    g.changed(a);
    expect([a.link!.selections, a.link!.others, b.link!.others, a.link!.count]).toEqual([1, 0, 1, undefined]);
    b.own = [new Uint8Array([0, 1])]; // the bar of keys 12, 13: none of a's
    g.changed(b);
    const mask = (v: typeof a) => [...(v.lit!.layers[0] as { mask: Uint8Array }).mask];
    expect(a.own).not.toBeNull();
    expect(mask(a)).toEqual([0, 0, 1]); // what b selects: a's own brush narrows it
    expect(mask(c)).toEqual([0, 0, 0]);
    expect(combinedText(c.link!)).toBe("0 rows in both selections");
    a.own = [new Uint8Array([0, 1, 1]), null];
    g.changed(a);
    expect(mask(c)).toEqual([0, 0, 1]);
    expect(combinedText(c.link!)).toBe("1 row in both selections");
    g.setCombine(null); // the newest stays
    expect([a.own !== null, b.own, a.lit, c.link!.selections]).toEqual([true, null, null, 1]);
  });
  it("counts in words", () => {
    const link: LinkState = { combine: "all", selections: 3, others: 2, count: 1200, noun: "values of country" };
    expect(combinedText(link)).toBe(`${(1200).toLocaleString()} values of country in all 3 selections`);
    expect(combinedText({ ...link, count: 1 })).toBe("1 value of country in all 3 selections");
  });
});

describe("the arrow keys among marks", () => {
  const map = { sx: 10, ox: 0, sy: -10, oy: 100 }; // x px = 10x, y px = 100 - 10y
  // two lines (a's points at x 0, 1, 2; b's at 0, 1, 2 higher up) and a bar
  const lines = layer("line", [0, 1, 1, 2, 1, 2, 2, 1, 0, 5, 1, 6, 1, 6, 2, 5], KIND_CAPSULE, 1);
  const bars = layer("bars", [3, 0, 3.8, 4], KIND_RECT, 0);
  const scene = { layers: [lines, bars] } as unknown as Scene;
  const stops = markStops(scene, 0, false);
  it("stops at each point of a line, its last too, and a bar's top, by x", () => {
    expect(stops.map((s) => [s.x, s.y])).toEqual([[0, 1], [0, 5], [1, 2], [1, 6], [2, 1], [2, 5], [3.4, 4]]);
    expect(stops[4].instance).toBe(1); // a's last point: the end of its second piece
  });
  it("steps along x, to the ends, and up and down at the same x", () => {
    expect(nextStop(stops, -1, { step: 1 }, map)).toBe(0);
    expect(nextStop(stops, -1, { step: -1 }, map)).toBe(6);
    expect(nextStop(stops, 2, { step: 1 }, map)).toBe(3);
    expect(nextStop(stops, 6, { step: 1 }, map)).toBeNull();
    expect(nextStop(stops, 2, { to: "last" }, map)).toBe(6);
    expect(nextStop(stops, 2, { up: -1 }, map)).toBe(3); // b's point above a's
    expect(nextStop(stops, 3, { up: 1 }, map)).toBe(2);
    expect(nextStop(stops, 3, { up: -1 }, map)).toBeNull();
  });
  it("leaves out grey context and what the legend hides", () => {
    const context = layer("points", [1, 1, 1, 1], KIND_CAPSULE, 2, true);
    const two = { layers: [lines, context] } as unknown as Scene;
    expect(markStops(two, 0, false)).toHaveLength(6);
    expect(markStops(two, 0, false, (l, i) => l === lines && i < 2)).toHaveLength(3);
  });
});

describe("panels moving to their places", () => {
  const box = (index: number, x: number, y: number, w = 100, h = 80) => ({
    index,
    rect: { x, y, w, h },
    showX: true,
    showY: true,
    strip: { x, y: y - 20, w, h: 20 },
    label: String(index),
    xAxis: { x, y: y + h, w, h: 24 },
    yAxis: { x: x - 30, y, w: 30, h },
  });
  const lay = (panels: ReturnType<typeof box>[]) => ({ width: 400, height: 300, panels, strips: [{ rect: { x: 0, y: 0, w: 10, h: 10 } }] }) as unknown as Layout;
  const before = lay([box(0, 40, 20), box(1, 160, 20)]);
  const after = lay([box(1, 40, 20), box(2, 160, 20)]);

  it("starts a panel where it was, a new one smaller about its middle", () => {
    const from = motionFrom(before, after)!;
    expect(from.get(1)).toEqual({ x: 160, y: 20, w: 100, h: 80 });
    expect(from.get(2)).toEqual({ x: 180, y: 36, w: 60, h: 48 });
    expect(motionFrom(after, after)).toBeNull(); // nothing moved
    expect(motionFrom(lay([box(5, 0, 0)]), after)).toBeNull(); // nothing shared: a cut
  });
  it("goes between, slow at both ends, its strip and axes with it", () => {
    expect(ease(0)).toBe(0);
    expect(ease(0.5)).toBeCloseTo(0.5);
    expect(ease(1)).toBe(1);
    expect(ease(0.1)).toBeLessThan(0.1);
    const half = tween(after, motionFrom(before, after)!, 0.5);
    const moving = half.panels[0];
    expect(moving.rect).toEqual({ x: 100, y: 20, w: 100, h: 80 });
    expect(moving.strip).toEqual({ x: 100, y: 0, w: 100, h: 20 }); // above it, its height kept
    expect(moving.yAxis).toEqual({ x: 70, y: 20, w: 30, h: 80 }); // left of it
    expect(half.strips).toEqual([]); // a grid's strips: at the end
    expect(tween(after, motionFrom(before, after)!, 1)).toBe(after);
  });
  it("keeps what is past an edge at its size, and stretches what is along it", () => {
    const last = { x: 0, y: 100, w: 200, h: 100 };
    const now = { x: 10, y: 50, w: 100, h: 50 };
    expect(placeBy({ x: 0, y: 200, w: 200, h: 24 }, last, now)).toEqual({ x: 10, y: 100, w: 100, h: 24 }); // an x axis
    expect(placeBy({ x: 50, y: 100, w: 100, h: 100 }, last, now)).toEqual({ x: 35, y: 50, w: 50, h: 50 });
  });
});

describe("selections combined between panels", () => {
  const a: Brush = { x: [0, 1], y: null, panel: 1 };
  const b: Brush = { x: [2, 3], y: null, panel: 2, legend: { index: 0, levels: [1] } };
  // (as tests/test_combine_panels.py: test_parts)
  it("keeps a brush per panel, the one made last at the end, the legend's colours for all", () => {
    const both = withPart(a, b, 2)!;
    expect(both).toEqual({ ...b, and: [a] });
    expect(brushParts(both).map((p) => p.panel)).toEqual([1, 2]);
    expect(brushParts(both).every((p) => p.legend?.levels[0] === 1)).toBe(true);
    const again = withPart(both, { ...a, x: [5, 6] }, 1)!;
    expect(brushParts(again).map((p) => [p.panel, p.x])).toEqual([[2, [2, 3]], [1, [5, 6]]]);
  });
  it("takes one away, and the colours stay", () => {
    const both = withPart(a, b, 2);
    const left = withPart(both, null, 2);
    expect(left).toEqual({ ...a, legend: b.legend });
    expect(withPart(left, null, 1)).toEqual({ x: null, y: null, panel: null, legend: b.legend });
    expect(withPart(a, null, 1)).toBeNull();
  });
  it("knows a click's panel, and keeps a lasso when a colour is chosen", () => {
    expect(brushPanel({ x: null, y: null, panel: null, at: [[0, 0, 4], [1, 1, 4]] })).toBe(4);
    expect(brushPanel({ x: null, y: null, panel: null, at: [[0, 0, 4], [1, 1, 5]] })).toBeNull();
    const lasso: [number, number][] = [[0, 0], [1, 0], [0, 1]];
    expect(withLegend({ x: [0, 1], y: [0, 1], lasso }, { index: 0, levels: [2] }).lasso).toEqual(lasso);
  });
});
