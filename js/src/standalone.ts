// Standalone plots (Trellis.save_html / to_html): the data embedded in the page, so they
// work without a kernel. Any number per page: <div class="anytrellis-embed"> with
// {spec, buffers (id → base64, compressed: unpack), renderer} as JSON in its data-plot attribute. Plots
// saved linked (Link.save_html) carry their marks' keys and are linked here (savedlink.ts).

import type { FigurePlace } from "./core/align";
import type { Reference } from "./core/compared";
import { FigureLegend } from "./core/figurelegend";
import { LinkGroup, type SavedLink, readLink } from "./core/savedlink";
import type { Brush } from "./core/selection";
import { embeddedSource } from "./core/transport";
import type { Paging, RendererPreference, SavedView, TableView, TrellisSpec, Zoom } from "./core/types";
import { SPEC_OLDEST, SPEC_VERSION, later } from "./core/versions";
import { TrellisView } from "./core/view";

interface Payload {
  spec: TrellisSpec;
  buffers: Record<string, string>;
  renderer: RendererPreference;
  /** The panel opened in Python (Trellis.open), or null. */
  focus?: string | null;
  /** What the panels are compared with (Trellis.compare), or null. */
  compare?: Reference | null;
  selection?: Brush | null;
  /** Selections in several panels combined (Trellis(combine="all")), or null. */
  combine?: "all" | null;
  /** The page, sort and filters of a paged wrap. */
  paging?: Paging | null;
  /** The Python that made the plot as saved (Trellis.code), or null: controls=False. */
  code?: string | null;
  /** Its marks' keys in a link saved with it (Link.save_html), or null. */
  link?: SavedLink | null;
  /** The views kept (Trellis.save_view): the Views menu's, and #view=<name>'s. */
  views?: Record<string, SavedView> | null;
  /** The zoom it opens with (a view shown in Python), or null: as the plot starts. */
  zoom?: Zoom | null;
  /** The table view's data (Trellis._table_view). */
  table?: TableView | null;
  /** Its place in a figure that lines up its plots (Concat._cell), or null. */
  figure?: FigurePlace | null;
}

/** The view a link to the page names: #view=<name>. */
function viewInHash(): string | null {
  return new URLSearchParams(location.hash.slice(1)).get("view");
}

/** The page's links, by group. */
const groups = new Map<string, LinkGroup>();

declare global {
  interface Window {
    /** The views of the page's plots (tests and debugging). */
    anytrellisViews?: TrellisView[];
    /** The anytrellis this code came from (save_bundle writes it), if known. */
    anytrellisVersion?: string;
    /** This code runs: a page that loads it twice runs it once. */
    anytrellisLoaded?: boolean;
  }
}

/** What is drawn now, by its element, and how to take it away. */
const drawn = new Map<HTMLElement, () => void>();
/** Plots that wait to come near the screen. */
const waiting = new Set<HTMLElement>();

let warned = false;

/** An old copy of this code may leave out what newer plots have: said once. */
function checkVersion(spec: TrellisSpec): void {
  const ours = window.anytrellisVersion;
  const version = spec.version as number;
  if (!(version >= SPEC_OLDEST && version <= SPEC_VERSION)) {
    throw new Error(`the page's standalone.js can't read its data (anytrellis ${spec.package_version ?? "?"}); write it again with anytrellis.save_bundle()`);
  }
  if (!warned && ours && spec.package_version && later(spec.package_version, ours)) {
    warned = true;
    console.warn(`[anytrellis] plots made by anytrellis ${spec.package_version} are drawn by the page's older standalone.js (${ours}); write it again with anytrellis.save_bundle()`);
  }
}

async function start(host: HTMLElement): Promise<void> {
  // (up to 0.12: in a script)
  const data = host.dataset.plot ?? host.querySelector("script[type='application/json']")?.textContent;
  if (!data || host.dataset.state) return;
  host.dataset.state = "loading";
  try {
    const payload = JSON.parse(data) as Payload;
    checkVersion(payload.spec);
    // ?renderer=webgl2 (etc.) in the page's URL forces a backend: tests and comparisons
    const forced = new URLSearchParams(location.search).get("renderer") as RendererPreference | null;
    const renderer = forced ?? payload.renderer ?? "auto";
    const code = payload.code ?? null;
    const link = payload.link ?? null;
    let group: LinkGroup | undefined;
    if (link) {
      group = groups.get(link.group);
      if (!group) groups.set(link.group, (group = new LinkGroup(link.size, link.combine ?? null, link.noun)));
    }
    // a link's other plots follow a brush as it moves: once a frame
    let pending = false;
    const changed = (): void => {
      if (pending) return;
      pending = true;
      requestAnimationFrame(() => {
        pending = false;
        group?.changed(view);
      });
    };
    const view = new TrellisView(host, {
      source: embeddedSource(payload.buffers),
      renderer,
      code: () => code,
      table: payload.table ? async () => payload.table ?? null : undefined,
      onSelect: group ? changed : undefined,
      onBrushing: group ? changed : undefined,
      onClear: group ? () => group!.clear() : undefined,
      onCombine: group ? (combine) => group!.setCombine(combine) : undefined,
    });
    (window.anytrellisViews ??= []).push(view);
    const gone = (): void => {
      if (group && !group.remove(view) && groups.get(link!.group) === group) groups.delete(link!.group);
      view.destroy();
      window.anytrellisViews = window.anytrellisViews?.filter((v) => v !== view);
    };
    drawn.set(host, gone);
    if (payload.focus) view.setFocusName(payload.focus);
    if (payload.compare) view.setCompare(payload.compare);
    view.setCombine(payload.combine ?? null);
    if (payload.selection) view.setSelection(payload.selection);
    if (payload.paging) view.setPaging(payload.paging);
    if (payload.views) view.setViews(payload.views);
    if (payload.zoom) view.setZoom(payload.zoom);
    if (payload.figure) view.setFigure(payload.figure);
    await view.setSpec(payload.spec);
    const keys = link ? await readLink(link) : null;
    if (drawn.get(host) !== gone) return; // taken off the page meanwhile
    const named = viewInHash();
    if (named) view.showView(named);
    if (group && keys) {
      group.add(view, keys);
      if (payload.selection) group.changed(view); // a selection saved: it leads
    }
    // two frames: the first draw happens on the next animation frame
    await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
    if (drawn.get(host) !== gone) return;
    host.dataset.state = "ready";
    host.dataset.renderer = view.rendererKind ?? "none";
  } catch (err) {
    host.dataset.state = "error";
    console.error("[anytrellis]", err);
    const note = document.createElement("span");
    note.textContent = `anytrellis could not draw this plot: ${err instanceof Error ? err.message : String(err)}`;
    host.append(note);
    drawn.get(host)?.();
    drawn.set(host, () => note.remove());
  }
}

// A plot starts when it comes near the screen: each holds a GPU context, and browsers keep
// only so many (Chrome 16 WebGL contexts, fewer on phones; past that the oldest are lost),
// so a page of many plots (the documentation) starts only those read. One in view, or in a
// browser without IntersectionObserver, starts at once.
const NEAR = "600px";

const near =
  typeof IntersectionObserver === "undefined"
    ? null
    : new IntersectionObserver(
        (entries) => {
          for (const e of entries) {
            if (!e.isIntersecting) continue;
            // a link's plots start together (a selection saved in one shows in the others), and
            // a figure's (lined up with each other)
            const link = e.target.closest(".anytrellis-link, .anytrellis-concat");
            const group = link ? [...link.querySelectorAll<HTMLElement>(".anytrellis-embed")] : [e.target as HTMLElement];
            for (const h of group) {
              near!.unobserve(h);
              waiting.delete(h);
              void start(h);
            }
          }
        },
        { rootMargin: NEAR },
      );

/** The plots on the page as it is now: those new to it start (near the screen), and those
 * taken off it let go of what they hold. One put back later starts afresh. */
function update(): void {
  for (const [host, gone] of drawn) {
    if (host.isConnected) continue;
    drawn.delete(host);
    gone();
    delete host.dataset.state;
    delete host.dataset.renderer;
  }
  for (const host of waiting) {
    if (host.isConnected) continue;
    waiting.delete(host);
    near?.unobserve(host);
  }
  // a figure's legend, collected from its plots: it fills in as they start
  for (const host of document.querySelectorAll<HTMLElement>(".anytrellis-figure-legend")) {
    if (host.dataset.legend && !host.dataset.state) {
      host.dataset.state = "ready";
      const legend = new FigureLegend(host, host.dataset.legend);
      drawn.set(host, () => legend.destroy());
    }
  }
  for (const host of document.querySelectorAll<HTMLElement>(".anytrellis-embed")) {
    if (host.dataset.state || waiting.has(host)) continue;
    if (!near) {
      void start(host);
      continue;
    }
    waiting.add(host);
    near.observe(host);
  }
}

// Pages change after they load: a documentation site swaps its pages in place (Material's
// instant navigation), a web app shows a plot when asked. Changes inside a plot are its own.
function watch(): void {
  let pending = false;
  new MutationObserver((changes) => {
    if (pending || changes.every((c) => (c.target as Element).closest?.(".atr-root"))) return;
    pending = true;
    setTimeout(() => {
      pending = false;
      update();
    }, 0);
  }).observe(document, { childList: true, subtree: true });
}

// a link to another view of the page (#view=<name>): each plot that has it shows it
function main(): void {
  window.addEventListener("hashchange", () => {
    const named = viewInHash();
    if (named) window.anytrellisViews?.forEach((v) => v.showView(named));
  });
  const begin = (): void => {
    update();
    watch();
  };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", begin);
  else begin();
}

if (!window.anytrellisLoaded) {
  window.anytrellisLoaded = true;
  main();
}
