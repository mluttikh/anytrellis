// TrellisView: one plot in the page. A header (title, the way back from an opened panel,
// the toolbar), then three stacked canvases: behind (panel backgrounds, gridlines; Canvas
// 2D), the marks (the GPU renderer, every panel a scissored viewport of one canvas), and in
// front (axes, strips, rules, crosshair, hover; Canvas 2D). The legend in a wrap's empty
// cells when it fits there, or under the plot.
//
// Each scale group (panels with the same domain) has one view range, so zooming or panning
// a panel moves every panel that shares its scale, also from an opened panel: back in the
// grid, the panels show what the opened one showed.
//
// Zooming: the wheel zooms x (Shift: y; over an axis: that axis), drag pans (over an axis:
// that axis alone), Shift+drag (or the toolbar's box zoom, z) draws a zoom box. A box
// follows the drag: mostly sideways zooms x alone, mostly up or down y alone, else both
// (the rule plotly.js uses); while it is drawn, the panels it will also zoom show where.
// Fitting y (y, the toolbar) keeps every y group fitted to its data in view as x changes,
// until y is zoomed by hand. u (or Cmd/Ctrl+Z) undoes a zoom, r resets all.
//
// Selecting (s, the toolbar): drag a brush, shaped like a zoom box; it selects the marks it
// meets in every panel (and, with link keys, every mark sharing a key with them); the rest
// fade. Drag the brush to move it; a click or Esc clears it. Python sees it on release.
//
// Opening a panel (double-click, Enter) shows it alone on the whole width ("small
// multiples, large singles", van den Elzen and van Wijk 2013); Page Up and Page Down step to
// the previous and next panel, keeping the zoom. Full screen (f, the toolbar) uses the
// browser's Fullscreen API on the plot's own element.
//
// Exporting (e, the toolbar): an image of the plot as shown, its zoom, selection, opened
// panel and theme, without the toolbar or what the pointer points at. paint() draws it on a
// 2D context: a canvas at PNG_SCALE for a PNG, or SvgContext for an SVG. It is copied, or
// downloaded, or (in a notebook) saved by Python next to the notebook.

import { type FrontState, type PanelView, type Theme, drawBack, drawFront, readTheme, rgbBytes } from "./drawing";
import { canCopyImages, canCopySvg, canDownload, copyPng, copySvg, download, fileName, NO_DOWNLOADS, PNG_SCALE, pageMeasure, paintHtml, SvgContext, svgMessage } from "./export";
import { SWARM_REACH, arrowHeads, dashPieces, swarm } from "./channels";
import { LegendMember, type LegendPlot } from "./figurelegend";
import { LegendBox } from "./legendbox";
import { type EndLabel, LABEL_SIZE, type LineLabel, endLabels, labelBox, lineGaps, lineLabels } from "./labels";
import { drawMarks } from "./renderers/canvas2d";
import { type FigurePlace, FigureMember } from "./align";
import { about, equalBox, fitEqual, linkedPanels, unitsPerPixel } from "./equal";
import { type Extent, fitted } from "./fit";
import { type Span, ZoomMember, sameSpan } from "./figurezoom";
import { numberFormat, sixDigits } from "./format";
import { OUTLINE, OUTLINE_KIND, type Reference, type Show, choices, comparedNote, howShown, outlineSet, referenceName, references, sameReference, shownAs } from "./compared";
import { type Frame, type Layout, type Rect, layout as computeLayout, panelName, panelShape, panelsBox } from "./layout";
import { MOTION_MS, motionFrom, reducedMotion, tween } from "./motion";
import { lookOf } from "./look";
import { Pager } from "./pager";
import { pageLabels, pageList, panelOrder, pinsOf } from "./pages";
import { createRenderer } from "./renderers/select";
import type { Draw, InstanceSet, Renderer } from "./renderers/renderer";
import { type Brush, type Highlight, type LegendChoice, type Selection, brushPanel, brushParts, filled, highlighted, inBoth, inPolygon, select, selectionColors, selects, simplify, toggleBin, toggleLegend, withLegend, withPart } from "./selection";
import { CANVAS_MOST, fitDpr, KIND_RECT } from "./renderers/renderer";

export type { Highlight } from "./selection";
import { type Hit, type HitPoint, type LayerData, type PanelMap, type Scene, barsAlongY, buildScene, bufferIds, hitPoint, inkLines, layerMap, panelMap, pick, xUnits, yExtent, yUnits } from "./scene";
import { type LinkState, combinedText } from "./savedlink";
import { formatHeight, formatValue } from "./ticks";
import { type Stop, nextStop, stopsOf } from "./stops";
import { type DataSource, type LegendSpec, type MarkLayerSpec, type Paging, type RendererPreference, type SavedView, type TableView, type TrellisSpec, type Zoom, isMark } from "./types";

/** Values on lines are placed again once a view has rested this long (ms). */
const VALUES_MS = 150;

/** Versions of the selected marks' sets: never used twice, as the renderers keep a set's
 * buffers by key and version (a selection cleared and made again under the same key must
 * not find the old one's colours). */
let selectionVersion = 0;

export interface ViewOptions {
  source: DataSource;
  renderer: RendererPreference;
  /** Python's tooltip columns for one instance of a layer (absent: none); `of`: the id of
   * the layer's coords as shown (a layer in detail). */
  tooltip?: (layer: number, instance: number, of: string) => Promise<string[][]>;
  /** The reader opened a panel (its name) or went back to all of them (null). */
  onFocus?: (name: string | null) => void;
  /** The reader chose what to compare the panels with, or none. */
  onCompare?: (ref: Reference | null) => void;
  /** The reader drew, moved or cleared the selection (on release). */
  onSelect?: (brush: Brush | null) => void;
  /** The brush as it is dragged (many times a second). */
  onBrushing?: (brush: Brush | null) => void;
  /** The reader cleared the link's selections, in every plot. */
  onClear?: () => void;
  /** The reader chose whether the link's selections are combined. */
  onCombine?: (combine: "all" | null) => void;
  /** The same of the plot's own panels (Trellis(link=)): the reader switched. */
  onCombinePanels?: (combine: "all" | null) => void;
  /** Save an exported image where Python runs (a notebook's folder); resolves with its
   * path. Absent (a saved page): the Export menu only copies and downloads. */
  onSaveFile?: (name: string, data: Blob) => Promise<string>;
  /** What the plot shows, a moment after it changes: its width and each scale group's
   * range (Python draws the same view in its images). */
  onView?: (view: ShownView) => void;
  /** The reader turned a page, sorted or filtered a paged wrap's panels. */
  onPaging?: (paging: Paging) => void;
  /** The table view's data (Python's, or the page's), or null: none. */
  table?: () => Promise<TableView | null>;
  /** The reader kept a view or deleted one (the views now). */
  onViews?: (views: Record<string, SavedView>) => void;
  /** Layers in detail were drawn (Python sends a highlight for them again). */
  onDetail?: () => void;
  /** The settings panel's changes, by name: Python applies them and sends the new spec
   * (rejects with what went wrong; the plot stays as it was). Absent (a saved page): the
   * panel offers "Copy as Python" alone. */
  onSettings?: (changes: Record<string, unknown>) => Promise<void>;
  /** The Python that makes the plot as it is now (Trellis.code), or null. */
  code?: () => string | null;
}

/** A layer Python sends in more detail for the view shown (a long line thinned less, dense
 * points as finer cells or points): spec layer `index` is drawn as `layer` while the spec's
 * own has coords `of`. */
export interface DetailLayer {
  index: number;
  of: string;
  layer: MarkLayerSpec;
}

export interface ShownView {
  width: number;
  x: [number, [number, number]][];
  y: [number, [number, number]][];
  /** The panels shown: index, width and height (CSS px). */
  panels: [number, number, number][];
}

/** How long the view stays put before it is reported. */
const VIEW_REPORT_MS = 250;
/** How long the paging stays put before Python hears of it (typing a filter). */
const PAGING_REPORT_MS = 200;

type ExportHow = "copy" | "copy-svg" | "png" | "svg" | "save-png" | "save-svg";


type Range = [number, number];
type Axis = "x" | "y";

interface Drag {
  kind: "pan" | "box" | "brush" | "lasso" | "move" | Axis;
  /** A lasso being drawn: the pointer's path (px). */
  path?: [number, number][];
  /** The view (index in views) where it started. */
  view: number;
  x: number;
  y: number;
  xr: Range;
  yr: Range;
  moved: boolean;
  /** The plot had the keys before: a click only giving them to it pins nothing. */
  focused: boolean;
}

type Mode = "pan" | "zoom" | "select" | "lasso";
const MODES: Mode[] = ["pan", "zoom", "select", "lasso"];
/** A lasso's most corners: more, and it is simplified (a query tests each). */
const LASSO_CORNERS = 64;

/** Two fingers on a panel: zooming (pinched apart or together) and panning (moved). */
interface Pinch {
  /** The view (index in views) under the fingers when they came down. */
  view: number;
  /** Where the fingers were, the axes they zoom (mostly side by side: x; one above the
   * other: y; else both), and the ranges and maps then. */
  a: [number, number];
  b: [number, number];
  axes: "x" | "y" | "xy";
  xr: Range;
  yr: Range;
  map: PanelMap;
}

/** A finger held down: after LONG_PRESS_MS without moving, the values there. */
interface Press {
  id: number;
  x: number;
  y: number;
  timer: ReturnType<typeof setTimeout>;
  moved: boolean;
  fired: boolean;
}

/** A long press (ms), and how far a finger may move in it (px). */
const LONG_PRESS_MS = 500;
const PRESS_SLOP = 8;

interface Snapshot {
  x: [number, Range][];
  y: [number, Range][];
  fitY: boolean;
}

/** A box zoom along one axis when the other side is this small (px; plotly.js's rule). */
const MIN_DRAG = 8;
const MIN_ZOOM = 20;
/** Wheel events this close together (ms) are one zoom, for undo. */
const WHEEL_GESTURE = 600;
const HISTORY = 100;

const ZOOM_SPEED = 0.0015;
const HOVER_RADIUS = 10;
/** The most series a tooltip lists at one x (then "n more"). */
const SERIES_ROWS = 20;

/** A tooltip's title line: the panel, the position (its axis title and value), the layer. */
interface TipHead {
  panel: string;
  x: [string, string] | null;
  layer: string;
}

/** A tooltip row: a label and a value, with a swatch of a series' colour; `strong`: the
 * series nearest the pointer. */
interface TipRow {
  label: string;
  value: string;
  color?: string;
  strong?: boolean;
}

/** The series at one x (``seriesAt``): top to bottom, `near` the one nearest the pointer. */
interface Across {
  x: number;
  rows: { label: string; y: number; py: number; color: string; r: number }[];
  near: number;
}

/** An instance's colour, as CSS. */
function colorOf(layer: LayerData, i: number): string {
  const c = layer.set.colors;
  return `rgb(${c[i * 4]},${c[i * 4 + 1]},${c[i * 4 + 2]})`;
}
/** A chip's width (px) besides its text: its button ("Why?"), edges and gaps. */
const CHIP_MORE = 56;
/** An opened panel's height (not full screen): the grid's, within these bounds. */
const FOCUS_MIN = 320;
const FOCUS_MAX_SCREEN = 0.85;
/** A legend right of the plot takes at most this share of its width (figure.py: RIGHT_MOST). */
const RIGHT_MOST = 0.35;
/** The narrowest plot whose header switches between marks and differences. */
const SWITCH_WIDTH = 560;
/** Beside a panel scrolled into view (px): some of the next one shows. */
const REVEAL = 30;
/** A box flipping between two widths at most this far apart (px) keeps the narrower: a
 * scrollbar that comes and goes with the plot's height (17 px on Windows). */
const FLIP_MAX = 30;
/** ... and goes back within this time (ms): a flip happens every frame. */
const FLIP_MS = 100;

/** The compared panel's marks in the others: the context grey (styling.py CONTEXT_COLOR),
 * at this share of their opacity. */
const GHOST = [184, 190, 198];
const GHOST_ALPHA = 0.7;

const ICONS = {
  pan: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M8 1.5v13M1.5 8h13M6 3.5l2-2 2 2M6 12.5l2 2 2-2M3.5 6l-2 2 2 2M12.5 6l2 2-2 2" /></svg>',
  table: '<svg viewBox="0 0 16 16" aria-hidden="true"><rect x="2" y="2.5" width="12" height="11" rx="1" /><path d="M2 6h12M2 9.5h12M6.5 6v7.5" /></svg>',
  help: '<svg viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="6.5" /><path d="M6.2 6.3a1.9 1.9 0 1 1 2.6 1.8c-.5.2-.8.6-.8 1.1v.5" /><path d="M8 11.6v.1" /></svg>',
  back: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M10 3 5 8l5 5" /></svg>',
  prev: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M10 4 6 8l4 4" /></svg>',
  next: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="m6 4 4 4-4 4" /></svg>',
  reset: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M3 8a5 5 0 1 0 1.5-3.5" /><path d="M3 2.5V5h2.5" /></svg>',
  expand: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M2.5 6V2.5H6M10 2.5h3.5V6M13.5 10v3.5H10M6 13.5H2.5V10" /></svg>',
  collapse: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M6 2.5V6H2.5M13.5 6H10V2.5M10 13.5V10h3.5M2.5 10H6v3.5" /></svg>',
  pin: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M6 2.5h4M7 2.5v4l-2.5 2.5h7L9 6.5v-4M8 9v4.5" /></svg>',
  compare: '<svg viewBox="0 0 16 16" aria-hidden="true"><rect x="2" y="4" width="7" height="7" rx="1" stroke-dasharray="1.6 1.4" /><rect x="7" y="5" width="7" height="7" rx="1" /></svg>',
  box: '<svg viewBox="0 0 16 16" aria-hidden="true"><rect x="2.5" y="2.5" width="8" height="8" stroke-dasharray="2 1.6" /><path d="m10.5 10.5 3 3" /></svg>',
  select: '<svg viewBox="0 0 16 16" aria-hidden="true"><rect x="2.5" y="4.5" width="11" height="7" rx="1" stroke-dasharray="2 1.6" /><path d="M6 8h4" /></svg>',
  lasso: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M8 2.5c3.3 0 5.5 1.7 5.5 3.7S11.3 9.9 8 9.9 2.5 8.2 2.5 6.2 4.7 2.5 8 2.5Z" stroke-dasharray="2 1.6" /><path d="M5.2 9.3c-.7 1.5-.3 3 1.3 4.2" /></svg>',
  export: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M8 2.5v7.5M5 7l3 3 3-3M2.5 10.5v3h11v-3" /></svg>',
  settings: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M2.5 4.5h11M2.5 11.5h11" /><circle cx="6" cy="4.5" r="1.8" /><circle cx="10.5" cy="11.5" r="1.8" /></svg>',
  fitY: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M3 2.5h10M3 13.5h10M8 5v6M6 7l2-2 2 2M6 9l2 2 2-2" /></svg>',
};

export class TrellisView {
  readonly root: HTMLDivElement;
  /** The element it is drawn in: a figure's cell. */
  private readonly host: HTMLElement;
  private readonly header: HTMLDivElement;
  private readonly heading: HTMLDivElement;
  private readonly toolbar: HTMLDivElement;
  private readonly backButton: HTMLButtonElement;
  private readonly resetButton: HTMLButtonElement;
  /** The drag mode, one of three always on: pan, box zoom, select. */
  private readonly modeButtons: Record<Mode, HTMLButtonElement>;
  private readonly boxButton: HTMLButtonElement;
  private readonly selectButton: HTMLButtonElement;
  private readonly fitButton: HTMLButtonElement;
  private readonly fullButton: HTMLButtonElement;
  private readonly exportButton: HTMLButtonElement;
  /** The Export menu: copy, download or save an image of the plot (e). */
  private readonly exportMenu: HTMLDivElement;
  private readonly legend: HTMLDivElement;
  private readonly subtitle: HTMLDivElement;
  private readonly caption: HTMLDivElement;
  /** The rows left out, under the caption: in images, and where the header has no room for
   * a chip. */
  private readonly leftOut: HTMLDivElement;
  /** The panel compared with, under an image (the page has a chip). */
  private readonly comparedLine: HTMLDivElement;
  private comparedSaid: { scene: Scene; refs: number[]; shown: string; text: string | null } | null = null;
  /** A grid's panel compared with: as its row, its column or itself. */
  private readonly compareMenu: HTMLDivElement;
  private comparePanel: number | null = null;
  private readonly stage: HTMLDivElement;
  /** Holds the stage, scrolled sideways when its panels need more than the plot's width. */
  private readonly scroller: HTMLDivElement;
  /** Holds the scroller and what is said over the plot (status, notices). */
  private readonly frame: HTMLDivElement;
  private readonly back: HTMLCanvasElement;
  private readonly front: HTMLCanvasElement;
  private readonly tip: HTMLDivElement;
  private readonly status: HTMLDivElement;
  private readonly notice: HTMLDivElement;
  /** What the plot shows that differs from its start (zoomed, selected, filtered), each
   * with its way back; in the header, so the plot does not move when one appears. */
  private readonly chips: HTMLDivElement;
  private chipsKey = "";
  /** Keys and mouse, the renderer and the version (?). */
  private readonly help: HTMLDivElement;
  private readonly helpButton: HTMLButtonElement;
  private readonly tableButton: HTMLButtonElement;
  private readonly tableView: HTMLDivElement;
  private tableFor: TrellisSpec | null = null;
  /** Says what the arrow keys reach, for a screen reader (polite: after what it reads). */
  private readonly announcer: HTMLDivElement;
  private announceTimer: ReturnType<typeof setTimeout> | undefined;
  /** The arrow keys' mark (in a panel opened, or a plot of one panel), and the stops of
   * the panel they step through (for a scene, a panel and what is hidden). */
  private markAt: { panel: number; stop: Stop } | null = null;
  private stopCache: { scene: Scene; panel: number; hidden: string; stops: Stop[] } | null = null;
  private rendererName = "";
  private renderer: Renderer | null = null;
  private rendererReady: Promise<void>;
  private spec: TrellisSpec | null = null;
  private scene: Scene | null = null;
  /** Layers drawn in more detail than the spec's (Python, for the view shown), by index. */
  private readonly detail = new Map<number, MarkLayerSpec>();
  private detailQueue: Promise<void> = Promise.resolve();
  /** The spec last given, loaded (or failed). */
  private specLoaded: Promise<void> = Promise.resolve();
  private lay: Layout | null = null;
  /** The panels moving to their places (motion.ts): where each started, and when. */
  private motion: { from: Map<number, Rect>; start: number } | null = null;
  /** The next layout moves the panels there (a sort, filter, page, or a panel opened). */
  private moveNext = false;
  private theme: Theme;
  private xView = new Map<number, Range>();
  private yView = new Map<number, Range>();
  private views: PanelView[] = [];
  private frameRequested = false;
  private frameId = 0;
  private front_: FrontState = { crossX: null, crossGroup: null, hovers: [], hoverPanel: null, pins: [], pinPanel: null, readout: null, box: null, ghosts: [], brushes: [], lassos: [], texts: [], ends: [], values: [], ring: null };
  /** A tooltip pinned by a click (null: none), and the views it was pinned in. */
  private pinned: HTMLDivElement | null = null;
  private pinnedAt = "";
  private drag: Drag | null = null;
  /** What plain drag does: pan, draw a zoom box, or draw a brush. Shift+drag: a zoom box
   * (in zoom mode: pan). */
  private mode: Mode = "pan";
  /** The selection: a brush (axis units), the marks it selects, and the sets drawing it. */
  private brush: Brush | null = null;
  private selection: Selection | null = null;
  private selectionSets: ({ dim: InstanceSet; hi: InstanceSet } | null)[] = [];
  /** A linked plot's selection, shown when there is no brush here. */
  private highlight: Highlight | null = null;
  /** Its link, for the header (null: not linked). */
  private link: LinkState | null = null;
  /** "all": a brush in each panel, and what is in all of them selected (Trellis(combine=)). */
  private combine: "all" | null = null;
  /** What its own brush selects, whatever linked plots do (null: no brush). */
  private own: Selection | null = null;
  /** The legends drawn (legendbox.ts). */
  private readonly legendBox: LegendBox;
  /** The legend entry hovered: its marks stand out (not a selection). */
  private preview: LegendChoice | null = null;
  /** The legend entry shown alone (a double-click), and its layers' instances as drawn. */
  private isolated: { index: number; level: number } | null = null;
  private isolatedSets: (InstanceSet | null)[] = [];
  private readonly settingsButton: HTMLButtonElement;
  private readonly settingsPanel: HTMLDivElement;
  /** Settings sent to Python, not yet answered: the panel waits. */
  private settingsBusy = false;
  /** Fingers on the stage (pointer id: where), a pinch of two, a press of one. */
  private touches = new Map<number, [number, number]>();
  private pinch: Pinch | null = null;
  private press: Press | null = null;
  /** "Two fingers to pan and zoom" said once (one finger scrolled the page). */
  private toldTouch = false;
  /** The pointer is over a line's end label (labels.ts). */
  private overEnd = false;
  /** Dashed lines' dashes, per set and panel, and the scales they were cut at. */
  private dashSets = new Map<string, { source: InstanceSet; version: number; sx: number; sy: number; set: InstanceSet }>();
  /** The selection before a legend entry's click (a double-click puts it back). */
  private beforeClick: Brush | null = null;
  /** Every y group follows its data in view as x changes. */
  private fitY = false;
  private needFit = false;
  private history: Snapshot[] = [];
  private lastWheel = 0;
  private hoverKey = "";
  /** The brush as a move started. */
  private dragBrush: Brush | null = null;
  /** Of it, the one being moved. */
  private dragPart: Brush | null = null;
  private needSelect = false;
  /** The values written on each panel's lines: what they were placed for (the lines and the
   * text, the view), and the view last seen and since when. */
  private values = new Map<number, { made: string; view: string; seen: string; moved: number; labels: LineLabel[] }>();
  private valuesTimer = 0;
  private gapSets = new Map<string, { source: InstanceSet; labels: LineLabel[]; sx: number; sy: number; set: InstanceSet }>();
  private tipRequest = 0;
  /** The panel under the pointer (index in spec.panels), for Enter. */
  private pointerPanel: number | null = null;
  private readonly tools: HTMLDivElement;
  private readonly openTool: HTMLButtonElement;
  private readonly pinTool: HTMLButtonElement;
  private readonly compareTool: HTMLButtonElement;
  /** The panel the tools are on. */
  private toolPanel: number | null = null;
  /** The opened panel (index in spec.panels), or null: all of them. */
  private focused: number | null = null;
  /** The panel drawn faintly in every other (its name: it stays as the spec changes). */
  private compareRef: Reference | null = null;
  private refsOf: { spec: TrellisSpec; ref: Reference; refs: number[] | null } | null = null;
  /** The panel the arrow keys have reached (a ring round it), or null. */
  private ring: number | null = null;
  /** Grey copies of the layers' instances: the compared panel's, drawn in the others. */
  private ghostSets = new Map<LayerData, InstanceSet>();
  /** Outlines of bars and areas behind a panel's own, by layer and panel. */
  private outlineSets = new Map<string, { source: InstanceSet; ink: string; set: InstanceSet }>();
  /** Swarmed points' layers: their places at the band's middle, and the panel sizes their
   * swarm was laid out at. */
  private swarms = new WeakMap<LayerData, { home: Float64Array; key: string }>();
  /** A panel to open once the spec is in (the name Python asked for). */
  private pendingFocus: string | null = null;
  /** A zoom given before the spec came (Python's show_view, a saved page's). */
  private pendingZoom: Zoom | null = null;
  private savedViews: Record<string, SavedView> = {};
  /** The view last shown or kept (of views alike, the bar names it). */
  private lastView: string | null = null;
  /** The zoom the bar's view name was found for. */
  private zoomKey = "";
  private gridHeight = 0;
  /** Each axis's part in a figure's plots that share its range and zoom together
   * (figurezoom.ts), or null: its zoom is its own. */
  private zooms: Record<Axis, ZoomMember | null> = { x: null, y: null };
  /** Its part in a figure that lines up its plots (setFigure), or null. */
  private figure: FigureMember | null = null;
  /** Its part in a figure that shows its plots' legends (setFigure), or null: its own. */
  private legendHub: LegendMember | null = null;
  private legendOrder = 0;
  private readonly pager: Pager;
  /** A paged wrap's page, sort and filters, and the panels they show, in order (null: it
   * does not page). */
  private paging: Paging = {};
  private order: number[] | null = null;
  /** The panels of each page, in order (null: it does not page). */
  private pageList: number[][] | null = null;
  private pagingTimer: ReturnType<typeof setTimeout> | undefined;
  /** The notice says the panels shown are loading. */
  private loading = false;
  private readonly empty: HTMLDivElement;
  private noticeTimer: ReturnType<typeof setTimeout> | undefined;
  private viewTimer: ReturnType<typeof setTimeout> | undefined;
  /** The view last reported (as JSON), so an unchanged one is not sent again. */
  private reportedView = "";
  private readonly resizeObserver: ResizeObserver;
  private readonly themeObserver: MutationObserver;
  private readonly abort = new AbortController();
  private width = 0;
  /** The stage's width: the plot's, or what its panels need when that is more. */
  private stageWidth = 0;
  /** The width laid out before `width`, and two widths the plot's box flips between (the
   * narrower first), while it does: see steadyWidth. */
  private widthBefore = 0;
  private widthAt = 0;
  private flip: [number, number] | null = null;
  private dpr = 1;
  private specVersion = 0;
  private destroyed = false;

  constructor(
    host: HTMLElement,
    private readonly opts: ViewOptions,
  ) {
    this.root = el("div", "atr-root");
    this.root.tabIndex = 0;
    // a figure, named by its description (Python's, or alt=): the canvases say nothing
    this.root.setAttribute("role", "figure");
    this.header = el("div", "atr-header");
    this.heading = el("div", "atr-heading");
    this.toolbar = el("div", "atr-toolbar");
    this.backButton = button(ICONS.back, "All panels (Backspace)", () => this.setFocus(null, true));
    this.backButton.hidden = true;
    this.resetButton = button(ICONS.reset, "Reset zoom (r)", () => this.resetZoom());
    const panButton = button(ICONS.pan, "Pan: drag moves the view", () => this.setMode("pan"));
    this.boxButton = button(ICONS.box, "Box zoom: drag a box (z; Shift+drag at any time)", () => this.setMode("zoom"));
    this.selectButton = button(ICONS.select, "Select: drag a brush, or click marks (s)", () => this.setMode("select"));
    const lassoButton = button(ICONS.lasso, "Lasso: draw round the marks to select, or click them (l)", () => this.setMode("lasso"));
    this.modeButtons = { pan: panButton, zoom: this.boxButton, select: this.selectButton, lasso: lassoButton };
    const modes = el("div", "atr-segmented");
    modes.setAttribute("role", "radiogroup");
    modes.setAttribute("aria-label", "Drag");
    for (const [mode, b] of Object.entries(this.modeButtons) as [Mode, HTMLButtonElement][]) {
      b.setAttribute("role", "radio");
      b.setAttribute("aria-checked", String(mode === "pan"));
      b.tabIndex = mode === "pan" ? 0 : -1;
      modes.append(b);
    }
    // a radio group: the arrows move along it, choosing as they go
    modes.addEventListener("keydown", (e) => {
      const order = MODES;
      const step = e.key === "ArrowRight" || e.key === "ArrowDown" ? 1 : e.key === "ArrowLeft" || e.key === "ArrowUp" ? -1 : 0;
      if (!step) return;
      const next = order[(order.indexOf(this.mode) + step + order.length) % order.length];
      this.setMode(next);
      this.modeButtons[next].focus();
      e.preventDefault();
      e.stopPropagation();
    });
    this.fitButton = button(ICONS.fitY, "Fit y to the data in view (y)", () => this.setFitY(!this.fitY, true));
    this.fitButton.setAttribute("aria-pressed", "false");
    this.helpButton = button(ICONS.help, "Keys and mouse (?)", () => this.toggleHelp());
    this.helpButton.setAttribute("aria-haspopup", "dialog");
    this.helpButton.setAttribute("aria-expanded", "false");
    this.tableButton = button(ICONS.table, "Table: the panels' statistics and the rows (t)", () => this.toggleTable());
    this.tableButton.setAttribute("aria-haspopup", "dialog");
    this.tableButton.setAttribute("aria-expanded", "false");
    this.tableButton.hidden = !opts.table;
    this.tableView = el("div", "atr-help atr-table-view");
    this.tableView.setAttribute("role", "dialog");
    this.tableView.setAttribute("aria-label", "The plot as a table");
    this.tableView.tabIndex = -1;
    this.tableView.hidden = true;
    this.announcer = el("div", "atr-sr");
    this.announcer.setAttribute("aria-live", "polite");
    this.announcer.setAttribute("aria-atomic", "true");
    this.help = el("div", "atr-help");
    this.help.setAttribute("role", "dialog");
    this.help.setAttribute("aria-label", "Keys and mouse");
    this.help.tabIndex = -1;
    this.help.hidden = true;
    this.chips = el("div", "atr-chips");
    this.chips.setAttribute("aria-live", "polite");
    this.fullButton = button(ICONS.expand, "Full screen (f)", () => this.toggleFullscreen());
    this.fullButton.hidden = !document.fullscreenEnabled; // in some frames (and iPhones): none
    this.exportButton = button(ICONS.export, "Export an image: copy or download a PNG or SVG (e)", () => this.toggleExport());
    this.exportButton.setAttribute("aria-haspopup", "menu");
    this.exportButton.setAttribute("aria-expanded", "false");
    this.exportMenu = el("div", "atr-export");
    this.exportMenu.setAttribute("role", "menu");
    this.exportMenu.hidden = true;
    this.settingsButton = button(ICONS.settings, "Settings: layout, scales, colour, order; Copy as Python (,)", () => this.toggleSettings());
    this.settingsButton.setAttribute("aria-haspopup", "dialog");
    this.settingsButton.setAttribute("aria-expanded", "false");
    this.settingsButton.hidden = true;
    this.settingsPanel = el("div", "atr-settings");
    this.settingsPanel.setAttribute("role", "dialog");
    this.settingsPanel.setAttribute("aria-label", "Settings");
    this.settingsPanel.tabIndex = -1;
    this.settingsPanel.hidden = true;
    this.toolbar.append(this.backButton, modes, this.fitButton, this.resetButton, this.tableButton, this.settingsButton, this.exportButton, this.helpButton, this.fullButton);
    this.header.append(this.heading, this.chips, this.toolbar);
    this.pager = new Pager((paging) => this.setPaging(paging, true), {
      show: (name) => this.showView(name, true),
      save: (name) => this.keepView(name),
      drop: (name) => this.dropView(name),
    });
    this.pager.el.hidden = true;
    this.legendBox = new LegendBox();
    this.legend = this.legendBox.el;
    this.subtitle = el("div", "atr-subtitle");
    this.subtitle.hidden = true;
    this.caption = el("div", "atr-caption");
    this.caption.hidden = true;
    this.leftOut = el("div", "atr-caption atr-left-out");
    this.leftOut.hidden = true;
    this.comparedLine = el("div", "atr-caption");
    this.comparedLine.hidden = true;
    this.stage = el("div", "atr-stage");
    this.back = el("canvas", "atr-canvas");
    this.front = el("canvas", "atr-canvas atr-front");
    this.tip = el("div", "atr-tip");
    this.status = el("div", "atr-status");
    this.notice = el("div", "atr-notice");
    this.notice.hidden = true;
    this.notice.setAttribute("role", "status");
    this.empty = el("div", "atr-empty");
    this.empty.hidden = true;
    // on a panel under the pointer (or the arrow keys' ring): open, pin, compare
    this.tools = el("div", "atr-panel-tools");
    this.tools.hidden = true;
    this.openTool = button(ICONS.expand, "Open this panel (Enter, double-click)", () => this.toolPanel !== null && this.setFocus(this.toolPanel, true));
    this.pinTool = button(ICONS.pin, "Pin: first on every page (p)", () => this.toolPanel !== null && this.togglePin(this.toolPanel));
    this.compareTool = button(ICONS.compare, "Compare with this: its marks in every panel (c)", () => this.toolPanel !== null && this.toggleCompare(this.toolPanel));
    this.compareMenu = el("div", "atr-export atr-compare-menu");
    this.compareMenu.setAttribute("role", "menu");
    this.compareMenu.setAttribute("aria-label", "Compare the panels with");
    this.compareMenu.hidden = true;
    this.tools.append(this.openTool, this.pinTool, this.compareTool);
    for (const type of ["pointerdown", "pointermove", "pointerup", "dblclick", "wheel"]) this.tools.addEventListener(type, (e) => e.stopPropagation());
    // the stage scrolls sideways when its panels need more than the plot's width; what is
    // said over the plot stays in view
    this.stage.append(this.back, this.front, this.tools, this.tip);
    this.scroller = el("div", "atr-scroll");
    this.scroller.append(this.stage);
    this.scroller.addEventListener("scroll", () => this.markEdges(), { passive: true });
    this.frame = el("div", "atr-frame");
    this.frame.append(this.scroller, this.status, this.notice, this.empty);
    this.root.append(this.header, this.subtitle, this.pager.el, this.frame, this.legend, this.caption, this.leftOut, this.comparedLine, this.exportMenu, this.compareMenu, this.settingsPanel, this.help, this.tableView, this.announcer);
    host.append(this.root);
    this.host = host;
    this.theme = readTheme(this.root);
    this.rendererReady = this.makeRenderer(opts.renderer);
    this.resizeObserver = new ResizeObserver(() => this.relayout());
    this.resizeObserver.observe(this.root);
    // the host's theme (light or dark) changes: read the colours again (data-md-color-scheme:
    // the documentation's light/dark toggle)
    this.themeObserver = new MutationObserver(() => {
      this.theme = readTheme(this.root);
      this.request();
    });
    const themeAttributes = ["class", "data-theme", "data-jp-theme-light", "data-md-color-scheme"];
    for (const target of [document.documentElement, document.body]) {
      this.themeObserver.observe(target, { attributes: true, attributeFilter: themeAttributes });
    }
    // the system's colours turned on or off (Windows High Contrast), or its light or dark:
    // the colours read again, the plot drawn again
    if (typeof matchMedia === "function") {
      for (const query of ["(forced-colors: active)", "(prefers-color-scheme: dark)"]) {
        matchMedia(query).addEventListener("change", () => this.relayout(), { signal: this.abort.signal });
      }
    }
    this.listen();
  }

  private async makeRenderer(pref: RendererPreference, skip: string[] = []): Promise<void> {
    const make = (): HTMLCanvasElement => {
      const c = el("canvas", "atr-canvas atr-marks");
      this.stage.insertBefore(c, this.front);
      return c;
    };
    try {
      const { renderer } = await createRenderer(pref, make, skip as never);
      if (this.destroyed) {
        renderer.destroy();
        return;
      }
      this.renderer = renderer;
      renderer.onFailure = (reason) => {
        console.warn(`[anytrellis] ${reason}; falling back`);
        const failed = renderer.kind;
        renderer.destroy();
        renderer.canvas.remove();
        this.renderer = null;
        this.rendererReady = this.makeRenderer("auto", [...skip, failed]).then(() => this.relayout());
      };
      this.rendererName = renderer.description;
      if (!this.help.hidden) this.fillHelp();
      this.root.dataset.renderer = renderer.kind;
    } catch (err) {
      this.setStatus(`Cannot draw: ${err instanceof Error ? err.message : String(err)}`);
    }
  }

  /** Show a spec: wait for its buffers, then draw it. */
  setSpec(spec: TrellisSpec): Promise<void> {
    const loading = this.loadSpec(spec);
    this.specLoaded = loading.catch(() => {});
    return loading;
  }

  private async loadSpec(spec: TrellisSpec): Promise<void> {
    const version = ++this.specVersion;
    if (!spec || !spec.panels) return;
    this.reportedView = ""; // a new spec: report the view again
    await Promise.all([this.opts.source.ensure(bufferIds(spec)), this.rendererReady]);
    if (version !== this.specVersion || this.destroyed) return;
    const old = this.spec;
    const openName = this.pendingFocus ?? (old && this.focused !== null ? panelName(old, this.focused) : null);
    this.spec = spec;
    this.settingsButton.hidden = !spec.settings && !this.opts.code?.();
    if (!this.settingsPanel.hidden) {
      if (this.settingsButton.hidden) this.toggleSettings(false);
      else this.fillSettings();
    }
    this.detail.clear(); // Python sends them again for the view shown
    this.unpin();
    this.isolated = null;
    this.isolatedSets = [];
    this.values.clear();
    this.gapSets.clear();
    this.outlineSets.clear();
    this.preview = null;
    this.scene = buildScene(spec, this.opts.source);
    this.renderer?.retain(new Set(this.scene.layers.map((l) => l.set.key)));
    // keep the zoom when only the layers changed (same domains)
    const same = old !== null && JSON.stringify(old.panels) === JSON.stringify(spec.panels);
    if (!same) {
      this.resetViews();
      this.history = [];
      this.setFitY(spec.fit_y === true, false);
    }
    if (spec.equal && this.fitY) this.setFitY(false, false);
    this.fitButton.hidden = spec.y.kind === "band" || !!spec.equal;
    this.selectionSets = [];
    this.needSelect = false;
    this.computeSelection();
    // the opened panel stays open when the new spec still has it
    this.pendingFocus = null;
    this.focused = this.indexOf(openName);
    this.motion = null; // a new spec: in its places at once
    this.moveNext = false;
    this.computeOrder();
    this.joinZooms(spec);
    if (this.pendingZoom) {
      this.applyZoom(this.pendingZoom);
      this.pendingZoom = null;
    }
    this.renderLegend(spec.legends);
    this.setStatus(null);
    this.updateHeader();
    this.relayout();
    this.updateLoading();
  }

  /** Layers in more detail for the view shown (Python): drawn instead of the spec's, in the
   * order sent, each once its buffers are here. One whose buffers Python no longer has was
   * replaced by a later message. */
  setDetail(layers: DetailLayer[]): Promise<void> {
    // (a spec still loading, or the renderer starting: its layers are wanted after)
    this.detailQueue = this.detailQueue.then(() => this.specLoaded).then(() => this.applyDetail(layers)).catch((err) => console.warn("[anytrellis] detail:", err));
    return this.detailQueue;
  }

  private async applyDetail(layers: DetailLayer[]): Promise<void> {
    const spec = this.spec;
    const ofSpec = (d: DetailLayer): boolean => {
      const l = spec?.layers[d.index];
      return !!l && (isMark(l) || l.type === "text") && l.coords.id === d.of;
    };
    const fits = layers.filter(ofSpec);
    if (!spec || !fits.length) return;
    const ids = (d: DetailLayer): string[] => bufferIds({ ...spec, layers: [d.layer] });
    await this.opts.source.ensure(fits.flatMap(ids));
    if (this.spec !== spec || this.destroyed) return;
    const source = this.opts.source;
    const here = fits.filter((d) => ids(d).every((id) => source.has(id)));
    if (!here.length) return;
    for (const d of here) this.detail.set(d.index, d.layer);
    this.scene = buildScene(this.shownSpec(spec), source, this.scene);
    this.renderer?.retain(new Set(this.scene.layers.map((l) => l.set.key)));
    this.selectionSets = [];
    this.needSelect = false;
    this.computeSelection();
    this.clearHover();
    this.request();
    this.updateLoading();
    this.opts.onDetail?.();
  }

  /** "Loading" while a panel shown has data Python has not sent yet (a paged plot turned
   * to a page further than the next or the previous one). */
  private updateLoading(): void {
    const spec = this.spec;
    if (!spec) return;
    const shown = this.focused !== null ? [this.focused] : (this.pagePanels() ?? []);
    const layers = this.shownSpec(spec).layers;
    const missing = shown.some((p) => layers.some((l) => "panels" in l && l.panels && !l.panels.includes(p)));
    if (missing) {
      this.loading = true;
      this.notice.textContent = "Loading the panels…";
      this.notice.hidden = false;
      clearTimeout(this.noticeTimer);
    } else if (this.loading) {
      this.loading = false;
      this.notice.hidden = true;
    }
  }

  /** The spec as drawn: with the layers in detail. */
  private shownSpec(spec: TrellisSpec): TrellisSpec {
    if (!this.detail.size) return spec;
    return { ...spec, layers: spec.layers.map((l, i) => this.detail.get(i) ?? l) };
  }

  /** The buffers the plot draws now. */
  shownBufferIds(): string[] {
    return this.spec ? bufferIds(this.shownSpec(this.spec)) : [];
  }

  /** Open the panel named `name` (Python: Trellis.open), or none. */
  setFocusName(name: string | null): void {
    if (!this.spec) {
      this.pendingFocus = name;
      return;
    }
    const index = this.indexOf(name);
    if (index !== this.focused) this.setFocus(index, false);
  }

  /** Show a message of Python's over the plot. */
  showNotice(text: string): void {
    this.notify(text, 8000);
  }

  /** Draw a reference's marks faintly in the other panels (Python: Trellis.compare), or none. */
  setCompare(ref: Reference | null): void {
    if (sameReference(ref, this.compareRef)) return;
    this.compareRef = ref;
    this.updateTools();
    this.request();
  }

  /** The panel each panel is compared with (compared.ts: references), or null. */
  private compared(): number[] | null {
    const ref = this.compareRef;
    if (ref === null || !this.spec) return null;
    if (this.refsOf?.spec !== this.spec || this.refsOf.ref !== ref) this.refsOf = { spec: this.spec, ref, refs: references(this.spec, ref) };
    return this.refsOf.refs;
  }

  /** ... whose marks are drawn in grey: none where the values are differences. */
  private ghostRefs(): number[] | null {
    return this.spec?.difference || howShown(this.compareRef) !== "marks" ? null : this.compared();
  }

  /** Whether the reader can choose what to compare with: not in a saved page of differences,
   * which are Python's to make. */
  private canCompare(): boolean {
    return !!this.opts.onCompare || !this.spec?.difference;
  }

  /** Whether panel `index` is (one of those) compared with. */
  private isReference(index: number): boolean {
    return this.compared()?.[index] === index;
  }

  /** The reader's choice of what to compare the panels with, or none. */
  private compareWith(ref: Reference | null): void {
    if (!this.spec) return;
    if (!this.canCompare()) {
      this.notify("Comparing in another way needs Python: this page has the differences only");
      return;
    }
    this.compareRef = ref;
    this.opts.onCompare?.(ref);
    const name = ref === null ? "" : referenceName(this.spec, ref);
    const said = { marks: `Every panel compared with ${name}`, difference: `Every panel minus ${name}`, percent: `Every panel's difference from ${name}, in percent` };
    this.notify(ref === null ? "Compared with none" : said[howShown(ref)]);
    this.updateTools();
    this.request();
  }

  /** Compare the panels with `index` (again: with none); in a grid, a menu asks whether with
   * its row, its column or itself. */
  private toggleCompare(index: number): void {
    const spec = this.spec;
    if (!spec) return;
    const open = !this.compareMenu.hidden;
    this.compareMenu.hidden = true;
    if (open) return;
    if (this.isReference(index)) {
      this.compareWith(null);
      return;
    }
    const show = howShown(this.compareRef); // another reference, shown as this one
    const ways = choices(spec, index).map((ref) => shownAs(ref, show));
    if (ways.length === 1 || !this.canCompare()) {
      this.compareWith(ways[0]);
      return;
    }
    const words = [
      ["This row", "each panel with the one in its column"],
      ["This column", "each panel with the one in its row"],
      ["This panel", "every panel with this one"],
    ];
    this.compareMenu.replaceChildren(
      ...ways.map((ref, i) => {
        const b = el("button", "atr-export-item");
        b.type = "button";
        b.setAttribute("role", "menuitem");
        const { row, col } = ref as { row?: string; col?: string };
        const name = [row, col].filter((t) => t !== undefined).join(" · ");
        b.append(el("span", "", `${words[i][0]}: ${name}`), el("span", "atr-export-note", words[i][1]));
        b.addEventListener("click", (e) => {
          e.stopPropagation();
          this.leaveCompareMenu();
          this.compareWith(ref);
        });
        return b;
      }),
    );
    this.hideTip();
    this.comparePanel = index;
    this.compareMenu.hidden = false;
    // under the button (or the panel's top right), inside the plot
    const box = this.lay?.panels.find((b) => b.index === index);
    if (!box) return;
    const root = this.root.getBoundingClientRect();
    const stage = this.stage.getBoundingClientRect();
    const top = stage.top - root.top + (box.strip ? box.strip.y + box.strip.h : box.rect.y + 24);
    const left = stage.left - root.left + box.rect.x + box.rect.w - this.compareMenu.offsetWidth;
    const most = (v: number, room: number): number => Math.max(4, Math.min(v, room - 4));
    this.compareMenu.style.left = `${most(left, root.width - this.compareMenu.offsetWidth)}px`;
    this.compareMenu.style.top = `${most(top, root.height - this.compareMenu.offsetHeight)}px`;
    (this.compareMenu.firstElementChild as HTMLElement | null)?.focus({ preventScroll: true });
  }

  /** Close the menu, back to the panel it was for: the keys act on that one again, which the
   * pointer left without moving when the menu opened under it. */
  private leaveCompareMenu(): void {
    this.compareMenu.hidden = true;
    this.pointerPanel ??= this.comparePanel;
    this.root.focus({ preventScroll: true });
  }

  /** The panels pinned to the front of every page (indices), when the plot pages a wrap. */
  private pins(): number[] {
    const spec = this.spec;
    if (!spec?.pages || spec.pages.grid) return [];
    const out: number[] = [];
    for (const name of this.paging.pinned ?? []) {
      const i = this.indexOf(name);
      if (i !== null) out.push(i);
    }
    return pinsOf(out, spec.pages.rows * spec.pages.cols);
  }

  /** Whether panels can be pinned: the plot pages a wrap (its panels move, a grid's not). */
  private pinnable(): boolean {
    return !!this.spec?.pages && !this.spec.pages.grid && this.spec.pages.rows * this.spec.pages.cols > 1;
  }

  /** Pin panel `index` first on every page (again: unpin it). */
  private togglePin(index: number): void {
    const spec = this.spec;
    if (!spec || !this.pinnable()) {
      this.notify("Pinning keeps panels first on every page: this plot has one page");
      return;
    }
    const name = panelName(spec, index);
    const have = this.paging.pinned ?? [];
    const on = !have.includes(name);
    const per = spec.pages!.rows * spec.pages!.cols;
    if (on && this.pins().length >= per - 1) {
      this.notify(`At most ${per - 1} pinned: a page needs a place for another`);
      return;
    }
    const pinned = on ? [...have, name] : have.filter((n) => n !== name);
    this.setPaging({ ...this.paging, pinned }, true);
    this.notify(on ? `${name} pinned: first on every page` : `${name} unpinned`);
    this.updateTools();
  }

  // ---- views ------------------------------------------------------------------------------

  /** The views kept (Python's save_view, a saved page's), in the Views menu. */
  setViews(views: Record<string, SavedView> | null): void {
    this.savedViews = { ...(views ?? {}) };
    this.updateHeader();
  }

  get keptViews(): Record<string, SavedView> {
    return { ...this.savedViews };
  }

  /** What the plot shows now, as a view. */
  currentView(): SavedView {
    const spec = this.spec;
    const z = this.zoomState();
    return {
      ...this.paging,
      open: spec && this.focused !== null ? panelName(spec, this.focused) : null,
      compare: this.compareRef,
      zoom: { x: z.x, y: z.y },
    };
  }

  /** Show the view kept as `name`; `user`: the reader chose it (tell Python). */
  showView(name: string, user = false): boolean {
    const view = this.savedViews[name];
    if (!view || !this.spec) return false;
    const { open, compare, zoom, ...paging } = view;
    let said = false;
    this.setPaging(paging, user);
    const index = this.indexOf(open ?? null);
    if (index !== this.focused) this.setFocus(index, user);
    const how = (ref: Reference | null): boolean => howShown(ref) !== "marks";
    if (!this.opts.onCompare && !sameReference(compare ?? null, this.compareRef) && (how(compare ?? null) || how(this.compareRef))) {
      this.notify(`View: ${name}, but not its comparison: that needs Python`, 6000); // (kept below)
      said = true;
    } else if (!sameReference(compare ?? null, this.compareRef)) {
      this.compareRef = compare ?? null;
      if (user) this.opts.onCompare?.(this.compareRef);
      this.updateTools();
    }
    this.lastView = name;
    this.setZoom(zoom ?? null);
    if (!said) this.notify(`View: ${name}`);
    this.updateHeader();
    return true;
  }

  /** Keep what the plot shows as the view `name` (one of that name: replaced). */
  private keepView(name: string): void {
    const had = name in this.savedViews;
    this.savedViews = { ...this.savedViews, [name]: this.currentView() };
    this.lastView = name;
    this.opts.onViews?.(this.keptViews);
    this.notify(had ? `View ${name} kept again, as shown now` : `View ${name} kept`);
    this.updateHeader();
  }

  private dropView(name: string): void {
    const { [name]: _, ...rest } = this.savedViews;
    this.savedViews = rest;
    this.opts.onViews?.(this.keptViews);
    this.notify(`View ${name} deleted`);
    this.updateHeader();
  }

  /** The view kept that the plot shows (its page, sort, filters, pins, opened and
   * compared panels and zoom), or null. */
  private viewShown(): string | null {
    const spec = this.spec;
    if (!spec) return null;
    const now = this.currentView();
    // the zoom: the ranges that differ from the start's, to 6 digits (none: as it starts)
    const start = new Map<string, Range>();
    for (const p of spec.panels) {
      start.set(`x${p.xg}`, p.x);
      start.set(`y${p.yg}`, p.y);
    }
    const round = (v: number): number => +v.toPrecision(6);
    const zoomed = (z: Zoom | null | undefined): string[] =>
      (["x", "y"] as const)
        .flatMap((a) => (z?.[a] ?? []).map(([g, r]): [string, Range] => [`${a}${g}`, r]))
        .filter(([k, r]) => {
          const s = start.get(k);
          return !s || round(s[0]) !== round(r[0]) || round(s[1]) !== round(r[1]);
        })
        .map(([k, r]) => `${k}:${round(r[0])}:${round(r[1])}`)
        .sort();
    const key = (v: SavedView): string =>
      JSON.stringify([v.page ?? 0, v.sort ?? null, !!v.descending, v.name ?? "", Object.entries(v.where ?? {}).filter(([, c]) => c !== null && c !== "").sort(), v.pinned ?? [], v.open ?? null, v.compare && typeof v.compare === "object" ? [v.compare.panel ?? null, v.compare.row ?? null, v.compare.col ?? null, howShown(v.compare)] : (v.compare ?? null), zoomed(v.zoom)]);
    const want = key(now);
    const same = Object.keys(this.savedViews).filter((n) => key(this.savedViews[n]) === want);
    // views alike: the one last shown or kept
    return this.lastView !== null && same.includes(this.lastView) ? this.lastView : (same[0] ?? null);
  }

  /** Zoom to these ranges (Python's show_view; null or none given: as the plot starts). */
  setZoom(zoom: Zoom | null): void {
    if (!this.spec) {
      this.pendingZoom = zoom ?? { x: [], y: [] };
      return;
    }
    this.remember();
    this.applyZoom(zoom ?? { x: [], y: [] });
  }

  private applyZoom(zoom: Zoom): void {
    this.resetViews();
    for (const [g, r] of zoom.x ?? []) if (this.xView.has(g)) this.setX(g, [r[0], r[1]]);
    for (const [g, r] of zoom.y ?? []) {
      if (!this.yView.has(g)) continue;
      this.yView.set(g, [r[0], r[1]]);
      this.slice("y", g, [r[0], r[1]]);
    }
    this.hideTip();
    this.request();
  }

  // ---- pages ------------------------------------------------------------------------------

  /** Show a page, sort and filters (Python: show_page, sort_panels, filter_panels; or the
   * reader, `user`: tell Python). */
  setPaging(paging: Paging | null, user = false): void {
    const before = this.paging;
    this.paging = { ...(paging ?? {}) };
    if (!this.spec) return;
    this.computeOrder();
    // a page turned goes to Python at once (its panels' data comes back); a filter typed,
    // once it stays put a moment
    const typed = before.name !== this.paging.name || JSON.stringify(before.where ?? {}) !== JSON.stringify(this.paging.where ?? {});
    if (user) this.reportPaging(typed ? PAGING_REPORT_MS : 0);
    this.clearHover();
    this.updateHeader();
    this.moveNext = true;
    this.relayout();
    this.updateLoading();
  }

  /** Tell Python the paging after `ms` (typing a filter: once it has stayed put a moment). */
  private reportPaging(ms: number): void {
    clearTimeout(this.pagingTimer);
    const sent = { ...this.paging };
    this.pagingTimer = setTimeout(() => !this.destroyed && this.opts.onPaging?.(sent), ms);
  }

  /** The panels the filters keep, sorted; the page within their pages. */
  private computeOrder(): void {
    const spec = this.spec;
    const pages = spec?.pages;
    if (!spec || !pages) {
      this.order = null;
      this.pageList = null;
      return;
    }
    const names = spec.panels.map((_, i) => panelName(spec, i));
    this.order = panelOrder(pages.stats, names, this.paging);
    this.pageList = pageList(this.order, pages, this.pins());
    const last = this.pageList.length - 1;
    this.paging.page = Math.max(0, Math.min(this.paging.page ?? 0, last));
  }

  /** The panels on the page shown (null: it does not page). */
  private pagePanels(): number[] | null {
    if (!this.spec?.pages || !this.pageList) return null;
    return this.pageList[this.paging.page ?? 0] ?? [];
  }

  /** The previous or next page (Page Up, Page Down). */
  private turnPage(step: number): void {
    if (!this.spec?.pages || !this.pageList) return;
    const count = this.pageList.length;
    const next = (this.paging.page ?? 0) + step;
    if (next < 0 || next >= count) {
      this.notify(next < 0 ? "This is the first page" : "This is the last page");
      return;
    }
    this.setPaging({ ...this.paging, page: next }, true);
  }

  /** A paged wrap's strips: each panel's value of the statistic sorted by, at the right. */
  private noteSorted(lay: Layout): void {
    const pins = new Set(this.pins());
    for (const box of lay.panels) box.pinned = pins.has(box.index) || undefined;
    const stat = this.spec?.pages?.stats.find((s) => s.name === this.paging.sort);
    if (!stat) return;
    for (const box of lay.panels) box.note = stat.text[box.index] || undefined;
  }

  private indexOf(name: string | null): number | null {
    const spec = this.spec;
    if (name === null || !spec || spec.panels.length < 2) return null;
    const i = spec.panels.findIndex((_, k) => panelName(spec, k) === name);
    return i >= 0 ? i : null;
  }

  setStatus(text: string | null): void {
    this.status.textContent = text ?? "";
    this.status.style.display = text ? "block" : "none";
  }

  /** A short message over the plot, for a moment. */
  private notify(text: string, ms = 1600): void {
    this.notice.textContent = text;
    this.notice.hidden = false;
    clearTimeout(this.noticeTimer);
    this.noticeTimer = setTimeout(() => (this.notice.hidden = true), ms);
  }

  private resetViews(): void {
    if (!this.spec) return;
    for (const p of this.spec.panels) {
      this.xView.set(p.xg, [p.x[0], p.x[1]]);
      this.yView.set(p.yg, [p.y[0], p.y[1]]);
    }
  }

  private resetZoom(): void {
    this.remember();
    this.resetViews();
    this.setFitY(this.spec?.fit_y === true, false);
    this.hideTip();
    this.request();
  }

  // ---- zooming --------------------------------------------------------------------------

  /** An axis whose range a figure shares (its `joined`): zoomed with the plots that share
   * it, starting where they are. The key holds the range, so one Python changes is a new
   * start. */
  private joinZooms(spec: TrellisSpec): void {
    for (const axis of ["x", "y"] as const) {
      const a = spec[axis];
      const p = spec.panels[0];
      const key = a.joined && p ? `${a.joined}|${p[axis][0] + a.origin}|${p[axis][1] + a.origin}` : null;
      const was = this.zooms[axis];
      if ((was?.key ?? null) === key) continue;
      was?.leave();
      const member = key ? new ZoomMember(key, (at) => this.followZoom(axis, at)) : null;
      this.zooms[axis] = member;
      if (member?.at) this.followZoom(axis, member.at);
    }
  }

  /** Another plot sharing the axis's range zoomed it to `at` (the data's units): this one
   * shows the same. Not for undo: its own zooms are. */
  private followZoom(axis: Axis, at: Span): void {
    const spec = this.spec;
    if (!spec) return;
    const origin = spec[axis].origin;
    const views = axis === "x" ? this.xView : this.yView;
    const to: Range = [at[0] - origin, at[1] - origin];
    const first = spec.panels[0];
    const was = first && views.get(axis === "x" ? first.xg : first.yg);
    for (const p of spec.panels) views.set(axis === "x" ? p.xg : p.yg, [...to]);
    // equal units: the other axis, its own, zooms as much, or is back where it started
    const other: Axis = axis === "x" ? "y" : "x";
    if (spec.equal && was && !this.zooms[other]) {
      const home = sameSpan(to, first[axis]);
      const f = (to[1] - to[0]) / (was[1] - was[0]);
      const others = other === "x" ? this.xView : this.yView;
      if (home) for (const p of spec.panels) others.set(other === "x" ? p.xg : p.yg, [...p[other]]);
      else for (const [g, r] of others) others.set(g, about(r, (r[1] - r[0]) * f));
    }
    // y fitted to x fits again, unless y is shared too: then it comes from the others
    if (axis === "x" && this.fitY && !this.zooms.y) this.needFit = true;
    this.request();
  }

  /** Tell the plots that share an axis's range where it is now (news only: figurezoom.ts). */
  private tellZooms(): void {
    const spec = this.spec!;
    const p = spec.panels[0];
    if (!p) return;
    for (const axis of ["x", "y"] as const) {
      const member = this.zooms[axis];
      if (!member) continue;
      const r = (axis === "x" ? this.xView.get(p.xg) : this.yView.get(p.yg)) ?? p[axis];
      const origin = spec[axis].origin;
      member.tell([r[0] + origin, r[1] + origin]);
    }
  }

  private zoomState(): Snapshot {
    return { x: [...this.xView].map(([g, r]) => [g, [...r]]), y: [...this.yView].map(([g, r]) => [g, [...r]]), fitY: this.fitY };
  }

  /** Keep the zoom as it is now, for undo. */
  private remember(): void {
    this.history.push(this.zoomState());
    if (this.history.length > HISTORY) this.history.shift();
  }

  private undo(): void {
    const last = this.history.pop();
    if (!last) {
      this.notify("Nothing to undo");
      return;
    }
    this.xView = new Map(last.x);
    this.yView = new Map(last.y);
    this.setFitY(last.fitY, false);
    this.needFit = false;
    this.hideTip();
    this.request();
  }

  /** x of group `xg` changed: y follows when it is fitted. */
  private setX(xg: number, range: Range): void {
    this.xView.set(xg, range);
    this.slice("x", xg, range);
    if (this.fitY) this.needFit = true;
  }

  /** y zoomed or panned by hand: it is no longer fitted. */
  private setY(yg: number, range: Range): void {
    this.yView.set(yg, range);
    this.slice("y", yg, range);
    if (this.fitY) {
      this.setFitY(false, false);
      this.notify("y zoomed by hand: no longer fitted (y fits again)");
    }
  }

  /** Equal units: panel `v` zoomed to show these ranges, and the panels at its scale (those
   * it shares a range with, straight or through others) as much, about their centres. */
  private setEqual(v: PanelView, x: Range, y: Range): void {
    const spec = this.spec!;
    const p = spec.panels[v.panel];
    const now = this.panelViews().find((w) => w.panel === v.panel) ?? v; // (not yet drawn)
    const { w, h } = now.rect;
    const f = unitsPerPixel(x, y, w, h) / unitsPerPixel(now.x, now.y, w, h);
    const links = linkedPanels(spec);
    const scale = (views: Map<number, Range>, own: number, groups: Set<number>): void => {
      for (const g of groups) {
        const r = views.get(g);
        if (r && g !== own) views.set(g, about(r, (r[1] - r[0]) * f));
      }
    };
    const linked = spec.panels.filter((_, i) => links[i] === links[v.panel]);
    scale(this.xView, p.xg, new Set(linked.map((q) => q.xg)));
    scale(this.yView, p.yg, new Set(linked.map((q) => q.yg)));
    this.xView.set(p.xg, x);
    this.yView.set(p.yg, y);
  }

  private sliced(axis: Axis): boolean {
    return this.spec?.[axis].share === "sliced";
  }

  /** A sliced axis: group `g` now shows `range`, so every other group shows as wide a range
   * about its own centre (a pan moves `g` alone). */
  private slice(axis: Axis, g: number, range: Range): void {
    if (!this.sliced(axis)) return;
    const views = axis === "x" ? this.xView : this.yView;
    for (const [h, r] of views) if (h !== g) views.set(h, sliceOf(r, range));
  }

  private setFitY(on: boolean, user: boolean): void {
    if (on && (this.spec?.y.kind === "band" || this.spec?.equal)) on = false;
    if (user && on !== this.fitY) this.remember();
    this.fitY = on;
    this.fitButton.setAttribute("aria-pressed", String(on));
    this.root.classList.toggle("atr-fit-y", on);
    if (on) this.needFit = true;
    if (user) {
      this.notify(on ? "y follows the data in view" : "y stays as it is");
      this.request();
    }
  }

  private setMode(mode: Mode): void {
    this.mode = mode;
    this.updateCapture();
    for (const [m, b] of Object.entries(this.modeButtons) as [Mode, HTMLButtonElement][]) {
      b.setAttribute("aria-checked", String(m === mode));
      b.tabIndex = m === mode ? 0 : -1;
    }
    this.notify(
      mode === "zoom"
        ? "Drag a box to zoom (z or Shift+drag: pan)"
        : mode === "select"
          ? "Drag to select, or click marks (s: back to panning; Shift+drag: box zoom)"
          : mode === "lasso"
            ? "Draw round the marks to select, or click them (l: back to panning)"
            : "Drag pans (Shift+drag: box zoom)",
    );
  }

  // ---- selecting ------------------------------------------------------------------------

  /** The selection is this brush (null: none). `user`: the reader made it (tell Python). */
  private setBrush(brush: Brush | null, user: boolean): void {
    this.brush = selects(brush) ? brush : null;
    this.updateLegend();
    this.needSelect = true; // once per frame: a brush moves faster than frames come
    if (user) this.opts.onSelect?.(this.brush);
    this.request();
  }

  /** The selection from Python (Trellis.select), or none. */
  setSelection(brush: Brush | null): void {
    const same = JSON.stringify(brush ?? null) === JSON.stringify(this.brush);
    if (!same) this.setBrush(brush, false);
  }

  /** Whether selections in several panels are combined, from Python (Trellis.combine). */
  setCombine(combine: "all" | null): void {
    this.combine = combine;
    this.request(); // (the header's switch)
  }

  /** The header's switch: selections combined, or from now on the last alone. */
  private switchCombine(combine: "all" | null): void {
    if (this.spec?.link_noun) {
      this.setCombine(combine);
      this.opts.onCombinePanels?.(combine);
      if (!combine && this.brush?.and) this.setBrush(brushParts(this.brush).at(-1)!, true);
    }
    if (this.link) this.opts.onCombine?.(combine);
  }

  /** How many selections it has of its own (one per panel, combined). */
  selections(): number {
    return brushParts(this.brush).length;
  }

  /** `base` with a selection made in `panel`: beside the other panels', combined, or in
   * their place. */
  private placed(next: Brush | null, panel: number | null, base: Brush | null): Brush | null {
    return this.combine && this.spec?.link_noun ? withPart(base, next, panel) : next;
  }

  /** The marks its own selection selects, per spec layer (null: a layer with none drawn),
   * or null: nothing of its own selected (a saved page's link reads them). */
  ownSelection(): (Uint8Array | null)[] | null {
    this.settleSelection();
    if (!this.brush || !this.own || !this.scene || !this.spec) return null;
    const out: (Uint8Array | null)[] = this.spec.layers.map(() => null);
    this.scene.layers.forEach((layer, i) => {
      out[layer.index] = this.own!.masks[i];
    });
    return out;
  }

  /** What the other plots of its link select here, or none. */
  setHighlight(highlight: Highlight | null): void {
    this.highlight = highlight;
    this.needSelect = true;
    this.request();
  }

  /** What its link does with several selections, for the header (null: not linked). */
  setLinked(link: LinkState | null): void {
    if (JSON.stringify(link) === JSON.stringify(this.link)) return;
    this.link = link;
    this.needSelect = true;
    this.request();
  }

  get selected(): { selected: number; total: number } | null {
    this.settleSelection();
    return this.selection ? { selected: this.selection.selected, total: this.selection.total } : null;
  }

  private settleSelection(): void {
    if (!this.needSelect) return;
    this.needSelect = false;
    this.computeSelection();
  }

  private computeSelection(): void {
    const scene = this.scene;
    const b = this.brush;
    // the other plots' selections: with a brush here, only if the link combines them (if not,
    // it takes their place, which Python is yet to say)
    const shared = this.highlight && (!b || this.link?.combine) ? highlighted(scene, this.highlight) : null;
    this.own = scene && b ? select(scene, b) : null;
    if (!scene || (!b && !shared && !this.preview)) {
      this.selection = null;
      this.selectionSets = []; // drawn as they are again, not faded
      return;
    }
    // what is selected (counted in the header), and what is drawn so: with a legend entry
    // hovered, its marks (in the range brushed)
    this.selection = this.own && shared ? inBoth(this.own, shared.selection) : (this.own ?? shared?.selection ?? null);
    const shown = this.preview ? select(scene, b ? { ...b, legend: this.preview } : { x: null, y: null, panel: null, legend: this.preview }) : this.selection!;
    const old = this.selectionSets;
    this.selectionSets = scene.layers.map((layer, i) => {
      const mask = shown.masks[i];
      if (!mask) return null;
      const set = this.shownSet(i);
      const prev = old[i]?.dim.key === `${set.key}:dim` ? old[i] : null;
      const { dim, hi } = selectionColors({ ...layer, set }, mask, prev?.dim.colors ?? null);
      // a bar's selected share (a linked plot's highlight): the faded bar whole, the share
      // filled from its base on top
      const fraction = this.preview ? undefined : shared?.fractions[i];
      const coords = fraction ? filled(set.coords, fraction) : set.coords;
      return {
        dim: prev?.dim ?? { key: `${set.key}:dim`, version: set.version, count: set.count, coords: set.coords, colors: dim, base: set.base },
        hi: { key: `${set.key}:hi`, version: ++selectionVersion, count: set.count, coords, colors: hi, base: set.base },
      };
    });
  }

  /** A brush where it shows in view `v` (px, in the panel), or null. */
  private brushRect(b: Brush, v: PanelView): Rect | null {
    if ( (!b.x && !b.y) || b.lasso || b.at?.length || (b.panel !== null && b.panel !== undefined && b.panel !== v.panel)) return null;
    const r = v.rect;
    let x0 = r.x;
    let x1 = r.x + r.w;
    let y0 = r.y;
    let y1 = r.y + r.h;
    if (b.x) {
      const a = v.map.ox + b.x[0] * v.map.sx;
      const c = v.map.ox + b.x[1] * v.map.sx;
      x0 = Math.max(x0, Math.min(a, c));
      x1 = Math.min(x1, Math.max(a, c));
    }
    if (b.y) {
      const a = v.map.oy + b.y[0] * v.map.sy;
      const c = v.map.oy + b.y[1] * v.map.sy;
      y0 = Math.max(y0, Math.min(a, c));
      y1 = Math.min(y1, Math.max(a, c));
    }
    return x1 > x0 && y1 > y0 ? { x: x0, y: y0, w: x1 - x0, h: y1 - y0 } : null;
  }

  /** The brush (x, y) (px) is in, where it shows in view `v`, or null. */
  private brushAt(v: PanelView, x: number, y: number): Brush | null {
    return brushParts(this.brush).filter((b) => this.inBrush(b, v, x, y)).at(-1) ?? null;
  }

  /** Whether (x, y) (px) is in a brush where it shows in view `v`: its box, its lasso. */
  private inBrush(b: Brush, v: PanelView, x: number, y: number): boolean {
    if (b.lasso && (b.panel === null || b.panel === undefined || b.panel === v.panel)) {
      return inPolygon((x - v.map.ox) / v.map.sx, (y - v.map.oy) / v.map.sy, b.lasso);
    }
    const br = this.brushRect(b, v);
    return !!br && x >= br.x && x <= br.x + br.w && y >= br.y && y <= br.y + br.h;
  }

  /** A lasso from the path drawn in views[d.view]: in the panel, at most LASSO_CORNERS
   * corners, in axis units (null: too small to select in). */
  private lassoOf(d: Drag): Brush | null {
    const v = this.views[d.view];
    if (!v || !d.path || d.path.length < 3) return null;
    const r = v.rect;
    const clamp = (p: [number, number]): [number, number] => [Math.min(r.x + r.w, Math.max(r.x, p[0])), Math.min(r.y + r.h, Math.max(r.y, p[1]))];
    let path = d.path.map(clamp);
    for (let tol = 1; path.length > LASSO_CORNERS; tol *= 1.6) path = simplify(d.path.map(clamp), tol);
    if (path.length < 3) return null;
    const lasso = path.map(([px, py]): [number, number] => [(px - v.map.ox) / v.map.sx, (py - v.map.oy) / v.map.sy]);
    const xs = lasso.map((c) => c[0]);
    const ys = lasso.map((c) => c[1]);
    const linked = this.scene?.layers.some((l) => l.link) ?? false;
    return {
      x: [Math.min(...xs), Math.max(...xs)],
      y: [Math.min(...ys), Math.max(...ys)],
      lasso,
      panel: linked ? v.panel : null,
      legend: this.brush?.legend ?? null,
    };
  }

  /** A click at (x, y) (px) in views[vi]: the mark under it selected (with `add`: added to
   * those clicked, or taken away), or, on no mark, the selection cleared. */
  private clickSelect(vi: number, x: number, y: number, add: boolean): void {
    const v = this.views[vi];
    const scene = this.scene;
    const hit = v && scene ? pick(scene, v.panel, v.map, x, y, HOVER_RADIUS, this.skipped()) : null;
    if (!hit || !v) {
      if (add) return;
      // combined: this panel's alone goes
      if (this.brush) this.setBrush(this.placed(null, v?.panel ?? null, this.brush), true);
      else if (this.highlight && !this.link?.combine) this.opts.onClear?.(); // (the other plot's)
      return;
    }
    // a bar, a tile or a band: where it was clicked; a point or a line: its point there
    let ux = (x - v.map.ox) / v.map.sx;
    let uy = (y - v.map.oy) / v.map.sy;
    if (hit.layer.kind !== KIND_RECT && hit.layer.spec.type !== "band") {
      const pt = hitPoint(hit, v.map, x, y, barsAlongY(this.spec!));
      [ux, uy] = [pt.x, pt.y];
    }
    // half a pixel either way: that mark (and any drawn on it)
    const near: [number, number] = [0.5 / Math.abs(v.map.sx), 0.5 / Math.abs(v.map.sy)];
    const mine = this.combine ? brushParts(this.brush).find((b) => brushPanel(b) === v.panel) : this.brush;
    const before = add && mine?.at ? mine.at : [];
    const same = (p: [number, number, number | null]): boolean => p[2] === v.panel && Math.abs(p[0] - ux) <= near[0] && Math.abs(p[1] - uy) <= near[1];
    const at = before.some(same) ? before.filter((p) => !same(p)) : [...before, [ux, uy, v.panel] as [number, number, number | null]];
    const clicked = at.length ? { x: null, y: null, panel: null, legend: this.brush?.legend ?? null, at, near } : null;
    this.setBrush(this.placed(clicked, v.panel, this.brush), true);
  }

  /** A brush from a drag in views[d.view], shaped as a zoom box would be. */
  private brushOf(d: Drag, x: number, y: number): Brush | null {
    const b = this.boxOf(d, x, y);
    if (!b) return null;
    const v = this.views[d.view];
    const r = b.rect;
    // linked: in its own panel (the link spreads it); else the same range in all of them
    const linked = this.scene?.layers.some((l) => l.link) ?? false;
    return {
      x: b.along === "y" ? null : xUnits(v.map, r.x, r.x + r.w),
      y: b.along === "x" ? null : yUnits(v.map, r.y, r.y + r.h),
      panel: linked ? v.panel : null,
      legend: this.brush?.legend ?? null, // chosen legend entries: only their colours
    };
  }

  /** Each y group fitted to its panels' data where their x is now. */
  private fitGroups(): void {
    const spec = this.spec;
    const scene = this.scene;
    if (!spec || !scene || spec.y.kind === "band") return;
    const ext = new Map<number, Extent>();
    spec.panels.forEach((p, i) => {
      const xr = this.xView.get(p.xg) ?? p.x;
      const e = yExtent(scene, i, Math.min(xr[0], xr[1]), Math.max(xr[0], xr[1]));
      if (!e) return;
      const g = ext.get(p.yg);
      if (!g) {
        ext.set(p.yg, { ...e });
        return;
      }
      if (e.lo < g.lo || (e.lo === g.lo && e.baseLo)) [g.lo, g.baseLo] = [e.lo, e.baseLo || (e.lo === g.lo && g.baseLo)];
      if (e.hi > g.hi || (e.hi === g.hi && e.baseHi)) [g.hi, g.baseHi] = [e.hi, e.baseHi || (e.hi === g.hi && g.baseHi)];
    });
    for (const [g, e] of ext) {
      this.yView.set(g, fitted(e, spec.y.min_span, spec.y.midpoint));
    }
    if (!this.sliced("y")) return;
    // sliced: each as wide as the widest fitted, its midpoint or an end at a bar's base kept
    const middle = spec.y.midpoint !== undefined;
    let width = 0;
    for (const g of ext.keys()) width = Math.max(width, this.yView.get(g)![1] - this.yView.get(g)![0]);
    for (const [g, e] of ext) {
      const [lo, hi] = this.yView.get(g)!;
      if (!middle && e.baseLo && !e.baseHi) this.yView.set(g, [lo, lo + width]);
      else if (!middle && e.baseHi && !e.baseLo) this.yView.set(g, [hi - width, hi]);
      else this.yView.set(g, sliceOf([lo, hi], [0, width]));
    }
  }

  /** The axis (of views[view]) under a point, or null. */
  private axisAt(x: number, y: number): { view: number; axis: Axis } | null {
    const boxes = this.lay?.panels ?? [];
    const inside = (r: { x: number; y: number; w: number; h: number } | null): boolean => r !== null && x >= r.x && x <= r.x + r.w && y >= r.y && y <= r.y + r.h;
    for (let i = 0; i < boxes.length && i < this.views.length; i++) {
      if (inside(boxes[i].xAxis) || inside(boxes[i].xAxisTop)) return { view: i, axis: "x" };
      if (inside(boxes[i].yAxis) || inside(boxes[i].yAxisRight)) return { view: i, axis: "y" };
    }
    return null;
  }

  /** The zoom box of a drag from (d.x, d.y) to (x, y), kept in its panel: along x, y or
   * both, by its shape; null while too small. */
  private boxOf(d: Drag, x: number, y: number): { rect: Rect; along: "x" | "y" | "xy" } | null {
    const r = this.views[d.view].rect;
    const cx = Math.min(Math.max(x, r.x), r.x + r.w);
    const cy = Math.min(Math.max(y, r.y), r.y + r.h);
    const dx = Math.abs(cx - d.x);
    const dy = Math.abs(cy - d.y);
    const left = Math.min(cx, d.x);
    const top = Math.min(cy, d.y);
    if (dy < Math.min(Math.max(dx * 0.6, MIN_DRAG), MIN_ZOOM)) {
      if (dx < MIN_DRAG) return null;
      return { rect: { x: left, y: r.y, w: dx, h: r.h }, along: "x" };
    }
    if (dx < Math.min(dy * 0.6, MIN_ZOOM)) return { rect: { x: r.x, y: top, w: r.w, h: dy }, along: "y" };
    return { rect: { x: left, y: top, w: dx, h: dy }, along: "xy" };
  }

  /** The box a drag zooms to: as drawn, or at equal units in the panel's shape (both axes
   * zoom together). */
  private zoomBoxOf(d: Drag, x: number, y: number): { rect: Rect; along: "x" | "y" | "xy" } | null {
    const b = this.boxOf(d, x, y);
    if (!b || !this.spec?.equal) return b;
    const r = this.views[d.view].rect;
    const cx = Math.min(Math.max(x, r.x), r.x + r.w);
    const cy = Math.min(Math.max(y, r.y), r.y + r.h);
    const drawn = { x: Math.min(cx, d.x), y: Math.min(cy, d.y), w: Math.abs(cx - d.x), h: Math.abs(cy - d.y) };
    return { rect: equalBox(drawn, r), along: "xy" };
  }

  /** Where a box in views[vi] also zooms the other panels shown: the same x range in the
   * panels of its x group, the same y range in those of its y group. */
  private ghostsOf(vi: number, rect: Rect, along: "x" | "y" | "xy"): Rect[] {
    const spec = this.spec!;
    const src = this.views[vi];
    const sp = spec.panels[src.panel];
    const [x0, x1] = xUnits(src.map, rect.x, rect.x + rect.w);
    const [y0, y1] = yUnits(src.map, rect.y, rect.y + rect.h);
    const out: Rect[] = [];
    this.views.forEach((v, i) => {
      if (i === vi) return;
      const p = spec.panels[v.panel];
      // a sliced axis, and panels at the same equal units: every panel zooms to the box's
      // width, about its own centre
      const linked = !!spec.equal && linkedPanels(spec)[v.panel] === linkedPanels(spec)[src.panel];
      const slicedX = along !== "y" && (this.sliced("x") || linked);
      const slicedY = along !== "x" && (this.sliced("y") || linked);
      const sameX = slicedX || (along !== "y" && p.xg === sp.xg);
      const sameY = slicedY || (along !== "x" && p.yg === sp.yg);
      if (!sameX && !sameY) return;
      const r = v.rect;
      const [gx0, gx1] = slicedX && p.xg !== sp.xg ? sliceOf(v.x, [x0, x1]) : [x0, x1];
      const [gy0, gy1] = slicedY && p.yg !== sp.yg ? sliceOf(v.y, [y0, y1]) : [y0, y1];
      const px = (a: number, b: number): number[] => (a <= b ? [a, b] : [b, a]);
      const gx = sameX ? px(v.map.ox + gx0 * v.map.sx, v.map.ox + gx1 * v.map.sx) : [r.x, r.x + r.w];
      const gy = sameY ? px(v.map.oy + gy1 * v.map.sy, v.map.oy + gy0 * v.map.sy) : [r.y, r.y + r.h];
      out.push({ x: gx[0], y: gy[0], w: gx[1] - gx[0], h: gy[1] - gy[0] });
    });
    return out;
  }

  private applyBox(d: Drag, x: number, y: number): void {
    const b = this.zoomBoxOf(d, x, y);
    if (!b || !this.spec) return;
    const v = this.views[d.view];
    const p = this.spec.panels[v.panel];
    const r = b.rect;
    this.remember();
    if (this.spec.equal) {
      this.setEqual(v, xUnits(v.map, r.x, r.x + r.w), yUnits(v.map, r.y, r.y + r.h));
      return;
    }
    if (b.along !== "y") this.setX(p.xg, xUnits(v.map, r.x, r.x + r.w));
    if (b.along !== "x") this.setY(p.yg, yUnits(v.map, r.y, r.y + r.h));
  }

  /** One axis of a group back to its full domain (double-click on the axis). */
  private resetAxis(vi: number, axis: Axis): void {
    const v = this.views[vi];
    const p = this.spec!.panels[v.panel];
    if (this.spec!.equal) {
      this.resetZoom(); // one axis alone has no range of its own
      return;
    }
    this.remember();
    if (this.sliced(axis)) {
      // every panel's own domain (setX/setY would centre the others where they are now)
      const views = axis === "x" ? this.xView : this.yView;
      for (const q of this.spec!.panels) views.set(axis === "x" ? q.xg : q.yg, [...q[axis]]);
      if (axis === "x" && this.fitY) this.needFit = true;
      if (axis === "y" && this.fitY) this.setFitY(false, false);
    } else if (axis === "x") this.setX(p.xg, [p.x[0], p.x[1]]);
    else this.setY(p.yg, [p.y[0], p.y[1]]);
    this.hideTip();
    this.request();
  }

  // ---- opening a panel, full screen -------------------------------------------------------

  /** Open panel `index` (null: back to all). `user`: the reader did it (tell Python, and
   * keep the plot in view). */
  private setFocus(index: number | null, user: boolean): void {
    if (!this.spec || this.spec.panels.length < 2) return;
    if (index !== null && !this.spec.panels[index]) return;
    if (index === this.focused) return;
    const was = this.focused;
    this.focused = index;
    // back to a paged wrap: the page that has the panel that was open
    const page = index === null && was !== null && this.pageList ? this.pageList.findIndex((p) => p.includes(was)) : -1;
    if (page >= 0) {
      if (page !== (this.paging.page ?? 0)) {
        this.paging = { ...this.paging, page };
        this.reportPaging(0);
      }
    }
    this.drag = null;
    this.clearHover();
    this.updateHeader();
    this.moveNext = true;
    this.relayout();
    this.updateLoading();
    if (user) {
      this.opts.onFocus?.(index === null ? null : panelName(this.spec, index));
      // a grid taller than the window: the opened panel (or the plot again) into view
      if (!this.isFullscreen()) this.root.scrollIntoView?.({ block: "nearest" });
    }
  }

  /** The panels an opened one steps through: a paged wrap's, as sorted and filtered (when
   * they hold the opened one); all of them otherwise. */
  private sequence(): number[] {
    if (this.order && this.focused !== null && this.order.includes(this.focused)) return this.order;
    return this.spec ? this.spec.panels.map((_, i) => i) : [];
  }

  /** The previous or next panel, opened at the same zoom (Page Up, Page Down, ‹ ›). */
  private stepPanel(step: number): void {
    if (!this.spec || this.focused === null) return;
    const seq = this.sequence();
    const at = seq.indexOf(this.focused);
    const next = at + step;
    if (next < 0 || next >= seq.length) {
      this.notify(`${panelName(this.spec, this.focused)} is the ${next < 0 ? "first" : "last"} panel`);
      return;
    }
    this.setFocus(seq[next], true);
    this.notify(`${panelName(this.spec, seq[next])} · ${next + 1} of ${seq.length}`);
  }

  private isFullscreen(): boolean {
    // :fullscreen, not document.fullscreenElement: inside a shadow root (marimo puts widgets
    // in one) the document reports the shadow root's host, not this element
    return this.root.matches(":fullscreen");
  }

  private toggleFullscreen(): void {
    if (!document.fullscreenEnabled) {
      this.notify("Full screen is not available here");
      return;
    }
    const done = this.isFullscreen() ? document.exitFullscreen() : this.root.requestFullscreen();
    done.catch((err) => {
      console.warn("[anytrellis] full screen not available:", err);
      this.notify("Full screen is not available here");
    });
  }

  private fullscreenChanged(): void {
    const full = this.isFullscreen();
    this.root.classList.toggle("atr-fullscreen", full);
    this.updateCapture();
    this.fullButton.innerHTML = full ? ICONS.collapse : ICONS.expand;
    const tip = full ? "Exit full screen (f, Esc)" : "Full screen (f)";
    this.fullButton.dataset.tip = tip;
    this.fullButton.title = tip;
    this.fullButton.setAttribute("aria-label", full ? "Exit full screen" : "Full screen");
    this.relayout();
  }

  /** The title, and for an opened panel the way back: All panels › ‹ name ›. */
  private updateHeader(): void {
    const spec = this.spec;
    this.heading.replaceChildren();
    if (spec?.title) this.heading.append(el("span", "atr-title", spec.title));
    this.subtitle.textContent = spec?.subtitle ?? "";
    this.subtitle.hidden = !spec?.subtitle;
    this.caption.textContent = spec?.caption ?? "";
    this.caption.hidden = !spec?.caption;
    const open = spec !== null && this.focused !== null;
    this.backButton.hidden = !open;
    const paged = !open && !!spec?.pages && this.order !== null;
    this.pager.el.hidden = !paged;
    if (paged) {
      const pages = spec!.pages!;
      const list = this.pageList ?? [[]];
      const names = spec!.panels.map((_, i) => panelName(spec!, i));
      this.pager.update(pages, this.paging, this.order!.length, spec!.panels.length, list.length, pageLabels(list, pages), names);
      this.pager.setViews(Object.keys(this.savedViews), this.viewShown());
    } else this.pager.closeMenus();
    this.root.classList.toggle("atr-open", open);
    if (!spec || this.focused === null) return;
    const crumb = el("span", "atr-crumb");
    const all = el("button", "atr-link", "All panels");
    all.type = "button";
    all.title = "Back to all panels (Backspace, double-click)";
    all.addEventListener("click", () => this.setFocus(null, true));
    const prev = button(ICONS.prev, "Previous panel (Page Up)", () => this.stepPanel(-1));
    const next = button(ICONS.next, "Next panel (Page Down)", () => this.stepPanel(1));
    const seq = this.sequence();
    prev.disabled = seq[0] === this.focused;
    next.disabled = seq[seq.length - 1] === this.focused;
    crumb.append(all, el("span", "atr-sep", "›"), prev, el("span", "atr-panel-name", panelName(spec, this.focused)), next);
    this.heading.append(crumb);
  }

  // ---- layout and drawing -------------------------------------------------------------------

  private relayout(): void {
    if (!this.spec) return;
    const box = Math.floor(this.scroller.clientWidth || this.root.clientWidth);
    if (box <= 0) return;
    const width = this.steadyWidth(box);
    this.width = width;
    this.dpr = window.devicePixelRatio || 1;
    // the text's size, its context applied: the header's, the legend's and (unless it steps
    // with the panels' width) the panels'
    this.root.style.fontSize = `${lookOf(this.spec).font_size}px`;
    this.theme = readTheme(this.root);
    const ctx = this.front.getContext("2d")!;
    ctx.font = `${this.theme.fontSize}px ${this.theme.font}`;
    const base = { width, fontSize: this.theme.fontSize, measure: (t: string) => ctx.measureText(t).width, title: false };
    // the rows left out: on a chip in the header, or under the plot where that has no room
    const left = this.spec.left_out;
    this.leftOut.textContent = left?.text ?? "";
    const shown = [left?.short, this.spec.colors_repeat?.short, this.spec.levels_absent?.short, this.spec.ranges?.short].filter((t) => t !== undefined);
    const room = shown.reduce((w, t) => w + ctx.measureText(t).width + CHIP_MORE, 0);
    this.leftOut.hidden = !left || this.chips.clientWidth >= room;
    // full screen: the screen less the header, the pager and the legend; an opened panel otherwise:
    // about the grid's height, so the page does not jump (panels with a shape keep it in both)
    let height: number | null = null;
    if (this.isFullscreen()) {
      const css = getComputedStyle(this.root);
      const pad = parseFloat(css.paddingTop) + parseFloat(css.paddingBottom);
      // (the pager: a paged wrap's bar, shown over the plot; hidden, it is 0 high)
      const text = this.header.offsetHeight + this.subtitle.offsetHeight + this.pager.el.offsetHeight + this.caption.offsetHeight + this.leftOut.offsetHeight;
      height = Math.max(200, this.root.clientHeight - pad - text - 4);
    }
    const position = this.legendPosition();
    // "right": a column right of the plot, the plot narrowed for it; under the plot when it
    // doesn't fit there
    const right = position === "right" && this.ownLegends() > 0;
    const legendW = right ? this.legendWidth(width) : 0;
    let lay: Layout | null = null;
    // the legend's width beside the panels, when it is there
    let beside = 0;
    // in a figure: lined up with its other plots, unless full screen or a panel is open
    const member = this.figure;
    if (member && (this.focused !== null || height !== null)) member.setNatural(null);
    if (this.focused === null) {
      const page = this.pagePanels();
      // the plot `height` high (the legend's room with it, figure.py: figure_svg's stage),
      // its panels in `frame` (in the plot's own place)
      const arrange = (height: number | null, frame: Frame | null): Layout => {
        if (right) {
          const narrowed = frame && { ...frame, right: frame.right - legendW };
          const lay = computeLayout(this.spec!, { ...base, width: width - legendW, height, page, frame: narrowed });
            if (this.placeLegend({ x: lay.width, y: 0, w: legendW, h: lay.height })) {
            beside = legendW;
            return lay;
          }
          beside = 0;
        }
        let lay = computeLayout(this.spec!, { ...base, height, page, frame });
        const spare = position === "auto" ? lay.spare : null;
        if (!this.placeLegend(spare) && height !== null) {
          // under the plot after all: the height leaves it room
          lay = computeLayout(this.spec!, { ...base, height: height - this.legend.offsetHeight, page, frame });
        }
        return lay;
      };
      lay = arrange(height, null);
      if (member && height === null) lay = this.lineUp(member, lay, arrange);
      this.gridHeight = lay!.height;
      this.noteSorted(lay!);
      this.empty.textContent = this.spec.empty ?? "No panel matches the filters";
      this.empty.hidden = !this.spec.empty && (page === null || page.length > 0);
    } else {
      this.empty.hidden = !this.spec.empty;
      if (height === null) this.gridHeight = computeLayout(this.spec, base).height;
      // with a shape (aspect): at most this high, the layout keeping the shape within it
      const most = panelShape(this.spec) ? window.innerHeight * FOCUS_MAX_SCREEN : this.gridHeight;
      const focusH = (legendH: number): number => (height !== null ? height - legendH : Math.max(FOCUS_MIN, Math.min(most, window.innerHeight * FOCUS_MAX_SCREEN)));
      let placed = false;
      if (right) {
        lay = computeLayout(this.spec, { ...base, width: width - legendW, height: focusH(0), focused: this.focused });
        placed = this.placeLegend({ x: width - legendW, y: 0, w: legendW, h: lay.height });
        if (placed) beside = legendW;
      }
      if (!placed) {
        this.placeLegend(null);
        lay = computeLayout(this.spec, { ...base, height: focusH(this.legend.offsetHeight), focused: this.focused });
      }
    }
    // a sort, filter, page or panel opened: the panels move from where they were
    const before = this.lay;
    this.lay = lay!;
    if (this.moveNext) {
      this.moveNext = false;
      const from = before && !reducedMotion() ? motionFrom(before, this.lay) : null;
      this.motion = from && { from, start: performance.now() };
    }
    const h = this.lay.height;
    // more columns than fit: wider than the plot, scrolled sideways
    const w = Math.max(width, this.lay.width + beside);
    this.stageWidth = w;
    this.dpr = fitDpr(w, h, this.dpr, CANVAS_MOST);
    this.stage.style.height = `${h}px`;
    this.stage.style.width = w > width ? `${w}px` : "";
    this.markEdges();
    // the ring and the tools: on a panel still shown
    if (this.ring !== null && !this.lay.panels.some((b) => b.index === this.ring)) this.ring = null;
    this.updateTools();
    let resized = false;
    for (const c of [this.back, this.front]) resized = sizeCanvas(c, w, h, this.dpr) || resized;
    this.renderer?.resize(w, h, this.dpr);
    if (this.renderer) {
      this.renderer.canvas.style.width = `${w}px`;
      this.renderer.canvas.style.height = `${h}px`;
    }
    if (!resized) {
      this.request();
      return;
    }
    // a resized canvas is cleared: draw now, or the browser paints it blank (a resize
    // observer runs after the frame's animation frame callbacks)
    if (this.frameRequested) {
      cancelAnimationFrame(this.frameId);
      this.frameRequested = false;
    }
    this.draw();
  }

  /** The plot laid out (`arrange`) lined up with its figure's others (align.ts), from `lay`:
   * as it is alone. */
  private lineUp(member: FigureMember, lay: Layout, arrange: (height: number | null, frame: Frame | null) => Layout): Layout {
    const spec = this.spec!;
    // where the plot's canvas is in its cell
    const cell = this.host.getBoundingClientRect();
    const stage = this.scroller.getBoundingClientRect();
    const at = { x: stage.left - cell.left, y: stage.top - cell.top, r: cell.right - stage.left - lay.width };
    const own = panelsBox(lay);
    const free = !spec.height && !spec.panel_height && !panelShape(spec);
    const box = { x: cell.left, y: cell.top, w: cell.width };
    member.setNatural({ left: at.x + own.x, top: at.y + own.y, right: at.r + lay.width - own.x - own.w, height: own.h, free }, box);
    const f = member.frame();
    if (!f) return lay;
    const frame = { left: f.left - at.x, top: f.top - at.y, right: f.right - at.r };
    const framed = arrange(null, frame);
    const framedH = panelsBox(framed).h;
    member.setFramed(framedH);
    const target = member.target();
    if (target === null || target <= framedH) return framed;
    // as much higher as the panels must be, and again for what rounding lost (compose.py)
    const legendH = this.legend.parentElement === this.root && this.ownLegends() > 0 ? this.legend.offsetHeight : 0;
    let height = framed.height + legendH + target - framedH;
    let stretched = arrange(height, frame);
    const got = panelsBox(stretched).h;
    if (got !== target) {
      height += target - got;
      stretched = arrange(height, frame);
    }
    return stretched;
  }

  /** Its place in a figure (Concat._places): lined up with the figure's other plots (a
   * cell: `group`, `row`, `col`), its legends shown by the figure (`legend`: the figure's
   * id, `order`: its place among the figure's plots); null: as it is alone. */
  setFigure(place: FigurePlace | null): void {
    const cell = place?.group ? { group: place.group, row: place.row ?? 0, col: place.col ?? 0 } : null;
    const was = this.figure?.cell;
    if (!(was && cell && was.group === cell.group && was.row === cell.row && was.col === cell.col) && (was || cell)) {
      this.figure?.leave();
      this.figure = cell ? new FigureMember(cell, () => this.relayout()) : null;
    }
    const hub = place?.legend ?? null;
    if (hub !== (this.legendHub?.id ?? null) || (hub && place?.order !== this.legendOrder)) {
      this.legendHub?.leave();
      this.legendOrder = place?.order ?? 0;
      this.legendHub = hub ? new LegendMember(hub, this.legendPlot(this.legendOrder)) : null;
      if (this.spec) this.renderLegend(this.spec.legends);
    }
    this.relayout();
  }

  /** The width to lay out at in a box `box` px wide. A plot whose height follows its width
   * can be tall enough for the page to need a scrollbar at one width and short enough not to
   * 17 px narrower: laid out at each in turn, its box would flip between them every frame,
   * each relayout clearing the canvases. Back at the width before the last at once, close
   * to it, the plot keeps the narrower of the two while its box stays at either. */
  private steadyWidth(box: number): number {
    if (this.flip && (box === this.flip[0] || box === this.flip[1])) return this.flip[0];
    this.flip = null;
    if (box === this.width) return box;
    const now = performance.now();
    if (box === this.widthBefore && Math.abs(box - this.width) <= FLIP_MAX && now - this.widthAt < FLIP_MS) {
      this.flip = [Math.min(box, this.width), Math.max(box, this.width)];
      return this.flip[0];
    }
    this.widthBefore = this.width;
    this.widthAt = now;
    return box;
  }

  private request(): void {
    if (this.frameRequested || this.destroyed) return;
    this.frameRequested = true;
    this.frameId = requestAnimationFrame(() => {
      this.frameRequested = false;
      this.draw();
    });
  }

  /** Each panel's view: as laid out, or (`lay`) where it is on its way there. */
  private panelViews(lay: Layout = this.lay!): PanelView[] {
    const spec = this.spec!;
    let ranges = lay.panels.map((box): { x: Range; y: Range } => {
      const p = spec.panels[box.index];
      return { x: this.xView.get(p.xg) ?? p.x, y: this.yView.get(p.yg) ?? p.y };
    });
    if (spec.equal) {
      const links = linkedPanels(spec);
      ranges = fitEqual(ranges.map((r, i) => ({ ...r, link: links[lay.panels[i].index], w: lay.panels[i].rect.w, h: lay.panels[i].rect.h })));
    }
    return lay.panels.map((box, i) => {
      const { x, y } = ranges[i];
      const r = box.rect;
      const map: PanelMap = panelMap(r, x, y, !!spec.x.reverse, !!spec.y.reverse);
      return { panel: box.index, rect: r, map, x: [x[0], x[1]], y: [y[0], y[1]] };
    });
  }

  private draw(): void {
    if (!this.spec || !this.scene || !this.lay) return;
    this.layOutSwarms(this.lay);
    if (this.needFit) {
      this.needFit = false;
      this.fitGroups();
    }
    this.tellZooms();
    if (inkLines(this.scene, this.theme.text, () => rgbBytes(this.theme.text))) {
      // the theme's text colour, or another than it was: what was made from it again
      this.renderer?.retain(new Set(this.scene.layers.map((l) => l.set.key)));
      this.selectionSets = [];
      this.isolatedSets = [];
      this.needSelect = true;
    }
    this.settleSelection();
    // the panels on their way to their places: drawn where they are now, a frame at a time
    let lay = this.lay;
    if (this.motion) {
      const t = (performance.now() - this.motion.start) / MOTION_MS;
      if (t >= 1) this.motion = null;
      else lay = tween(this.lay, this.motion.from, t);
    }
    const views = this.panelViews(lay);
    this.views = views;
    this.front_.values = this.valuesOn(views, !!this.motion);
    // a pinned tooltip: until the panels move under it
    if (this.pinned && this.viewsKey() !== this.pinnedAt) this.unpin(false);
    const back = this.back.getContext("2d")!;
    back.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
    back.clearRect(0, 0, this.stageWidth, this.lay.height);
    drawBack(back, this.spec, views, this.panelTheme());
    if (this.renderer) this.renderer.render({ draws: this.markDraws(views) });
    const front = this.front.getContext("2d")!;
    front.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
    front.clearRect(0, 0, this.stageWidth, this.lay.height);
    this.front_.texts = this.scene.texts;
    this.front_.ends = this.endsOf(views, front);
    const ringed = this.focused === null ? views.find((v) => v.panel === this.ring) : undefined;
    this.front_.ring = ringed ? ringed.rect : null;
    const brushes = brushParts(this.brush);
    this.front_.brushes = views.flatMap((v) => brushes.map((b) => this.brushRect(b, v)).filter((r) => r !== null));
    this.front_.lassos = brushes.flatMap(({ lasso, panel }) => {
      const own = lasso ? views.filter((v) => panel === null || panel === undefined || panel === v.panel) : [];
      return own.map((v) => ({ clip: v.rect, points: lasso!.map(([a, b]): [number, number] => [v.map.ox + a * v.map.sx, v.map.oy + b * v.map.sy]) }));
    });
    drawFront(front, this.spec, lay, views, this.panelTheme(), this.front_);
    this.updateChips();
    this.updateViewName();
    if (this.motion) {
      this.request(); // the next frame of the move
      return; // what is shown, reported once the panels are in place
    }
    this.reportView();
  }

  /** The bar's name of the view shown, again when the zoom changed (a zoom can leave it). */
  private updateViewName(): void {
    if (!this.spec?.pages || !Object.keys(this.savedViews).length) return;
    const key = JSON.stringify([[...this.xView], [...this.yView]]);
    if (key === this.zoomKey) return;
    this.zoomKey = key;
    this.pager.setViews(Object.keys(this.savedViews), this.viewShown());
  }

  // ---- state chips ----------------------------------------------------------------------

  /** Which axes are zoomed away from where the plot started ("": none). y fitted to x is
   * the fit's doing (its button shows it), not a zoom. */
  private zoomedAxes(): string {
    const spec = this.spec;
    if (!spec) return "";
    const off = (now: Range | undefined, home: Range): boolean => {
      if (!now) return false;
      const tol = Math.abs(home[1] - home[0]) * 1e-6;
      return Math.abs(now[0] - home[0]) > tol || Math.abs(now[1] - home[1]) > tol;
    };
    let x = false;
    let y = false;
    for (const p of spec.panels) {
      x ||= off(this.xView.get(p.xg), p.x);
      y ||= !this.fitY && off(this.yView.get(p.yg), p.y);
    }
    return x && y ? "x and y" : x ? "x" : y ? "y" : "";
  }

  /** The chips for the plot's state now; rebuilt only when what they say changes. */
  private updateChips(): void {
    // kind, text, action ("": none) and what it does, and other actions before it
    const chips: [string, string, string, () => void, [string, () => void, string?][]?][] = [];
    const zoomed = this.zoomedAxes();
    if (zoomed) chips.push(["zoom", `Zoomed in ${zoomed}`, "Reset", () => this.resetZoom()]);
    const sel = this.selection;
    const link = this.link;
    const clearAll = this.opts.onClear;
    const both = link?.count !== undefined; // selections in several plots
    const own = this.selections();
    // the switch: of the plot's panels, of the linked plots, or of both. (A narrow header has
    // no room for it: Clear stays)
    const among = [this.brush && this.spec?.link_noun ? "panel" : "", link && this.opts.onCombine ? "linked plot" : ""].filter(Boolean);
    const combined = !!this.combine || !!link?.combine;
    const wide = this.root.clientWidth >= SWITCH_WIDTH;
    const more: [string, () => void, string?][] =
      !among.length || !wide
        ? []
        : combined
          ? [["Don't combine", () => this.switchCombine(null), `A new selection replaces those of the other ${among.join("s and ")}s`]]
          : [["Combine", () => this.switchCombine("all"), `Keep this selection when selecting in another ${among.join(" or ")}, to find what is in both`]];
    if (sel && this.brush) {
      const text = both
        ? combinedText(link)
        : own > 1
          ? combinedText({ selections: own, count: this.own?.keys, noun: this.spec?.link_noun ?? "rows" })
          : `${sel.selected.toLocaleString()} of ${sel.total.toLocaleString()} marks selected`;
      const everywhere = wide && link?.others && link.combine && clearAll;
      if (everywhere) more.push(["Clear all", () => clearAll(), "No selection in any linked plot"]);
      chips.push(["select", text, own > 1 && !everywhere ? "Clear all" : "Clear", () => this.setBrush(null, true), more]);
    } else if (sel && this.highlight && clearAll) {
      chips.push(["select", both ? combinedText(link) : "Selected in a linked plot", link?.combine ? "Clear all" : "Clear", () => clearAll(), more]);
    }
    const filters = this.filterCount();
    if (filters && this.order && this.spec) {
      const of = `${this.order.length} of ${this.spec.panels.length} panels`;
      chips.push(["filter", `${filters} ${filters === 1 ? "filter" : "filters"}: ${of}`, "Clear", () => this.setPaging({ ...this.paging, where: {}, name: "", page: 0 }, true)]);
    }
    if (this.compared() && this.spec) {
      const ref = this.compareRef!;
      const how = howShown(ref);
      const ways: [Show, string][] = [["marks", "Marks"], ["difference", "Difference"], ["percent", "Percent"]];
      // (a narrow header has no room for them: Clear stays)
      const others = this.opts.onCompare && this.spec.subtracts && this.root.clientWidth >= SWITCH_WIDTH ? ways.filter(([w]) => w !== how) : [];
      const text = this.comparedText() ?? `Compared with ${referenceName(this.spec, ref)}`;
      chips.push(["compare", text, this.canCompare() ? "Clear" : "", () => this.compareWith(null), others.map(([w, name]) => [name, () => this.compareWith(shownAs(ref, w))])]);
    }
    const pins = this.pins();
    if (pins.length && this.focused === null && this.spec) {
      const names = pins.map((i) => panelName(this.spec!, i));
      chips.push(["pin", `${pins.length} pinned`, "Unpin", () => this.setPaging({ ...this.paging, pinned: (this.paging.pinned ?? []).filter((n) => !names.includes(n)) }, true)]);
    }
    // what Python has to say of the data, the whole of it on a click
    const told = new Map<string, string>();
    const tell = (kind: string, note: { short: string; text: string } | undefined, action = "Why?"): void => {
      if (!note) return;
      told.set(kind, note.text);
      chips.push([kind, note.short, action, () => this.notify(note.text, 8000)]);
    };
    if (this.leftOut.hidden) tell("left-out", this.spec?.left_out);
    tell("colors", this.spec?.colors_repeat);
    tell("levels", this.spec?.levels_absent, "Which?");
    tell("ranges", this.spec?.ranges);
    const label = this.describe();
    if (label) this.root.setAttribute("aria-label", label);
    else this.root.removeAttribute("aria-label");
    const key = [...chips.map((c) => [c[1], c[2], ...(c[4] ?? []).map((a) => a[0])].join(" ")), ...told.values()].join("|");
    if (key === this.chipsKey) return;
    this.chipsKey = key;
    this.chips.replaceChildren(
      ...chips.map(([kind, text, action, undo, others = []]) => {
        const chip = el("span", "atr-chip");
        chip.dataset.chip = kind;
        chip.title = told.get(kind) ?? (kind === "compare" || kind === "select" ? text : "");
        chip.append(el("span", "", text));
        for (const [name, run, why] of [...others, ...(action ? [[action, undo] as [string, () => void, string?]] : [])]) {
          const b = el("button", "atr-link", name);
          b.type = "button";
          if (why) b.title = why;
          b.setAttribute("aria-label", `${name}: ${text}`);
          b.addEventListener("click", (e) => {
            e.stopPropagation();
            run();
            this.root.focus({ preventScroll: true }); // the chip goes: the keys stay with the plot
          });
          chip.append(b);
        }
        return chip;
      }),
    );
  }

  /** The paging filters set: the name's words, and each statistic's range or text. */
  private filterCount(): number {
    const where = Object.values(this.paging.where ?? {}).filter((v) =>
      typeof v === "string" ? v.trim() !== "" : Array.isArray(v) && (v[0] !== null || v[1] !== null),
    );
    return where.length + (this.paging.name?.trim() ? 1 : 0);
  }

  // ---- help -----------------------------------------------------------------------------

  /** Show or hide the keys and mouse (its toolbar button, ?). */
  private toggleHelp(show = this.help.hidden): void {
    this.help.hidden = !show;
    this.helpButton.setAttribute("aria-expanded", String(show));
    if (!show) return;
    this.hideTip();
    this.toggleExport(false);
    this.toggleSettings(false);
    this.toggleTable(false);
    this.fillHelp();
    this.help.focus();
  }

  // ---- the table view and the keys among marks ---------------------------------------------

  /** Show or hide the table view (its toolbar button, t): each panel's statistics, and the
   * rows when they are few, as HTML tables. */
  private toggleTable(show = this.tableView.hidden): void {
    if (!this.opts.table) return;
    this.tableView.hidden = !show;
    this.tableButton.setAttribute("aria-expanded", String(show));
    if (!show) return;
    this.hideTip();
    this.toggleExport(false);
    this.toggleSettings(false);
    if (!this.help.hidden) this.toggleHelp(false);
    this.tableView.focus();
    if (this.tableFor === this.spec && this.tableView.childElementCount) return;
    const spec = this.spec;
    this.tableFor = spec;
    this.fillTable(null, "Reading the table…");
    this.opts
      .table()
      .then((data) => this.tableFor === spec && this.fillTable(data, data ? "" : "No table for this plot."))
      .catch((err) => this.tableFor === spec && this.fillTable(null, `The table could not be read: ${String(err)}`));
  }

  private fillTable(data: TableView | null, message: string): void {
    const close = button('<svg viewBox="0 0 16 16" aria-hidden="true"><path d="m4 4 8 8M12 4l-8 8" /></svg>', "Close (Esc)", () => {
      this.toggleTable(false);
      this.root.focus();
    });
    close.classList.add("atr-help-close");
    const parts: (HTMLElement | string)[] = [close];
    if (message) parts.push(el("div", "atr-help-lead", message));
    if (data) {
      const n = data.panels.rows.length;
      parts.push(this.dataTable(n > 1 ? `Panels (${n})` : "The plot", data.panels.columns, data.panels.rows, n > 1));
      if (data.rows) parts.push(this.dataTable(data.rows.caption, data.rows.columns, data.rows.rows, false));
      if (data.note) parts.push(el("div", "atr-help-about", data.note));
    }
    this.tableView.replaceChildren(...parts);
  }

  /** A table: a caption, a header row, and a row a panel (its name a button that opens it)
   * or a row of data; numbers right-aligned. */
  private dataTable(caption: string, columns: string[], rows: string[][], panels: boolean): HTMLElement {
    const wrap = el("div", "atr-table-wrap");
    const table = el("table", "atr-data-table");
    table.append(el("caption", "", caption));
    // a column of numbers (and blanks): right-aligned, its header too
    const numeric = /^[-+−]?[\d.,]+(e[-+]?\d+)?%?$/i;
    const numbers = columns.map((_, k) => k > 0 && rows.some((r) => r[k]) && rows.every((r) => !r[k] || numeric.test(r[k])));
    const head = el("tr");
    columns.forEach((c, k) => {
      const th = el("th", numbers[k] ? "atr-num" : "", c);
      th.setAttribute("scope", "col");
      head.append(th);
    });
    const thead = el("thead");
    thead.append(head);
    const body = el("tbody");
    rows.forEach((row, i) => {
      const tr = el("tr");
      row.forEach((value, k) => {
        const cell = el(k === 0 ? "th" : "td", numbers[k] ? "atr-num" : "");
        if (k === 0) cell.setAttribute("scope", "row");
        if (k === 0 && panels) {
          const open = el("button", "atr-link", value);
          open.type = "button";
          open.title = `Open ${value}`;
          open.addEventListener("click", () => {
            this.toggleTable(false);
            this.setFocus(i, true);
            this.root.focus();
          });
          cell.append(open);
        } else cell.textContent = value;
        tr.append(cell);
      });
      body.append(tr);
    });
    table.append(thead, body);
    wrap.append(table);
    return wrap;
  }

  /** The panel the arrow keys step through the marks of: the one opened, or a plot's only
   * panel (null: the arrow keys move between panels). */
  private markPanel(): number | null {
    if (this.focused !== null) return this.focused;
    return (this.spec?.panels.length ?? 0) === 1 ? (this.views[0]?.panel ?? 0) : null;
  }

  private panelStops(p: number): Stop[] {
    const scene = this.scene!;
    const hidden = JSON.stringify(this.isolated);
    const c = this.stopCache;
    if (c && c.scene === scene && c.panel === p && c.hidden === hidden) return c.stops;
    const stops = stopsOf(scene, p, this.spec!, (layer, i) => this.hidden(layer, i));
    this.stopCache = { scene, panel: p, hidden, stops };
    return stops;
  }

  /** The arrow keys in a panel: step to a mark (along x, above or below, the first or last),
   * show its tooltip there and say it. Along x, the view follows the mark. */
  private stepMark(move: { step?: number; up?: number; to?: "first" | "last" }): void {
    const spec = this.spec;
    const p = this.markPanel();
    if (!spec || !this.scene || !this.lay || p === null) return;
    const stops = this.panelStops(p);
    if (!stops.length) {
      this.notify("No marks in this panel");
      return;
    }
    this.motion = null; // a panel still on its way: in its place, the mark found there
    const here = this.panelViews().find((w) => w.panel === p);
    if (!here) return;
    const k = this.markAt?.panel === p ? stops.indexOf(this.markAt.stop) : -1;
    const j = nextStop(stops, k, move, here.map);
    if (j === null) {
      const why = move.step ? (move.step < 0 ? "The first mark" : "The last mark") : move.up! < 0 ? "No mark above" : "No mark below";
      this.notify(why);
      this.say(why);
      return;
    }
    const stop = stops[j];
    this.markAt = { panel: p, stop };
    // the mark off the view along x: the view goes to it (y follows when fitted)
    const panel = spec.panels[p];
    const xr = spec.equal ? here.x : (this.xView.get(panel.xg) ?? panel.x);
    const lo = Math.min(xr[0], xr[1]);
    const hi = Math.max(xr[0], xr[1]);
    // equal units zoom y as well: the view goes to the mark along both
    if (spec.equal && (stop.x < lo || stop.x > hi || stop.y < here.y[0] || stop.y > here.y[1])) {
      this.remember();
      this.setX(panel.xg, about([stop.x, stop.x], hi - lo));
      this.setY(panel.yg, about([stop.y, stop.y], here.y[1] - here.y[0]));
    } else if (stop.x < lo || stop.x > hi) {
      this.remember();
      this.setX(panel.xg, [stop.x - (hi - lo) / 2, stop.x + (hi - lo) / 2]);
      if (this.needFit) {
        this.needFit = false;
        this.fitGroups();
      }
    }
    this.views = this.panelViews();
    const v = this.views.find((w) => w.panel === p)!;
    const x = v.map.ox + stop.x * v.map.sx;
    const y = v.map.oy + stop.y * v.map.sy;
    this.hover(x, y, { layer: this.scene.layers[stop.layer], instance: stop.instance, distance: 0 });
    if (!this.front_.hovers.length) {
      const layer = this.scene.layers[stop.layer];
      this.front_.hovers = [{ x, y, r: 4, color: colorOf(layer, stop.instance) }];
    }
    this.request();
    const at = `${j + 1} of ${stops.length}`;
    clearTimeout(this.announceTimer);
    // once the keys rest (and Python's tooltip columns have come)
    this.announceTimer = setTimeout(() => this.say(`${this.tipText() || "A mark"}. ${at}.`), 250);
  }

  /** The tooltip as one line of text: its title line, then each row's label and value. */
  private tipText(): string {
    if (this.tip.style.display === "none") return "";
    const head = [...this.tip.querySelectorAll(".atr-tip-head > span")].map((s) => s.textContent?.trim()).filter(Boolean);
    const rows = [...this.tip.querySelectorAll("tr")].map((tr) => `${tr.querySelector("th")?.textContent ?? ""}: ${tr.querySelector("td")?.textContent ?? ""}`);
    return [...head, ...rows].join(", ");
  }

  /** Say `text` to a screen reader (the live region), once (instead of a mark waiting). */
  private say(text: string): void {
    clearTimeout(this.announceTimer);
    this.announcer.textContent = "";
    requestAnimationFrame(() => (this.announcer.textContent = text));
  }

  private fillHelp(): void {
    const table = (caption: string, rows: [string, string][]): HTMLElement => {
      const t = el("table", "atr-help-table");
      t.append(el("caption", "", caption));
      for (const [k, v] of rows) {
        const tr = el("tr");
        tr.append(el("th", "", k), el("td", "", v));
        t.append(tr);
      }
      return t;
    };
    const close = button('<svg viewBox="0 0 16 16" aria-hidden="true"><path d="m4 4 8 8M12 4l-8 8" /></svg>', "Close (Esc)", () => this.toggleHelp(false));
    close.classList.add("atr-help-close");
    const version = this.spec?.package_version;
    const about = [this.rendererName && `Drawn with ${this.rendererName}`, version && `anytrellis ${version}`].filter(Boolean).join(" · ");
    const cols = el("div", "atr-help-cols");
    cols.append(
      table("Mouse", [
        ["Scroll", this.spec?.equal ? "zoom x and y together (equal units)" : "zoom x (Shift: y; over an axis: that axis)"],
        ["Drag", "pan, draw a zoom box, select with a brush or a lasso, as the mode on the left of the toolbar says"],
        ["Shift+drag", "box zoom"],
        ["Hover", "the values there; lines by colour: every one at that x"],
        ["Click", "pin the tooltip, to compare (Esc: unpin); selecting: select the mark (Shift: add one)"],
        ["Double-click", "open a panel (an axis: reset it)"],
        ["A panel's buttons", "open it, pin it, compare every panel with it"],
        ["Hover a legend entry", "its marks stand out"],
        ["Click a legend entry", "select its colour (Shift: add one)"],
        ["Double-click one", "show it alone (Esc: all)"],
        ["Drag on a gradient", "select a range of its values"],
      ]),
      table("Touch", [
        ["Pinch", this.spec?.equal ? "zoom x and y together" : "zoom (fingers side by side: x; one above the other: y)"],
        ["Two fingers", "pan"],
        ["Long press", "the values there (a tap lets them go)"],
        ["One finger", "scrolls the page; with box zoom or select on, or full screen: as a drag"],
      ]),
      table("Keys", [
        ["z  s  l", "box zoom, select, lasso (again: pan)"],
        ...(this.spec?.equal ? [] : [["y", "fit y to the data in view"] as [string, string]]),
        ["r  u", "reset the zoom, undo the last"],
        ["Esc", "unpin, clear the selection, close a panel"],
        ["← → ↑ ↓", "move between panels; in a panel opened (or a plot of one), step through its marks: along x, and to the mark above or below"],
        ["Home  End", "the first and last mark"],
        ["Enter", "open the panel reached (or under the pointer)"],
        ["p  c", "pin it first on every page, compare every panel with it"],
        ["Page Up / Down", "the previous / next panel or page"],
        ["t", "the plot as a table: each panel's statistics, and the rows when few"],
        ["e  ,  f", "export, settings (and Copy as Python), full screen"],
        ["?", "these keys"],
      ]),
    );
    this.help.replaceChildren(close, el("div", "atr-help-lead", "Click the plot first: then the keys go to it, not the notebook."), cols, el("div", "atr-help-about", about));
  }

  /** Tell Python what the plot shows, once it has stayed put a moment. */
  private reportView(): void {
    if (!this.opts.onView || !this.spec) return;
    const ranges = (views: Map<number, Range>): [number, Range][] => [...views].map(([g, r]) => [g, [r[0], r[1]]]);
    const panels = this.views.map((v): [number, number, number] => [v.panel, Math.round(v.rect.w), Math.round(v.rect.h)]);
    const view: ShownView = { width: this.width, x: ranges(this.xView), y: ranges(this.yView), panels };
    const json = JSON.stringify(view);
    if (json === this.reportedView) return;
    clearTimeout(this.viewTimer);
    this.viewTimer = setTimeout(() => {
      if (this.destroyed) return;
      this.reportedView = json;
      this.opts.onView?.(view);
    }, VIEW_REPORT_MS);
  }

  /** The marks of every layer in `views`, for a renderer: faded under a selection, the
   * selected marks again on top. */
  private markDraws(views: PanelView[]): Draw[] {
    const scene = this.scene!;
    const draws: Draw[] = [];
    // with a selection: every layer faded, then the selected marks on top
    // the marks of the panel each is compared with, grey, under its own
    const refs = this.ghostRefs();
    if (refs) {
      for (const layer of scene.layers) {
        if (layer.spec.context || layer.spec.compared === "covered") continue;
        const set = this.ghostSet(layer);
        for (const v of views) {
          const ref = refs[v.panel];
          if (ref < 0 || v.panel === ref) continue;
          const start = layer.starts[ref];
          const count = layer.starts[ref + 1] - start;
          if (!count) continue;
          const { map, rect } = v;
          const dashed = layer.dash ? this.dashSet(layer, set, ref, start, count, map) : null;
          const at = layerMap(scene, layer.spec, ref, map, rect);
          draws.push({ set: dashed ?? set, start: dashed ? 0 : start, count: dashed ? dashed.count : count, clip: rect, ...at, kind: layer.kind, halfWidth: layer.halfWidth, opacity: layer.spec.opacity });
          const heads = layer.spec.arrow ? this.arrowSet(layer, set, ref, start, count, map) : null;
          if (heads?.count) draws.push({ set: heads, start: 0, count: heads.count, clip: rect, ...at, kind: layer.kind, halfWidth: layer.halfWidth, opacity: layer.spec.opacity });
        }
      }
    }
    const passes: { layer: LayerData; set: InstanceSet }[] = [];
    scene.layers.forEach((layer, i) => passes.push({ layer, set: this.selectionSets[i]?.dim ?? this.shownSet(i) }));
    scene.layers.forEach((layer, i) => this.selectionSets[i] && passes.push({ layer, set: this.selectionSets[i]!.hi }));
    for (const { layer, set } of passes) {
      for (const v of views) {
        const p = v.panel;
        const start = layer.starts[p];
        const count = layer.starts[p + 1] - start;
        if (!count) continue;
        const { map, rect } = v;
        // a dashed line: its dashes at this panel's scales
        const dashed = layer.dash ? this.dashSet(layer, set, p, start, count, map) : layer.lineSeries ? this.gapSet(layer, set, p, start, count, map) : null;
        const at = layerMap(scene, layer.spec, p, map, rect);
        draws.push({
          set: dashed ?? set,
          start: dashed ? 0 : start,
          count: dashed ? dashed.count : count,
          clip: rect,
          ...at,
          kind: layer.kind,
          halfWidth: layer.halfWidth,
          opacity: layer.spec.opacity,
        });
        // segments' arrowheads: at this panel's scales, so they keep their size as it zooms
        const heads = layer.spec.arrow ? this.arrowSet(layer, set, p, start, count, map) : null;
        if (heads?.count) draws.push({ set: heads, start: 0, count: heads.count, clip: rect, ...at, kind: layer.kind, halfWidth: layer.halfWidth, opacity: layer.spec.opacity });
      }
    }
    for (const layer of scene.layers) {
      const { compared: how, context } = layer.spec;
      if (!how || how === "covered" || (!refs && !context)) continue;
      for (const v of views) {
        const p = context ? v.panel : refs![v.panel];
        if (p < 0 || (!context && v.panel === p)) continue;
        const set = this.outlineOf(layer, p);
        if (set.count) draws.push({ set, start: 0, count: set.count, clip: v.rect, ...layerMap(scene, layer.spec, p, v.map, v.rect), kind: OUTLINE_KIND, halfWidth: OUTLINE / 2, opacity: 1 });
      }
    }
    return draws;
  }

  /** The outline of a layer's bars or areas of panel `p`, over the panel's own marks, which
   * cover them: in the text's colour, or a context layer's own when it was given one. */
  private outlineOf(layer: LayerData, p: number): InstanceSet {
    const key = `${layer.set.key}:outline${p}`;
    const had = this.outlineSets.get(key);
    const ink = this.theme.text;
    if (had && had.source === layer.set && had.ink === ink) return had.set;
    const solid = layer.spec.color.solid;
    const own = layer.spec.context && !(solid && GHOST.every((c, k) => c === solid[k]));
    const set = outlineSet(this.scene!, layer, p, barsAlongY(this.spec!), own ? null : rgbBytes(ink), ++selectionVersion);
    this.outlineSets.set(key, { source: layer.set, ink, set });
    return set;
  }

  /** What the plot says of the panel compared with (null: none, or no other is shown). */
  private comparedText(): string | null {
    if (this.spec?.difference) return this.spec.difference.text;
    const refs = this.ghostRefs();
    if (!refs || !this.spec || !this.scene || !this.lay) return null;
    const shown = this.lay.panels.map((b) => b.index);
    const said = this.comparedSaid;
    if (said && said.scene === this.scene && said.refs === refs && said.shown === shown.join()) return said.text;
    const text = comparedNote(this.scene, referenceName(this.spec, this.compareRef!), refs, shown);
    this.comparedSaid = { scene: this.scene, refs, shown: shown.join(), text };
    return text;
  }

  /** The plot's description, and the panel it is compared with. */
  private describe(): string {
    const note = this.comparedText();
    return [this.spec?.description, note && `${note}.`].filter(Boolean).join(" ");
  }

  /** A layer's instances in grey (the compared panel's marks drawn in the others), as a
   * context layer's: kept while the layer's set stays the same. */
  private ghostSet(layer: LayerData): InstanceSet {
    const had = this.ghostSets.get(layer);
    if (had && had.key === `${layer.set.key}:ghost` && had.count === layer.set.count) return had;
    const src = layer.set.colors;
    const colors = new Uint8Array(src.length);
    for (let k = 0; k < layer.set.count; k++) {
      colors[k * 4] = GHOST[0];
      colors[k * 4 + 1] = GHOST[1];
      colors[k * 4 + 2] = GHOST[2];
      colors[k * 4 + 3] = Math.round(src[k * 4 + 3] * GHOST_ALPHA);
    }
    const set: InstanceSet = { ...layer.set, key: `${layer.set.key}:ghost`, version: ++selectionVersion, colors };
    this.ghostSets.set(layer, set);
    return set;
  }

  /** A dashed line's dashes in panel `p` at the map's scales (kept while those and its
   * instances stay the same: a pan doesn't cut them again). */
  private dashSet(layer: LayerData, set: InstanceSet, p: number, start: number, count: number, map: PanelMap): InstanceSet {
    const key = `${set.key}:dash${p}`;
    const had = this.dashSets.get(key);
    if (had && had.source === set && had.version === set.version && had.sx === map.sx && had.sy === map.sy) return had.set;
    const dash = layer.dash!;
    const cut = dashPieces(set, start, count, map.sx, map.sy, dash.codes, dash.patterns, layer.halfWidth * 2);
    const made: InstanceSet = { key, version: ++selectionVersion, count: cut.count, coords: cut.coords, colors: cut.colors, base: cut.base };
    this.dashSets.set(key, { source: set, version: set.version, sx: map.sx, sy: map.sy, set: made });
    return made;
  }

  /** Points in a swarm (`points(jitter="swarm")`): laid out across their bands at each
   * panel's size and initial scales, so zooming in spreads them apart as any plot's; again
   * when a panel's size changes. Their places themselves move, so hovering, brushing and
   * selecting find them where they are drawn (figure.py draws the same). */
  private layOutSwarms(lay: Layout): void {
    const scene = this.scene!;
    const spec = this.spec!;
    const onX = spec.x.kind === "band";
    for (const layer of scene.layers) {
      if (!layer.spec.swarm) continue;
      const key = lay.panels.map((b) => `${b.index}:${b.rect.w.toFixed(1)}x${b.rect.h.toFixed(1)}`).join(",");
      const had = this.swarms.get(layer);
      if (had?.key === key) continue;
      const home = had?.home ?? layer.coords.slice();
      const reach = SWARM_REACH * (layer.spec.slot ?? 1); // dodged: a colour's slot
      const coords = home.slice();
      const f32 = new Float32Array(layer.set.coords);
      for (const box of lay.panels) {
        const p = box.index;
        const ps = spec.panels[p];
        const map = panelMap(box.rect, ps.x, ps.y, !!spec.x.reverse, !!spec.y.reverse);
        const band = Math.abs(onX ? map.sx : map.sy);
        const along = Math.abs(onX ? map.sy : map.sx);
        const idx: number[] = [];
        for (let i = layer.starts[p]; i < layer.starts[p + 1]; i++) {
          if (Number.isFinite(home[i * 4]) && Number.isFinite(home[i * 4 + 1])) idx.push(i);
        }
        // by band: the instances at each category's middle
        const bands = new Map<number, number[]>();
        for (const i of idx) {
          const c = home[i * 4 + (onX ? 0 : 1)];
          const list = bands.get(c);
          if (list) list.push(i);
          else bands.set(c, [i]);
        }
        for (const members of bands.values()) {
          const v = members.map((i) => home[i * 4 + (onX ? 1 : 0)] * along);
          const r = members.map((i) => (layer.radii ? layer.radii[i] : layer.halfWidth));
          const off = swarm(v, r, reach * band);
          members.forEach((i, k) => {
            const a = onX ? 0 : 1;
            const moved = home[i * 4 + a] + off[k] / band;
            coords[i * 4 + a] = moved;
            coords[i * 4 + a + 2] = moved;
            const base = onX ? scene.baseX[p] : scene.baseY[p];
            f32[i * 4 + a] = moved - base;
            f32[i * 4 + a + 2] = moved - base;
          });
        }
      }
      layer.coords = coords;
      const root = layer.set.key.replace(/:swarm\d+$/, "");
      layer.set = { ...layer.set, key: `${root}:swarm${++selectionVersion}`, version: ++selectionVersion, coords: f32 };
      this.swarms.set(layer, { home, key });
      this.needSelect = true;
    }
  }

  /** A line less what is under the values written on it, in panel `p` (null: none there;
   * kept while those and the scales stay the same). */
  private gapSet(layer: LayerData, set: InstanceSet, p: number, start: number, count: number, map: PanelMap): InstanceSet | null {
    const scene = this.scene!;
    const index = scene.layers.indexOf(layer);
    const labels = this.values.get(p)?.labels ?? [];
    if (!labels.some((l) => l.layer === index)) return null;
    const key = `${set.key}:gap${p}`;
    const had = this.gapSets.get(key);
    if (had && had.source === set && had.labels === labels && had.sx === map.sx && had.sy === map.sy) return had.set;
    const boxes = labels.filter((l) => l.layer === index).map((l) => ({ ...labelBox(l, map), x: (l.x - scene.baseX[p]) * map.sx, y: (l.y - scene.baseY[p]) * map.sy }));
    const cut = lineGaps(set, start, count, map.sx, map.sy, boxes);
    const made: InstanceSet = { key, version: ++selectionVersion, count: cut.count, coords: cut.coords, colors: cut.colors };
    this.gapSets.set(key, { source: set, labels, sx: map.sx, sy: map.sy, set: made });
    return made;
  }

  /** The values written on the lines in view. A panel's are placed when it is first drawn;
   * while it zooms or pans they stay on their lines, and are placed again once it rests
   * (`VALUES_MS`), so they don't jump about. `now`: an image, placed as it is drawn. */
  private valuesOn(views: PanelView[], moving: boolean, now = false): LineLabel[] {
    const scene = this.scene!;
    if (!scene.layers.some((l) => l.lineSeries)) return [];
    const theme = this.panelTheme();
    const ctx = this.front.getContext("2d")!;
    const iso = this.isolated;
    const sets = scene.layers.map((l) => (l.lineSeries ? l.set.key : "")).join();
    const made = `${sets};${theme.fontSize}px ${theme.font};${iso ? `${iso.index}:${iso.level}` : ""}`;
    const out: LineLabel[] = [];
    let wait = false;
    for (const v of views) {
      const view = `${v.x};${v.y};${v.rect.w};${v.rect.h}`;
      let had = this.values.get(v.panel);
      let place = !had || had.made !== made;
      if (had && !place && had.view !== view) {
        const at = performance.now();
        if (had.seen !== view) [had.seen, had.moved] = [view, at]; // on the move
        place = now || (!moving && at - had.moved >= VALUES_MS);
        wait ||= !place;
      }
      if (!had || place) {
        ctx.save();
        ctx.font = `${theme.fontSize * LABEL_SIZE}px ${theme.font}`;
        had = { made, view, seen: view, moved: 0, labels: lineLabels(scene.layers, v, (t) => ctx.measureText(t).width, theme.fontSize, (layer, i) => this.hidden(layer, i)) };
        ctx.restore();
        this.values.set(v.panel, had);
      }
      out.push(...had.labels);
    }
    if (wait && !moving) {
      clearTimeout(this.valuesTimer);
      this.valuesTimer = window.setTimeout(() => this.request(), VALUES_MS + 10);
    }
    return out;
  }

  /** Segments' arrowheads in panel `p` at the map's scales (kept while those and its
   * instances stay the same, as a dashed line's dashes). */
  private arrowSet(layer: LayerData, set: InstanceSet, p: number, start: number, count: number, map: PanelMap): InstanceSet {
    const key = `${set.key}:arrow${p}`;
    const had = this.dashSets.get(key);
    if (had && had.source === set && had.version === set.version && had.sx === map.sx && had.sy === map.sy) return had.set;
    const cut = arrowHeads(set, start, count, map.sx, map.sy, layer.spec.arrow!, layer.halfWidth * 2);
    const made: InstanceSet = { key, version: ++selectionVersion, count: cut.count, coords: cut.coords, colors: cut.colors, base: cut.base };
    this.dashSets.set(key, { source: set, version: set.version, sx: map.sx, sy: map.sy, set: made });
    return made;
  }

  // ---- input ----------------------------------------------------------------------------

  /** The view (index in this.views) under a point of the stage, or -1. */
  private viewAt(x: number, y: number): number {
    const views = this.views;
    for (let i = 0; i < views.length; i++) {
      const r = views[i].rect;
      if (x >= r.x && x <= r.x + r.w && y >= r.y && y <= r.y + r.h) return i;
    }
    return -1;
  }

  private local(e: MouseEvent): [number, number] {
    const r = this.stage.getBoundingClientRect();
    return [e.clientX - r.left, e.clientY - r.top];
  }

  /** Scrolling zooms once the plot has the focus (clicked), or in full screen. */
  private isActive(): boolean {
    return this.isFullscreen() || this.root.matches(":focus-within");
  }

  private listen(): void {
    const stage = this.stage;
    const signal = this.abort.signal;
    // entering or leaving full screen (the button, f, Esc or the browser's own controls)
    document.addEventListener("fullscreenchange", () => this.fullscreenChanged(), { signal });
    // a click outside the Export menu (or the filters) closes it (its path, not its target: in a shadow root,
    // marimo's, the document sees the target as the shadow's host)
    document.addEventListener(
      "pointerdown",
      (e) => {
        const path = e.composedPath();
        if (!this.exportMenu.hidden && !path.includes(this.exportMenu) && !path.includes(this.exportButton)) this.toggleExport(false);
        if (!this.compareMenu.hidden && !path.includes(this.compareMenu) && !path.includes(this.compareTool)) this.compareMenu.hidden = true;
        if (!this.settingsPanel.hidden && !path.includes(this.settingsPanel) && !path.includes(this.settingsButton)) this.toggleSettings(false);
        if (!this.help.hidden && !path.includes(this.help) && !path.includes(this.helpButton)) this.toggleHelp(false);
        if (!this.tableView.hidden && !path.includes(this.tableView) && !path.includes(this.tableButton)) this.toggleTable(false);
        if (this.pager.menuOpen && !path.includes(this.pager.el)) this.pager.closeMenus();
      },
      { signal, capture: true },
    );
    stage.addEventListener(
      "wheel",
      (e) => {
        if (!this.spec || !this.isActive()) return;
        const [x, y] = this.local(e);
        const onAxis = this.axisAt(x, y);
        const vi = onAxis ? onAxis.view : this.viewAt(x, y);
        if (vi < 0) return;
        e.preventDefault();
        const scale = e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? 400 : 1;
        const dx = e.deltaX * scale;
        const dy = e.deltaY * scale;
        const v = this.views[vi];
        const panel = this.spec.panels[v.panel];
        if (e.timeStamp - this.lastWheel > WHEEL_GESTURE) this.remember();
        this.lastWheel = e.timeStamp;
        // a trackpad's sideways swipe pans x; macOS turns Shift+wheel into a sideways scroll
        const sideways = Math.abs(dx) > Math.abs(dy);
        const axis: Axis = onAxis ? onAxis.axis : e.shiftKey ? "y" : "x";
        if (sideways && !e.shiftKey && !onAxis) {
          const shift = dx / v.map.sx;
          this.setX(panel.xg, [v.x[0] + shift, v.x[1] + shift]);
        } else {
          const factor = Math.exp((sideways ? dx : dy) * ZOOM_SPEED);
          if (this.spec.equal) {
            // both, about the pointer (over an axis: about the panel's middle across it)
            const cx = onAxis?.axis === "y" ? v.rect.x + v.rect.w / 2 : x;
            const cy = onAxis?.axis === "x" ? v.rect.y + v.rect.h / 2 : y;
            this.setEqual(v, zoom(v.x, (cx - v.map.ox) / v.map.sx, factor), zoom(v.y, (cy - v.map.oy) / v.map.sy, factor));
          } else if (axis === "y") this.setY(panel.yg, zoom(v.y, (y - v.map.oy) / v.map.sy, factor));
          else this.setX(panel.xg, zoom(v.x, (x - v.map.ox) / v.map.sx, factor));
        }
        this.hideTip();
        this.request();
      },
      { passive: false, signal },
    );
    stage.addEventListener(
      "pointerdown",
      (e) => {
        if (e.button !== 0) return;
        const focused = this.root.contains(document.activeElement);
        this.root.focus({ preventScroll: true });
        const [x, y] = this.local(e);
        if (e.pointerType === "touch") {
          this.touches.set(e.pointerId, [x, y]);
          if (this.touches.size === 2) {
            this.startPinch();
            return;
          }
          if (this.touches.size > 2) return;
          this.startPress(e.pointerId, x, y);
          // one finger scrolls the page, unless a drag draws something or there is no page
          if (!this.captures()) return;
        }
        const onAxis = this.axisAt(x, y);
        const vi = onAxis ? onAxis.view : this.viewAt(x, y);
        if (vi < 0) return;
        const v = this.views[vi];
        let kind: Drag["kind"];
        if (onAxis) kind = onAxis.axis;
        else if (this.mode === "zoom") kind = e.shiftKey ? "pan" : "box";
        else if (e.shiftKey) kind = "box";
        else if (this.mode === "select" || this.mode === "lasso") {
          this.dragPart = this.brushAt(v, x, y);
          kind = this.dragPart ? "move" : this.mode === "lasso" ? "lasso" : "brush";
          this.dragBrush = this.brush;
        } else kind = "pan";
        this.drag = { kind, view: vi, x, y, xr: [...v.x], yr: [...v.y], moved: false, focused, path: kind === "lasso" ? [[x, y]] : undefined };
        stage.setPointerCapture(e.pointerId);
      },
      { signal },
    );
    stage.addEventListener(
      "pointermove",
      (e) => {
        const [x, y] = this.local(e);
        if (e.pointerType === "touch" && this.touches.has(e.pointerId)) {
          this.touches.set(e.pointerId, [x, y]);
          if (this.pinch) {
            this.movePinch();
            return;
          }
          const p = this.press;
          if (p && p.id === e.pointerId && !p.fired && Math.hypot(x - p.x, y - p.y) > PRESS_SLOP) {
            p.moved = true;
            clearTimeout(p.timer);
          }
          if (!this.drag || p?.fired) return;
        }
        if (this.drag && this.spec) {
          const d = this.drag;
          const v = this.views[d.view];
          if (!v) return;
          if (!d.moved && Math.hypot(x - d.x, y - d.y) < 3) return;
          if (!d.moved && d.kind !== "box" && d.kind !== "brush" && d.kind !== "move") this.remember();
          d.moved = true;
          this.hideTip();
          this.front_.readout = null;
          if (d.kind === "box") {
            const b = this.zoomBoxOf(d, x, y);
            this.front_.box = b?.rect ?? null;
            this.front_.ghosts = b ? this.ghostsOf(d.view, b.rect, b.along) : [];
            this.front_.crossX = null;
            this.front_.hovers = [];
            this.request();
            return;
          }
          if (d.kind === "brush") {
            this.front_.hovers = [];
            this.setBrush(this.placed(this.brushOf(d, x, y), v.panel, this.dragBrush), false);
            this.opts.onBrushing?.(this.brush);
            return;
          }
          if (d.kind === "lasso" && d.path) {
            const last = d.path[d.path.length - 1];
            if (Math.hypot(x - last[0], y - last[1]) >= 2) d.path.push([x, y]);
            this.front_.hovers = [];
            this.setBrush(this.placed(this.lassoOf(d), v.panel, this.dragBrush), false);
            this.opts.onBrushing?.(this.brush);
            return;
          }
          if (d.kind === "move" && this.dragPart) {
            const b = this.dragPart;
            const mx = (x - d.x) / v.map.sx;
            const my = (y - d.y) / v.map.sy;
            this.front_.hovers = [];
            const lasso = b.lasso ? b.lasso.map(([a, c]): [number, number] => [a + mx, c + my]) : null;
            const moved = { x: b.x ? ([b.x[0] + mx, b.x[1] + mx] as Range) : null, y: b.y ? ([b.y[0] + my, b.y[1] + my] as Range) : null, panel: b.panel ?? null, legend: b.legend ?? null, lasso };
            this.setBrush(this.placed(moved, b.panel ?? null, this.dragBrush), false);
            this.opts.onBrushing?.(this.brush);
            return;
          }
          const dx = (x - d.x) / v.map.sx;
          const dy = (y - d.y) / v.map.sy;
          const panel = this.spec.panels[v.panel];
          // a fitted y follows x: dragging pans x alone
          if (d.kind !== "y") this.setX(panel.xg, [d.xr[0] - dx, d.xr[1] - dx]);
          if (d.kind === "y" || (d.kind === "pan" && !this.fitY)) this.setY(panel.yg, [d.yr[0] - dy, d.yr[1] - dy]);
          this.request();
          return;
        }
        const onAxis = this.axisAt(x, y);
        this.front.style.cursor = onAxis ? (onAxis.axis === "x" ? "ew-resize" : "ns-resize") : "";
        this.hover(x, y);
      },
      { signal },
    );
    const end = (e: PointerEvent): void => {
      if (e.pointerType === "touch" && this.touches.has(e.pointerId)) {
        this.touches.delete(e.pointerId);
        if (this.pinch || this.touches.size) {
          // a pinch ends with its first finger up; the other does nothing till it lifts
          if (this.pinch) this.pinch = null;
          this.drag = null;
          return;
        }
        const p = this.press;
        this.press = null;
        if (p) clearTimeout(p.timer);
        if (p?.fired) {
          this.drag = null; // the long press showed the values: they stay
          return;
        }
        if (!this.drag) {
          if (e.type === "pointercancel" && p?.moved !== false && !this.toldTouch) {
            this.toldTouch = true; // one finger scrolled the page
            this.notify("Two fingers to pan and zoom; a long press for the values", 2400);
          } else if (e.type === "pointerup" && p && !p.moved) this.tap(...this.local(e), e.shiftKey);
          return;
        }
      }
      const d = this.drag;
      if (d) stage.releasePointerCapture?.(e.pointerId);
      this.drag = null;
      // a click on a line's end label: as on its legend entry, its marks selected
      const label = d && !d.moved && e.type === "pointerup" ? this.endAt(...this.local(e)) : null;
      if (label && label.legend !== null) {
        this.pickLegend(label.legend, label.series, e.shiftKey || e.metaKey || e.ctrlKey);
        return;
      }
      // a click (not a drag) pins the tooltip shown, or unpins one; not the click that gives
      // the plot the keys
      // selecting: a click selects the mark under it (Shift, Cmd or Ctrl: adds it, or takes
      // it away), or clears the selection
      const selecting = this.mode === "select" || this.mode === "lasso";
      if (d && !d.moved && e.type === "pointerup" && selecting && (d.kind === "brush" || d.kind === "lasso" || d.kind === "move" || d.kind === "box")) {
        this.dragBrush = null;
        this.front_.box = null;
        this.front_.ghosts = [];
        this.clickSelect(d.view, ...this.local(e), e.shiftKey || e.metaKey || e.ctrlKey);
        return;
      }
      if (d && !d.moved && d.focused && e.type === "pointerup" && (d.kind === "pan" || d.kind === "box")) {
        if (this.tip.style.display === "block") this.pin();
        else this.unpin();
      }
      if (d?.kind === "brush" || d?.kind === "lasso" || d?.kind === "move") {
        this.dragBrush = null;
        if (e.type === "pointercancel") return;
        if (!d.moved) return;
        this.opts.onSelect?.(this.brush); // its count: in the selection's chip
        return;
      }
      if (d?.kind === "box" && (this.front_.box || this.front_.ghosts.length)) {
        if (e.type === "pointerup" && d.moved) {
          const [x, y] = this.local(e);
          this.applyBox(d, x, y);
        }
        this.front_.box = null;
        this.front_.ghosts = [];
        this.request();
      }
    };
    stage.addEventListener("pointerup", end, { signal });
    stage.addEventListener("pointercancel", end, { signal });
    // two fingers are the plot's: the page neither scrolls nor zooms under them
    stage.addEventListener(
      "touchmove",
      (e) => {
        if (e.touches.length >= 2 && e.cancelable) e.preventDefault();
      },
      { passive: false, signal },
    );
    // a long press shows the values, not the browser's menu
    stage.addEventListener("contextmenu", (e) => this.press && e.preventDefault(), { signal });
    stage.addEventListener(
      "pointerleave",
      () => {
        this.pointerPanel = null;
        this.toolsAt(-1, -1);
        if (!this.drag) this.clearHover();
      },
      { signal },
    );
    // double-click: open the panel, or back to all; a plot of one panel resets its zoom
    stage.addEventListener(
      "dblclick",
      (e) => {
        if (!this.spec) return;
        const [x, y] = this.local(e);
        const onAxis = this.axisAt(x, y);
        if (onAxis) {
          this.resetAxis(onAxis.view, onAxis.axis);
          return;
        }
        const vi = this.viewAt(x, y);
        if (this.spec.panels.length < 2) {
          if (vi >= 0) this.resetZoom();
        } else if (this.focused !== null) this.setFocus(null, true);
        else if (vi >= 0) this.setFocus(this.views[vi].panel, true);
      },
      { signal },
    );
    // the keys handled stop here: JupyterLab would also act on them (in command mode, Enter
    // edits a cell, f finds); buttons keep Enter and Space
    this.root.addEventListener(
      "keydown",
      (e) => {
        if ((e.metaKey || e.ctrlKey) && !e.altKey && !e.shiftKey && e.key.toLowerCase() === "z") {
          this.undo();
          e.preventDefault();
          e.stopPropagation();
          return;
        }
        if (e.metaKey || e.ctrlKey || e.altKey) return;
        if ((e.key === "Enter" || e.key === " ") && (e.target as HTMLElement).closest("button")) return;
        // typing in the pager's fields: Escape closes the filters, other keys are the field's
        if ((e.target as HTMLElement).closest("input, select, textarea")) {
          if (e.key === "Escape" && this.pager.menuOpen) {
            this.pager.closeMenus();
            this.root.focus();
            e.preventDefault();
            e.stopPropagation();
          }
          return;
        }
        if (this.key(e.key)) {
          e.preventDefault();
          e.stopPropagation();
        }
      },
      { signal },
    );
  }

  /** A key pressed with the plot focused; true when it is the plot's. */
  private key(key: string): boolean {
    const many = (this.spec?.panels.length ?? 0) > 1;
    switch (key) {
      case "f":
        this.toggleFullscreen();
        return true;
      case "e":
        this.toggleExport();
        return true;
      case ",":
        if (this.settingsButton.hidden) return false;
        this.toggleSettings();
        return true;
      case "?":
        this.toggleHelp();
        return true;
      case "r":
      case "0":
        this.resetZoom();
        return true;
      case "u":
        this.undo();
        return true;
      case "z":
        this.setMode(this.mode === "zoom" ? "pan" : "zoom");
        return true;
      case "s":
        this.setMode(this.mode === "select" ? "pan" : "select");
        return true;
      case "l":
        this.setMode(this.mode === "lasso" ? "pan" : "lasso");
        return true;
      case "y":
        if (this.spec?.y.kind === "band") return false;
        if (this.spec?.equal) {
          this.notify("Equal units: y zooms with x");
          return true;
        }
        this.setFitY(!this.fitY, true);
        return true;
      case "Enter":
        if (!many || this.focused !== null) return false;
        if (this.keyPanel() === null) {
          this.notify("Point at a panel, or reach it with the arrow keys, to open it");
          return true;
        }
        this.setFocus(this.keyPanel(), true);
        return true;
      case "ArrowLeft":
      case "ArrowRight":
      case "ArrowUp":
      case "ArrowDown":
        if (many && this.focused === null) {
          this.moveRing(key === "ArrowLeft" ? -1 : key === "ArrowRight" ? 1 : 0, key === "ArrowUp" ? -1 : key === "ArrowDown" ? 1 : 0);
          return true;
        }
        // in a panel opened (or a plot of one): its marks
        this.stepMark(key === "ArrowLeft" || key === "ArrowRight" ? { step: key === "ArrowLeft" ? -1 : 1 } : { up: key === "ArrowUp" ? -1 : 1 });
        return true;
      case "Home":
      case "End":
        if (this.markPanel() === null) return false;
        this.stepMark({ to: key === "Home" ? "first" : "last" });
        return true;
      case "t":
        if (!this.opts.table) return false;
        this.toggleTable();
        return true;
      case "p":
        if (!many) return false;
        if (this.keyPanel() === null) {
          this.notify("Point at a panel, or reach it with the arrow keys, to pin it");
          return true;
        }
        this.togglePin(this.keyPanel()!);
        return true;
      case "c":
        if (!many) return false;
        if (this.keyPanel() === null) {
          this.notify("Point at a panel, or reach it with the arrow keys, to compare with it");
          return true;
        }
        this.toggleCompare(this.keyPanel()!);
        return true;
      case "Escape":
        if (!this.help.hidden) {
          this.toggleHelp(false);
          this.root.focus();
          return true;
        }
        if (!this.tableView.hidden) {
          this.toggleTable(false);
          this.root.focus();
          return true;
        }
        if (!this.exportMenu.hidden) {
          this.toggleExport(false);
          return true;
        }
        if (!this.compareMenu.hidden) {
          this.leaveCompareMenu();
          return true;
        }
        if (!this.settingsPanel.hidden) {
          this.toggleSettings(false);
          this.settingsButton.focus();
          return true;
        }
        if (this.pager.menuOpen) {
          this.pager.closeMenus();
          return true;
        }
        if (this.pinned) {
          this.unpin();
          return true;
        }
        if (this.isolated) {
          this.isolate(null);
          return true;
        }
        if (this.markAt) {
          this.markAt = null;
          this.clearHover();
          return true;
        }
        if (this.ring !== null && this.focused === null) {
          this.ring = null;
          this.toolsAt(-1, -1);
          this.request();
          return true;
        }
        if (this.compared() && this.focused === null) {
          this.compareWith(null);
          return true;
        }
        if (this.brush) {
          // combined: the panel's the pointer is on, or else the last made
          const parts = brushParts(this.brush);
          const own = parts.find((b) => brushPanel(b) === this.pointerPanel) ?? parts.at(-1)!;
          this.setBrush(parts.length > 1 ? withPart(this.brush, null, brushPanel(own)) : null, true);
          return true;
        }
        if (this.highlight && !this.link?.combine && this.focused === null && this.opts.onClear) {
          this.opts.onClear();
          return true;
        }
        if (this.focused === null) return false;
        this.setFocus(null, true);
        return true;
      case "Backspace":
        if (this.focused === null) return false;
        this.setFocus(null, true);
        return true;
      case "PageUp":
      case "PageDown":
        if (this.focused === null) {
          if (!this.order) return false;
          this.turnPage(key === "PageDown" ? 1 : -1);
          return true;
        }
        this.stepPanel(key === "PageDown" ? 1 : -1);
        return true;
      default:
        return false;
    }
  }

  /** The labels at the ends of lines in `views`, measured in the panels' font on `ctx`. */
  private endsOf(views: PanelView[], ctx: CanvasRenderingContext2D): EndLabel[] {
    const scene = this.scene!;
    if (!scene.layers.some((l) => l.endSeries)) return [];
    const theme = this.panelTheme();
    ctx.save();
    ctx.font = `${theme.fontSize}px ${theme.font}`;
    const measure = (t: string): number => ctx.measureText(t).width;
    const iso = this.isolated;
    // another series shown alone: its label alone
    const hidden = (layer: LayerData, s: number): boolean => !!iso && layer.spec.end_labels?.legend === iso.index && s !== iso.level;
    const out = endLabels(scene.layers, views, measure, theme.fontSize, hidden);
    ctx.restore();
    return out;
  }

  /** The panel tools on the panel under a point (its strip included); the ring's when
   * the pointer is on none. */
  private toolsAt(x: number, y: number): void {
    let at: number | null = null;
    for (const box of this.lay?.panels ?? []) {
      const r = box.rect;
      const s = box.strip;
      const inStrip = !!s && x >= s.x && x <= s.x + s.w && y >= s.y && y <= s.y + s.h;
      if (inStrip || (x >= r.x && x <= r.x + r.w && y >= r.y && y <= r.y + r.h)) at = box.index;
    }
    this.toolPanel = at ?? this.ring;
    this.updateTools();
  }

  /** Show the panel tools on `toolPanel`: at its strip's right end (or inside the panel's
   * top right, without a strip of its own). */
  private updateTools(): void {
    const spec = this.spec;
    const box = this.lay?.panels.find((b) => b.index === this.toolPanel);
    if (!spec || !box || spec.panels.length < 2 || this.drag || spec.panel_buttons === false) {
      this.tools.hidden = true;
      return;
    }
    const open = this.focused !== null;
    this.openTool.hidden = open;
    this.pinTool.hidden = open || !this.pinnable();
    const pinned = this.pins().includes(box.index);
    this.pinTool.classList.toggle("atr-on", pinned);
    this.pinTool.setAttribute("aria-pressed", String(pinned));
    const ref = this.isReference(box.index);
    const ways = choices(spec, box.index).length;
    this.compareTool.hidden = !this.canCompare();
    this.compareTool.classList.toggle("atr-on", ref);
    this.compareTool.setAttribute("aria-pressed", String(ref));
    this.compareTool.title = ref ? "Compare with none (c, Esc)" : ways > 1 ? "Compare with this row, column or panel (c)" : "Compare with this: its marks in every panel (c)";
    if (ways > 1) this.compareTool.setAttribute("aria-haspopup", "menu");
    else this.compareTool.removeAttribute("aria-haspopup");
    this.tools.hidden = false;
    const h = this.tools.offsetHeight;
    const w = this.tools.offsetWidth;
    const s = box.strip;
    const r = box.rect;
    const left = (s ? s.x + s.w : r.x + r.w) - w - 1;
    const top = s ? s.y + (s.h - h) / 2 : r.y + 2;
    this.tools.style.left = `${Math.max(r.x, left)}px`;
    this.tools.style.top = `${top}px`;
  }

  /** Scroll the stage sideways, if it scrolls, until `r` is in view (to its ends: with the
   * axes on the left, the strips on the right). */
  private reveal(r: Rect): void {
    const s = this.scroller;
    if (this.stageWidth <= s.clientWidth) return;
    const boxes = this.lay?.panels ?? [];
    const first = Math.min(...boxes.map((b) => b.rect.x));
    const last = Math.max(...boxes.map((b) => b.rect.x + b.rect.w));
    if (r.x <= first) s.scrollLeft = 0;
    else if (r.x + r.w >= last) s.scrollLeft = this.stageWidth;
    else if (r.x < s.scrollLeft) s.scrollLeft = r.x - REVEAL;
    else if (r.x + r.w > s.scrollLeft + s.clientWidth) s.scrollLeft = r.x + r.w + REVEAL - s.clientWidth;
  }

  /** Shade the sides the stage goes on past (a scrollbar may be hidden until it moves). */
  private markEdges(): void {
    const s = this.scroller;
    const over = this.stageWidth - this.width;
    this.frame.classList.toggle("atr-more-left", over > 0 && s.scrollLeft > 1);
    this.frame.classList.toggle("atr-more-right", over > 0 && s.scrollLeft < over - 1);
  }

  /** Move the arrow keys' ring to the next panel that way (from none: the first shown). */
  private moveRing(dx: number, dy: number): void {
    const boxes = this.lay?.panels ?? [];
    if (!this.spec || boxes.length < 2) return;
    const from = boxes.find((b) => b.index === this.ring);
    let next = boxes[0];
    if (from) {
      const cx = from.rect.x + from.rect.w / 2;
      const cy = from.rect.y + from.rect.h / 2;
      // the nearest whose centre is that way, straight on counting more than aside
      let best = Infinity;
      let found = null;
      for (const b of boxes) {
        const ox = b.rect.x + b.rect.w / 2 - cx;
        const oy = b.rect.y + b.rect.h / 2 - cy;
        const ahead = ox * dx + oy * dy;
        if (ahead <= 1) continue;
        const aside = Math.abs(ox * dy) + Math.abs(oy * dx);
        const d = ahead + 3 * aside;
        if (d < best) {
          best = d;
          found = b;
        }
      }
      if (!found) {
        this.notify("No panel that way");
        return;
      }
      next = found;
    }
    this.ring = next.index;
    this.toolPanel = next.index;
    this.reveal(next.rect);
    this.updateTools();
    const pinned = this.pins().includes(next.index) ? " · pinned" : "";
    this.notify(`${panelName(this.spec, next.index)}${pinned} · Enter opens, p pins, c compares`);
    this.request();
  }

  /** The panel a key acts on: the arrow keys' ring's, else the one under the pointer. */
  private keyPanel(): number | null {
    return this.ring ?? this.pointerPanel ?? this.focused;
  }

  /** Whether one finger draws on the plot (a box, a brush; full screen: pans) rather than
   * scrolling the page. */
  private captures(): boolean {
    return this.mode !== "pan" || this.isFullscreen();
  }

  /** The stage's touch-action: one finger scrolls the page, or is the plot's. */
  private updateCapture(): void {
    this.root.classList.toggle("atr-capture", this.captures());
  }

  /** A finger down: after a moment held still, the values there, pinned (they stay). */
  private startPress(id: number, x: number, y: number): void {
    if (this.press) clearTimeout(this.press.timer);
    const press: Press = {
      id,
      x,
      y,
      moved: false,
      fired: false,
      timer: setTimeout(() => {
        if (this.press !== press || press.moved || this.pinch) return;
        press.fired = true;
        this.drag = null;
        this.unpin(false);
        this.hover(press.x, press.y);
        if (this.tip.style.display === "block") this.pin();
      }, LONG_PRESS_MS),
    };
    this.press = press;
  }

  /** A tap (one finger, not held): as a click, it lets a pinned tooltip go, or picks a
   * line's name. */
  private tap(x: number, y: number, add: boolean): void {
    const label = this.endAt(x, y);
    if (label && label.legend !== null) {
      this.pickLegend(label.legend, label.series, add);
      return;
    }
    this.unpin();
  }

  /** A second finger down: the pinch starts, on the panel under the two (a drag the first
   * began, let go). */
  private startPinch(): void {
    if (this.press) clearTimeout(this.press.timer);
    this.press = null;
    this.drag = null;
    this.dragBrush = null;
    this.front_.box = null;
    this.front_.ghosts = [];
    this.hideTip();
    const [a, b] = [...this.touches.values()];
    let vi = this.viewAt((a[0] + b[0]) / 2, (a[1] + b[1]) / 2);
    if (vi < 0) vi = this.viewAt(a[0], a[1]);
    if (vi < 0) {
      this.pinch = null;
      return;
    }
    const v = this.views[vi];
    const dx = Math.abs(b[0] - a[0]);
    const dy = Math.abs(b[1] - a[1]);
    const axes = this.spec?.equal ? "xy" : dx > 2 * dy ? "x" : dy > 2 * dx ? "y" : "xy";
    this.remember();
    this.pinch = { view: vi, a: [...a], b: [...b], axes, xr: [...v.x], yr: [...v.y], map: { ...v.map } };
    this.request();
  }

  /** The fingers moved: the panel's scales zoomed by how far apart they are now (on the
   * axes the pinch zooms), the data under their midpoint staying under it. */
  private movePinch(): void {
    const p = this.pinch;
    const spec = this.spec;
    const v = p && this.views[p.view];
    if (!p || !spec || !v) return;
    const [a, b] = [...this.touches.values()];
    const panel = spec.panels[v.panel];
    const ratio = (now: number, then: number): number => (then > 1 ? Math.min(50, Math.max(0.02, now / then)) : 1);
    const k =
      p.axes === "xy" ? ratio(Math.hypot(b[0] - a[0], b[1] - a[1]), Math.hypot(p.b[0] - p.a[0], p.b[1] - p.a[1])) : 1;
    const kx = p.axes === "x" ? ratio(Math.abs(b[0] - a[0]), Math.abs(p.b[0] - p.a[0])) : k;
    const ky = p.axes === "y" ? ratio(Math.abs(b[1] - a[1]), Math.abs(p.b[1] - p.a[1])) : k;
    // a range's ends where they were on screen, seen from the midpoint now
    const scaled = (r: Range, o: number, s: number, then: number, now: number, f: number): Range => {
      const at = (then - o) / s;
      return [at + (o + r[0] * s - now) / (s * f), at + (o + r[1] * s - now) / (s * f)];
    };
    const m = p.map;
    const xr = scaled(p.xr, m.ox, m.sx, (p.a[0] + p.b[0]) / 2, (a[0] + b[0]) / 2, kx);
    const yr = scaled(p.yr, m.oy, m.sy, (p.a[1] + p.b[1]) / 2, (a[1] + b[1]) / 2, ky);
    if (spec.equal) this.setEqual(v, xr, yr);
    else {
      this.setX(panel.xg, xr);
      if (!this.fitY) this.setY(panel.yg, yr);
    }
    this.request();
  }

  /** The line-end label under a point of the stage, if any. */
  private endAt(x: number, y: number): EndLabel | null {
    const h = this.panelTheme().fontSize / 2 + 1;
    return this.front_.ends.find((e) => x >= e.x - 2 && x <= e.x + e.w + 2 && Math.abs(y - e.y) <= h) ?? null;
  }

  private hover(x: number, y: number, mark: Hit | null = null): void {
    if (!this.spec || !this.scene) return;
    this.toolsAt(x, y);
    // a line's end label: as its legend entry, its marks shown in every panel
    const label = this.endAt(x, y);
    if (label || this.overEnd) {
      this.overEnd = !!label;
      this.front.style.cursor = label && label.legend !== null ? "pointer" : "";
      this.previewLegend(label && label.legend !== null ? { index: label.legend, levels: [label.series] } : null);
      if (label) {
        this.clearHover();
        return;
      }
    }
    const vi = this.viewAt(x, y);
    if (vi < 0) {
      this.pointerPanel = null;
      this.clearHover();
      return;
    }
    const spec = this.spec;
    const v = this.views[vi];
    const p = v.panel;
    this.pointerPanel = p;
    const ux = (x - v.map.ox) / v.map.sx;
    const uy = (y - v.map.oy) / v.map.sy;
    this.front_.crossX = spec.x.kind === "band" ? null : ux;
    this.front_.crossGroup = spec.panels[p].xg;
    this.front_.readout = { panel: p, x: spec.x.kind === "band" ? null : ux, y: spec.y.kind === "band" ? null : uy };
    this.front_.hoverPanel = p;
    const hit = mark ?? pick(this.scene, p, v.map, x, y, HOVER_RADIUS, this.skipped());
    // lines coloured by category: every series at the nearest x
    const across = this.seriesAt(p, v, ux, y, hit);
    if (across) {
      if (spec.x.kind !== "band") {
        this.front_.crossX = across.x;
        this.front_.readout.x = across.x;
      }
      this.front_.hovers = across.rows.map((r) => ({ x: v.map.ox + across.x * v.map.sx, y: r.py, r: r.r, color: r.color }));
      this.showSeriesTip(p, v, across, x, y);
      this.request();
      return;
    }
    if (!hit) {
      this.front_.hovers = [];
      this.hideTip();
      this.request();
      return;
    }
    const pt = hitPoint(hit, v.map, x, y, barsAlongY(spec));
    const hx = v.map.ox + pt.x * v.map.sx;
    const hy = v.map.oy + pt.y * v.map.sy;
    const color = colorOf(hit.layer, hit.instance);
    const r = hit.layer.radii ? hit.layer.radii[hit.instance] : hit.layer.halfWidth;
    this.front_.hovers = hit.layer.kind === 0 ? [] : [{ x: hx, y: hy, r: Math.max(3, r), color }];
    this.showTip(hit, p, pt, x, y, v);
    this.request();
  }

  private clearHover(): void {
    this.front_.crossX = null;
    this.front_.hovers = [];
    this.front_.hoverPanel = null;
    this.front_.readout = null;
    this.hideTip();
    this.request();
  }

  /** The lines coloured by category, at the x of the point nearest the pointer: each
   * series' value there (a step line's level from there), top to bottom; null when the
   * pointer is on another mark, off the lines' span, or a colour holds several lines
   * (`group=` within a colour: which one would be ambiguous). */
  private seriesAt(p: number, v: PanelView, ux: number, py: number, hit: Hit | null): Across | null {
    const spec = this.spec!;
    const layers = this.scene!.layers.filter((l) => l.spec.type === "line" && !l.spec.context && !l.spec.pin && l.codes && l.spec.color.legend !== null && l.spec.color.legend !== undefined);
    if (!layers.length || (hit && !layers.includes(hit.layer))) return null;
    let at = NaN;
    let gap = Infinity;
    let lo = Infinity;
    let hi = -Infinity;
    for (const l of layers) {
      const c = l.coords;
      for (let i = l.starts[p]; i < l.starts[p + 1]; i++) {
        for (const k of [0, 2]) {
          const u = c[i * 4 + k];
          if (!Number.isFinite(u)) continue;
          if (u < lo) lo = u;
          if (u > hi) hi = u;
          const d = Math.abs(u - ux);
          if (d < gap) {
            gap = d;
            at = u;
          }
        }
      }
    }
    const reach = HOVER_RADIUS / Math.abs(v.map.sx);
    if (!Number.isFinite(at) || ux < lo - reach || ux > hi + reach) return null;
    const tol = 1e-9 * Math.max(1, Math.abs(at), Math.abs(v.x[1] - v.x[0]));
    // per series (a layer's colour): its value at `at`, from the segment starting there, or
    // passing it, or ending there; two of one kind: two lines of one colour
    const found = new Map<string, { layer: LayerData; i: number; y: number; rank: number; count: number }>();
    for (const l of layers) {
      const c = l.coords;
      for (let i = l.starts[p]; i < l.starts[p + 1]; i++) {
        const ax = c[i * 4];
        const ay = c[i * 4 + 1];
        const bx = c[i * 4 + 2];
        const by = c[i * 4 + 3];
        if (!(Number.isFinite(ay) && Number.isFinite(by)) || this.hidden(l, i)) continue;
        let y: number;
        let rank: number;
        if (Math.abs(ax - at) <= tol) {
          if (Math.abs(bx - ax) <= tol && ay !== by) continue; // a step's riser
          y = ay;
          rank = 2;
        } else if (Math.min(ax, bx) < at && at < Math.max(ax, bx)) {
          y = ay + ((by - ay) * (at - ax)) / (bx - ax);
          rank = 1;
        } else if (Math.abs(bx - at) <= tol) {
          y = by;
          rank = 0;
        } else continue;
        const key = `${l.index}:${l.codes![i]}`;
        const had = found.get(key);
        if (!had || (rank > had.rank && !(had.rank > 0))) found.set(key, { layer: l, i, y, rank, count: 1 });
        else if (rank === had.rank || (rank > 0 && had.rank > 0)) had.count++;
      }
    }
    if (!found.size || [...found.values()].some((f) => f.count > 1)) return null;
    const named = new Set(layers.map((l) => l.spec.name)).size > 1;
    const rows = [...found.values()].map((f) => {
      const legend = spec.legends[f.layer.spec.color.legend!];
      const label = legend?.labels?.[f.layer.codes![f.i]] ?? "";
      return {
        label: named ? `${label} (${f.layer.spec.name})` : label,
        y: f.y,
        py: v.map.oy + f.y * v.map.sy,
        color: colorOf(f.layer, f.i),
        r: Math.max(3, f.layer.radii ? f.layer.radii[f.i] : f.layer.halfWidth),
      };
    });
    rows.sort((a, b) => a.py - b.py);
    let near = 0;
    rows.forEach((r, k) => {
      if (Math.abs(r.py - py) < Math.abs(rows[near].py - py)) near = k;
    });
    return { x: at, rows, near };
  }

  private showSeriesTip(p: number, v: PanelView, across: Across, px: number, py: number): void {
    const spec = this.spec!;
    const x = formatValue(spec.x.kind, across.x, spec.x.origin, v.x[1] - v.x[0], spec.x.levels, spec.x.format);
    const shown = across.rows.slice(0, SERIES_ROWS);
    const rows: TipRow[] = shown.map((r, k) => ({
      label: r.label,
      value: formatValue(spec.y.kind, r.y, spec.y.origin, v.y[1] - v.y[0], spec.y.levels, spec.y.format),
      color: r.color,
      strong: k === across.near,
    }));
    if (across.rows.length > shown.length) rows.push({ label: `${across.rows.length - shown.length} more`, value: "" });
    this.hoverKey = `series:${p}:${across.x}`;
    this.renderTip({ panel: spec.panels[p].keys.join(" · "), x: [spec.x.title, x], layer: "" }, rows);
    this.placeTip(px, py);
  }

  /** One mark's tooltip: its panel and position (x; bars along y: y) on the title line, then
   * its value with its colour's swatch, its colour column and the tooltip columns. */
  private showTip(hit: Hit, p: number, pt: HitPoint, px: number, py: number, v: PanelView): void {
    const spec = this.spec!;
    const layer = hit.layer;
    const along = barsAlongY(spec);
    // a bar's or a stacked area's own value: from its base
    const isBar = layer.spec.type === "bars" || layer.spec.type === "area";
    const hide = layer.spec.hide ?? [];
    const xText = pt.x0 === undefined ? formatValue(spec.x.kind, pt.x, spec.x.origin, v.x[1] - v.x[0], spec.x.levels, spec.x.format) : formatHeight(spec.x.kind, pt.x, pt.x0, spec.x.origin, v.x[1] - v.x[0], spec.x.format);
    const yText = !isBar ? formatValue(spec.y.kind, pt.y, spec.y.origin, v.y[1] - v.y[0], spec.y.levels, spec.y.format) : formatHeight(spec.y.kind, pt.y, pt.y0, spec.y.origin, v.y[1] - v.y[0], spec.y.format);
    const [posAxis, valAxis] = along ? (["y", "x"] as const) : (["x", "y"] as const);
    const text = { x: xText, y: yText };
    const head: TipHead = {
      panel: spec.panels[p].keys.join(" · "),
      x: hide.includes(posAxis) ? null : [spec[posAxis].title, text[posAxis]],
      layer: new Set(spec.layers.map((l) => l.name)).size > 1 ? layer.spec.name : "", // a box's parts: one
    };
    const rows: TipRow[] = [];
    const color = colorOf(layer, hit.instance);
    if (!hide.includes(valAxis)) rows.push({ label: spec[valAxis].title || valAxis, value: text[valAxis], color });
    const legend = layer.spec.color.legend;
    if (layer.codes && legend !== null) {
      const lg = spec.legends[legend];
      rows.push({ label: lg.title, value: lg.labels?.[layer.codes[hit.instance]] ?? "", color: rows.length ? undefined : color });
    }
    const key = `${layer.index}:${layer.spec.coords.id}:${hit.instance}`;
    const tips = layer.spec.tips;
    const extra = (pairs: string[][]): TipRow[] => pairs.map(([k, val]) => ({ label: k, value: val ?? "" }));
    if (tips && layer.tipRows) {
      // given with the spec: no need to ask Python
      const values = tips.values[layer.tipRows[hit.instance]] ?? [];
      this.renderTip(head, [...rows, ...extra(tips.names.map((n, k) => [n, values[k] ?? ""]))]);
      this.placeTip(px, py);
      this.hoverKey = key;
      return;
    }
    const own = layer.spec.color.tip;
    if (own && layer.values && !this.opts.tooltip) {
      // no Python to ask (a saved page): the colour's value, which the page has
      const v = layer.values[hit.instance];
      rows.push({ label: own.name, value: Number.isNaN(v) ? "" : own.format ? numberFormat(own.format)(v) : own.whole ? String(v) : sixDigits(v) });
    }
    this.renderTip(head, rows);
    this.placeTip(px, py);
    if (key === this.hoverKey) return;
    this.hoverKey = key;
    if (layer.spec.tooltip && this.opts.tooltip) {
      const req = ++this.tipRequest;
      this.opts
        .tooltip(layer.index, hit.instance, layer.spec.coords.id)
        .then((more) => {
          if (req !== this.tipRequest || this.hoverKey !== key) return;
          this.renderTip(head, [...rows, ...extra(more)]);
        })
        .catch(() => {});
    }
  }

  /** The tooltip: a title line (the panel · x and its value · the layer), then a row a
   * value, each a label and the value, a series' with its colour's swatch. */
  private renderTip(head: TipHead, rows: TipRow[]): void {
    this.tip.replaceChildren();
    const top = el("div", "atr-tip-head");
    if (head.panel) top.append(el("span", "atr-tip-panel", head.panel));
    if (head.x) {
      const [name, value] = head.x;
      const x = el("span", "atr-tip-x");
      x.dataset.name = name || "x";
      x.dataset.value = value;
      if (name) x.append(el("span", "atr-tip-key", name), " ");
      x.append(value);
      top.append(x);
    }
    if (head.layer) top.append(el("span", "atr-tip-layer", head.layer));
    if (top.childElementCount) this.tip.append(top);
    // a class: page styles for plain tables (a docs theme's, `table:not([class])`) leave it be
    const table = el("table", "atr-tip-table");
    for (const row of rows) {
      const tr = el("tr", row.strong ? "atr-tip-strong" : "");
      const th = el("th");
      if (row.color) {
        const swatch = el("span", "atr-tip-swatch");
        swatch.style.background = row.color;
        th.append(swatch);
      }
      th.append(row.label);
      tr.append(th, el("td", "", row.value));
      table.append(tr);
    }
    if (rows.length) this.tip.append(table);
    this.tip.style.display = "block";
  }

  private placeTip(px: number, py: number): void {
    const w = this.tip.offsetWidth;
    const h = this.tip.offsetHeight;
    const from = this.scroller.scrollLeft; // what is in view of a stage scrolled sideways
    const left = px + 14 + w > from + this.width ? px - 14 - w : px + 14;
    const top = Math.max(0, py - h - 10);
    this.tip.style.left = `${Math.max(from, left)}px`;
    this.tip.style.top = `${top}px`;
  }

  private hideTip(): void {
    this.tip.style.display = "none";
    this.hoverKey = "";
  }

  /** The tooltip shown, pinned where it is: it stays (its text can be selected and copied)
   * while the pointer moves on, until a click elsewhere, Esc, its ×, or the panels move. */
  private pin(): void {
    this.unpin(false);
    const t = this.tip.cloneNode(true) as HTMLDivElement;
    t.classList.add("atr-tip-pinned");
    const close = el("button", "atr-tip-close", "×");
    close.type = "button";
    close.title = "Unpin (Esc)";
    close.setAttribute("aria-label", "Unpin the tooltip");
    close.addEventListener("click", () => this.unpin());
    t.prepend(close);
    // the plot under it does not zoom, pan or brush from it
    for (const type of ["pointerdown", "pointermove", "pointerup", "dblclick", "wheel"]) t.addEventListener(type, (e) => e.stopPropagation());
    this.stage.append(t);
    this.pinned = t;
    this.pinnedAt = this.viewsKey();
    this.front_.pins = this.front_.hovers;
    this.front_.pinPanel = this.front_.hoverPanel;
    this.front_.hovers = [];
    this.hideTip();
    this.request();
  }

  private unpin(redraw = true): void {
    if (!this.pinned) return;
    this.pinned.remove();
    this.pinned = null;
    this.front_.pins = [];
    this.front_.pinPanel = null;
    if (redraw) this.request();
  }

  /** Where the panels are and what they show: a pinned tooltip holds while it is the same. */
  private viewsKey(): string {
    return this.views.map((v) => `${v.panel}:${v.x}:${v.y}:${v.rect.x},${v.rect.y},${v.rect.w},${v.rect.h}`).join("|");
  }


  /** The legend in `spare` (a wrap's empty cells) if it fits there, as a list or else in
   * rows; under the plot otherwise. True when it went in. */
  /** The legend's width as a column right of the plot: its widest group, its entries a
   * line each, at most RIGHT_MOST of the plot's width. */
  private legendWidth(width: number): number {
    const lg = this.legend;
    if (lg.parentElement !== this.stage) this.stage.append(lg);
    lg.classList.add("atr-inset");
    lg.classList.remove("atr-inset-rows");
    Object.assign(lg.style, { left: "0px", top: "0px", width: "max-content", height: "auto" });
    return Math.min(Math.floor(width * RIGHT_MOST), Math.ceil(lg.getBoundingClientRect().width));
  }

  private placeLegend(spare: Rect | null): boolean {
    const lg = this.legend;
    if (spare && this.ownLegends()) {
      if (lg.parentElement !== this.stage) this.stage.append(lg);
      lg.classList.add("atr-inset");
      Object.assign(lg.style, { left: `${spare.x}px`, top: `${spare.y}px`, width: `${spare.w}px`, height: `${spare.h}px` });
      for (const rows of [false, true]) {
        lg.classList.toggle("atr-inset-rows", rows);
        if (lg.scrollHeight <= lg.clientHeight + 1 && lg.scrollWidth <= lg.clientWidth + 1) return true;
      }
    }
    lg.classList.remove("atr-inset", "atr-inset-rows");
    Object.assign(lg.style, { left: "", top: "", width: "", height: "" });
    // under the plot, or (legend("top")) over it
    const before = this.spec?.legend_position === "top" ? this.frame : this.caption;
    if (lg.parentElement !== this.root || lg.nextSibling !== before) this.root.insertBefore(lg, before);
    lg.classList.toggle("atr-legend-top", before === this.frame);
    return false;
  }

  private renderLegend(legends: LegendSpec[]): void {
    // a category's entries select its marks, a stepped scale's bins and a gradient a range
    // of its values: when some layer can be chosen so
    const selectable = this.scene?.layers.some((l) => l.codes && !l.spec.context) ?? false;
    const ranged = this.scene?.layers.some((l) => l.values && !l.spec.context) ?? false;
    this.legendBox.render(
      legends,
      { selectable: () => selectable, ranged: () => ranged },
      {
        pick: (index, level, add) => {
          this.beforeClick = this.brush;
          this.pickLegend(index, level, add);
        },
        pickBin: (index, bin, add) => {
          this.beforeClick = this.brush;
          this.pickBin(index, bin, add);
        },
        isolate: (index, level) => {
          // the double-click's first click chose it: as before it
          if (this.brush !== this.beforeClick) this.setBrush(this.beforeClick, true);
          this.isolate(this.isolated?.index === index && this.isolated.level === level ? null : { index, level });
        },
        preview: (choice) => this.previewLegend(choice),
        range: (index, range) => {
          const b = this.brush;
          this.setBrush(withLegend(b, range ? { index, levels: [], range } : null), true);
        },
      },
      this.legendPosition() !== "none",
    );
    this.updateLegend();
    this.legendHub?.changed();
  }

  /** Where its legend goes: none when a figure shows it (setFigure). */
  private legendPosition(): NonNullable<TrellisSpec["legend_position"]> {
    return this.legendHub ? "none" : (this.spec?.legend_position ?? "auto");
  }

  /** How many legends it shows itself. */
  private ownLegends(): number {
    return this.spec && !this.legendHub ? shownLegends(this.spec) : 0;
  }

  /** The plot as its figure's legend sees it (figurelegend.ts). */
  private legendPlot(order: number): LegendPlot {
    return {
      order,
      legends: () => this.spec?.legends ?? [],
      shows: () => (this.spec?.legend_position ?? "auto") !== "none",
      selectable: () => this.scene?.layers.some((l) => l.codes && !l.spec.context) ?? false,
      ranged: () => this.scene?.layers.some((l) => l.values && !l.spec.context) ?? false,
      fontSize: () => (this.spec ? lookOf(this.spec).font_size : 12),
      choose: (legend) => {
        const b = this.brush;
        if (!legend && !b?.legend) return;
        this.setBrush(withLegend(b, legend ?? null), true);
      },
      isolate: (choice) => this.isolate(choice),
      preview: (choice) => this.previewLegend(choice),
    };
  }

  /** A click on legend entry `level` of legend `index`: select its colour (with `add`: add
   * it to those chosen, or take it away). A range brushed stays: both must hold. */
  private pickLegend(index: number, level: number, add: boolean): void {
    const b = this.brush;
    const current = b?.legend && !b.legend.range ? b.legend : null;
    const legend = toggleLegend(current, index, level, add);
    this.setBrush(withLegend(b, legend ?? null), true);
  }

  /** A click on a stepped scale's bin: select its range of values (again: none; with
   * `add`: the range widened to it). */
  private pickBin(index: number, bin: number, add: boolean): void {
    const lg = this.spec?.legends[index];
    if (!lg?.breaks) return;
    const b = this.brush;
    const have = b?.legend?.index === index ? (b.legend.range ?? null) : null;
    const range = toggleBin(have, lg, bin, add);
    const legend = range ? { index, levels: [], range } : null;
    this.setBrush(withLegend(b, legend), true);
  }

  /** Hovering a legend entry: its marks stand out in every panel, the others fade, until
   * the pointer leaves it (the selection is as it was). */
  private previewLegend(choice: LegendChoice | null): void {
    if (choice && this.isolated && (this.isolated.index !== choice.index || !choice.levels.includes(this.isolated.level))) choice = null;
    if (JSON.stringify(choice) === JSON.stringify(this.preview)) return;
    this.preview = choice;
    this.needSelect = true;
    this.request();
  }

  /** Show one legend entry's marks alone (null: all of them again), as a double-click on
   * it does: the others are hidden, not selected; Esc or a double-click again shows all. */
  private isolate(choice: { index: number; level: number } | null): void {
    this.isolated = choice;
    this.isolatedSets = [];
    this.preview = null;
    this.needSelect = true;
    this.updateLegend();
    this.request();
  }

  /** A layer's instances as drawn: with an entry shown alone, the others' transparent. */
  private shownSet(i: number): InstanceSet {
    const layer = this.scene!.layers[i];
    const iso = this.isolated;
    if (!iso || layer.spec.color.legend !== iso.index || !layer.codes) return layer.set;
    const had = this.isolatedSets[i];
    if (had && had.key === `${layer.set.key}:iso${iso.level}` && had.count === layer.set.count) return had;
    const colors = layer.set.colors.slice();
    for (let k = 0; k < layer.set.count; k++) if (layer.codes[k] !== iso.level) colors[k * 4 + 3] = 0;
    const set = { ...layer.set, key: `${layer.set.key}:iso${iso.level}`, version: ++selectionVersion, colors };
    this.isolatedSets[i] = set;
    return set;
  }

  /** Whether an instance is hidden: another entry is shown alone. */
  private hidden(layer: LayerData, i: number): boolean {
    const iso = this.isolated;
    return !!iso && layer.spec.color.legend === iso.index && !!layer.codes && layer.codes[i] !== iso.level;
  }

  /** The marks the pointer passes over: those hidden (undefined: none is). */
  private skipped(): ((layer: LayerData, i: number) => boolean) | undefined {
    return this.isolated ? (layer, i) => this.hidden(layer, i) : undefined;
  }

  /** The chosen legend entries stand out (legendbox.ts). */
  private updateLegend(): void {
    this.legendBox.update(this.brush?.legend ?? null, this.isolated);
    this.legendHub?.report(this.brush?.legend, this.isolated);
  }

  get rendererKind(): string | null {
    return this.renderer?.kind ?? null;
  }

  /** The opened panel's name, or null. */
  get focusName(): string | null {
    return this.spec && this.focused !== null ? panelName(this.spec, this.focused) : null;
  }

  // ---- exporting ---------------------------------------------------------------------------

  /** The size of an exported image (CSS px): the plot's, less nothing (the toolbar is left out,
   * its place stays). */
  private imageSize(): { width: number; height: number } {
    const r = this.root.getBoundingClientRect();
    const over = Math.max(0, this.stageWidth - this.width); // every panel, those scrolled out of view too
    return { width: Math.max(1, Math.round(r.width + over)), height: Math.max(1, Math.round(r.height)) };
  }

  /**
   * The plot as shown, painted on `ctx` in CSS pixels from its top left: the title, the
   * panels with their marks, axes, strips and the selection, and the legend. Not the
   * toolbar, tooltips, notices, or the crosshair and hovered mark.
   */
  paint(ctx: CanvasRenderingContext2D): void {
    if (!this.spec || !this.scene || !this.lay) return;
    // from the stage's left end, wherever it is scrolled to
    const scrolled = this.scroller.scrollLeft;
    this.scroller.scrollLeft = 0;
    const origin = this.root.getBoundingClientRect();
    // the title; an opened panel's name is in its strip (the header's way back is left out)
    for (const e of Array.from(this.heading.querySelectorAll(".atr-title"))) paintHtml(ctx, e, origin);
    paintHtml(ctx, this.subtitle, origin);
    const stage = this.stage.getBoundingClientRect();
    const views = this.panelViews();
    ctx.save();
    ctx.translate(stage.left - origin.left, stage.top - origin.top);
    ctx.beginPath();
    ctx.rect(0, 0, stage.width, stage.height);
    ctx.clip();
    drawBack(ctx, this.spec, views, this.panelTheme());
    const values = this.valuesOn(views, false, true);
    drawMarks(ctx, this.markDraws(views));
    const front: FrontState = { values, crossX: null, crossGroup: null, hovers: [], hoverPanel: null, pins: [], pinPanel: null, readout: null, box: null, ghosts: [], brushes: this.front_.brushes, lassos: this.front_.lassos, texts: this.scene.texts, ends: this.endsOf(views, ctx), ring: null };
    drawFront(ctx, this.spec, this.lay, views, this.panelTheme(), front);
    ctx.restore();
    if (this.ownLegends() && this.legendPosition() !== "none") paintHtml(ctx, this.legend, origin);
    paintHtml(ctx, this.caption, origin);
    paintHtml(ctx, this.leftOut, origin);
    paintHtml(ctx, this.comparedLine, origin);
    if (!this.empty.hidden) paintHtml(ctx, this.empty, origin);
    this.scroller.scrollLeft = scrolled;
  }

  /** The theme the panels are drawn in: the page's, in the layout's text size. */
  private panelTheme(): Theme {
    return { ...this.theme, fontSize: this.lay?.fontSize ?? this.theme.fontSize };
  }

  /** A PNG of the plot as shown, `most` pixels per CSS pixel (fewer for one too large). */
  async pngImage(most = PNG_SCALE): Promise<Blob> {
    return this.withNote(() => this.pngOf(most));
  }

  /** What `make` gives with the rows left out and the panel compared with said under the
   * plot: in an image, which has no header's chip to say it. The page doesn't show it: nothing is drawn in between. */
  private withNote<T>(make: () => T): T {
    const was = this.leftOut.hidden;
    this.leftOut.hidden = !this.spec?.left_out;
    const compared = this.comparedText();
    this.comparedLine.textContent = compared && `${compared}.`;
    this.comparedLine.hidden = !compared;
    try {
      return make();
    } finally {
      this.leftOut.hidden = was;
      this.comparedLine.hidden = true;
    }
  }

  private pngOf(most: number): Promise<Blob> {
    const { width, height } = this.imageSize();
    const scale = fitDpr(width, height, most, CANVAS_MOST);
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(width * scale);
    canvas.height = Math.round(height * scale);
    const ctx = canvas.getContext("2d")!;
    ctx.scale(scale, scale);
    ctx.fillStyle = this.theme.bg;
    ctx.fillRect(0, 0, width, height);
    this.paint(ctx);
    return new Promise((resolve, reject) => canvas.toBlob((b) => (b ? resolve(b) : reject(new Error("no image"))), "image/png"));
  }

  /** An SVG of the plot as shown: every mark, axis and label a vector element. */
  svgImage(): string {
    return this.withNote(() => this.svgOf());
  }

  private svgOf(): string {
    const { width, height } = this.imageSize();
    const svg = new SvgContext(width, height, pageMeasure());
    this.paint(svg.context);
    return svg.toString(this.theme.bg, { title: this.spec?.title, description: this.describe() });
  }

  /** Show or hide the Export menu (its toolbar button, e): what this page can do. */
  private toggleExport(show = this.exportMenu.hidden): void {
    this.exportMenu.hidden = !show;
    this.exportButton.setAttribute("aria-expanded", String(show));
    if (!show) return;
    this.toggleHelp(false);
    this.toggleSettings(false);
    this.hideTip();
    const actions: [string, string, ExportHow][] = [];
    if (canCopyImages()) actions.push(["Copy image", "a PNG, to paste into slides", "copy"]);
    if (canCopySvg()) actions.push(["Copy as vector", "an SVG, sharp at any size (and a PNG)", "copy-svg"]);
    actions.push(["Download PNG", "an image file", "png"], ["Download SVG", "a vector image (PowerPoint, Word, Inkscape)", "svg"]);
    if (this.opts.onSaveFile) {
      actions.push(["Save PNG next to the notebook", "a file where Python runs", "save-png"], ["Save SVG next to the notebook", "a vector file where Python runs", "save-svg"]);
    }
    this.exportMenu.replaceChildren(
      ...actions.map(([label, note, how]) => {
        const b = el("button", "atr-export-item");
        b.type = "button";
        b.setAttribute("role", "menuitem");
        b.dataset.export = how;
        b.append(el("span", "", label), el("span", "atr-export-note", note));
        b.addEventListener("click", (e) => {
          e.stopPropagation();
          this.toggleExport(false);
          this.exportImage(how).catch(() => {}); // the plot says what went wrong
        });
        return b;
      }),
    );
    (this.exportMenu.firstElementChild as HTMLElement | null)?.focus();
  }

  // ---- settings -------------------------------------------------------------------------

  /** Show or hide the settings panel (its toolbar button). */
  private toggleSettings(show = this.settingsPanel.hidden): void {
    this.settingsPanel.hidden = !show;
    this.settingsButton.setAttribute("aria-expanded", String(show));
    if (!show) return;
    this.toggleHelp(false);
    this.toggleExport(false);
    this.hideTip();
    this.fillSettings();
    (this.settingsPanel.querySelector("select, button") as HTMLElement | null)?.focus();
  }

  /** The panel's controls, from the spec's settings: a change goes to Python, which draws
   * the plot again (or says why it can't). A saved page: "Copy as Python" alone. */
  private fillSettings(): void {
    const spec = this.spec;
    const sections = this.opts.onSettings ? (spec?.settings ?? []) : [];
    const focused = (document.activeElement as HTMLElement | null)?.dataset?.setting;
    const parts: HTMLElement[] = [];
    for (const section of sections) {
      const box = el("div", "atr-settings-section");
      box.append(el("div", "atr-settings-title", section.title));
      for (const s of section.settings) {
        const row = el("label", "atr-settings-row");
        const name = el("span", "atr-settings-label", s.label);
        row.append(name);
        if (s.kind === "stepper") {
          const value = Number(s.shown ?? s.value ?? 1);
          const down = el("button", "atr-step", "−");
          const shown = el("span", "atr-step-value", String(value));
          const up = el("button", "atr-step", "+");
          down.type = up.type = "button";
          down.dataset.setting = `${s.name}-`;
          up.dataset.setting = `${s.name}+`;
          down.setAttribute("aria-label", `Fewer ${s.label.toLowerCase()}`);
          up.setAttribute("aria-label", `More ${s.label.toLowerCase()}`);
          down.disabled = this.settingsBusy || value <= (s.min ?? 1);
          up.disabled = this.settingsBusy || value >= (s.max ?? Infinity);
          down.addEventListener("click", () => this.changeSetting(s.name, value - 1));
          up.addEventListener("click", () => this.changeSetting(s.name, value + 1));
          const stepper = el("span", "atr-stepper");
          stepper.append(down, shown, up);
          row.append(stepper);
        } else {
          const select = el("select", "atr-select");
          select.dataset.setting = s.name;
          const options = s.options ?? [];
          const current = JSON.stringify(s.value ?? null);
          options.forEach(([value, label], i) => {
            const o = el("option", "", label);
            o.value = String(i);
            o.selected = JSON.stringify(value ?? null) === current;
            select.append(o);
          });
          select.disabled = this.settingsBusy;
          select.addEventListener("change", () => this.changeSetting(s.name, options[Number(select.value)]?.[0] ?? null));
          row.append(select);
        }
        box.append(row);
      }
      parts.push(box);
    }
    if (!this.opts.onSettings && spec?.settings) parts.push(el("div", "atr-settings-note", "In a notebook, this panel changes the layout, scales, colour and order. Here, copy the plot's Python."));
    const code = this.opts.code?.() ?? null;
    if (code) {
      const actions = el("div", "atr-settings-actions");
      const copy = el("button", "atr-settings-copy", "Copy as Python");
      copy.type = "button";
      copy.dataset.setting = "copy";
      copy.addEventListener("click", () => {
        copyText(code).then(
          () => this.notify("Copied the plot's Python"),
          () => this.notify("Could not copy: select the code below", 2400),
        );
      });
      const text = el("pre", "atr-code", code);
      text.tabIndex = 0;
      text.setAttribute("aria-label", "The plot's Python");
      actions.append(copy);
      parts.push(actions, text);
    }
    this.settingsPanel.replaceChildren(...parts);
    if (focused) (this.settingsPanel.querySelector(`[data-setting="${focused}"]`) as HTMLElement | null)?.focus();
  }

  /** A setting changed: Python draws the plot again; the panel waits for it. */
  private changeSetting(name: string, value: unknown): void {
    const send = this.opts.onSettings;
    if (!send || this.settingsBusy) return;
    this.settingsBusy = true;
    this.settingsPanel.setAttribute("aria-busy", "true");
    this.fillSettings();
    send({ [name]: value })
      .catch((err: unknown) => this.notify(`Can't: ${err instanceof Error ? err.message : String(err)}`, 4000))
      .finally(() => {
        this.settingsBusy = false;
        this.settingsPanel.removeAttribute("aria-busy");
        if (!this.settingsPanel.hidden) this.fillSettings();
      });
  }

  /** Export the plot as shown: to the clipboard, a download, or a file Python saves. */
  exportImage(how: ExportHow): Promise<string> {
    const name = (ext: string): string => fileName(this.spec?.title ?? "", this.focusName, ext);
    // made on demand, once: each is a promise, so a copy claims the clipboard in the click
    let svgText: Promise<string> | null = null;
    let pngBlob: Promise<Blob> | null = null;
    const svg = (): Promise<string> => (svgText ??= Promise.resolve().then(() => this.svgImage()));
    const png = (): Promise<Blob> => (pngBlob ??= this.pngImage());
    const svgBlob = (): Promise<Blob> => svg().then((t) => new Blob([t], { type: "image/svg+xml" }));
    const save = this.opts.onSaveFile;
    // the file's name (Python answers its whole path; logged, for finding it)
    const saved = (path: string): string => {
      console.info(`[anytrellis] saved ${path}`);
      return `Saved ${path.split(/[\\/]/).pop()} next to the notebook`;
    };
    let done: Promise<string>;
    if ((how === "png" || how === "svg") && !canDownload()) done = Promise.reject(new Error(NO_DOWNLOADS));
    else if (how === "copy") done = copyPng(png()).then(() => "Copied: paste it into your slides");
    else if (how === "copy-svg") done = copySvg(svg(), png()).then(() => svgBlob().then((b) => svgMessage("Copied", b.size)));
    else if (how === "png") done = png().then((b) => (download(b, name("png")), `Downloaded ${name("png")}`));
    else if (how === "svg") done = svgBlob().then((b) => (download(b, name("svg")), svgMessage(`Downloaded ${name("svg")}`, b.size)));
    else if (!save) done = Promise.reject(new Error("no Python to save the file"));
    else if (how === "save-png") done = png().then((b) => save(name("png"), b)).then(saved);
    else done = svgBlob().then((b) => save(name("svg"), b)).then(saved);
    this.notify("Making the image…");
    return done.then(
      (message) => {
        this.notify(message, 3000);
        return message;
      },
      (err) => {
        console.warn("[anytrellis] export failed:", err);
        const copying = how === "copy" || how === "copy-svg";
        const why = err instanceof Error ? err.message : String(err);
        this.notify(copying ? "Copying is not allowed here: download the image instead" : why === NO_DOWNLOADS ? why : `Export failed: ${why}`, 4000);
        throw err;
      },
    );
  }

  destroy(): void {
    this.destroyed = true;
    this.figure?.leave();
    this.figure = null;
    this.legendHub?.leave();
    this.legendHub = null;
    this.zooms.x?.leave();
    this.zooms.y?.leave();
    this.zooms = { x: null, y: null };
    this.abort.abort();
    clearTimeout(this.noticeTimer);
    clearTimeout(this.viewTimer);
    clearTimeout(this.pagingTimer);
    if (this.isFullscreen()) document.exitFullscreen().catch(() => {});
    this.resizeObserver.disconnect();
    this.themeObserver.disconnect();
    clearTimeout(this.valuesTimer);
    this.renderer?.destroy();
    this.root.remove();
  }
}

function zoom(range: Range, at: number, factor: number): Range {
  return [at - (at - range[0]) * factor, at + (range[1] - at) * factor];
}

/** `range` re-centred: as wide as `like`, about its own centre. */
function sliceOf(range: Range, like: Range): Range {
  const mid = (range[0] + range[1]) / 2;
  const half = (like[1] - like[0]) / 2;
  return [mid - half, mid + half];
}

/** Size a canvas; true if its pixels changed size (which clears it). */
function sizeCanvas(c: HTMLCanvasElement, w: number, h: number, dpr: number): boolean {
  const pw = Math.max(1, Math.round(w * dpr));
  const ph = Math.max(1, Math.round(h * dpr));
  const resized = c.width !== pw || c.height !== ph;
  if (c.width !== pw) c.width = pw;
  if (c.height !== ph) c.height = ph;
  c.style.width = `${w}px`;
  c.style.height = `${h}px`;
  return resized;
}

function button(icon: string, tip: string, onClick: () => void): HTMLButtonElement {
  const b = el("button", "atr-button");
  b.type = "button";
  b.innerHTML = icon;
  b.title = tip;
  b.setAttribute("aria-label", tip.replace(/ \(.*\)$/, ""));
  b.addEventListener("click", (e) => {
    e.stopPropagation();
    onClick();
  });
  return b;
}

function el<K extends keyof HTMLElementTagNameMap>(tag: K, cls = "", text?: string): HTMLElementTagNameMap[K] {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
}


/** How many legends the plot shows (not those whose levels label the lines' ends). */
function shownLegends(spec: TrellisSpec): number {
  return spec.legends.filter((lg) => !lg.direct).length;
}

/** Text to the clipboard: the async API, else a selected text area (older browsers, frames
 * without the permission). */
function copyText(text: string): Promise<void> {
  if (navigator.clipboard?.writeText) return navigator.clipboard.writeText(text).catch(() => copyByCommand(text));
  return copyByCommand(text);
}

function copyByCommand(text: string): Promise<void> {
  const area = document.createElement("textarea");
  area.value = text;
  area.style.position = "fixed";
  area.style.opacity = "0";
  document.body.append(area);
  area.select();
  const ok = document.execCommand("copy");
  area.remove();
  return ok ? Promise.resolve() : Promise.reject(new Error("no clipboard"));
}
