// Plots linked in a saved page (Link.save_html), with no Python to relay the selection.
// Each mark carries the keys of its rows (linking.py: saved_links): a plain mark its row's
// (a line's piece also its end's), a summary's mark the keys of the rows it stands for. A
// selection in one plot chooses the keys of its selected marks' rows; the others highlight
// the marks whose rows have a key chosen, a histogram's bar filled to the share of its rows
// chosen: what Python's link would send them (linking.py: highlight_message).

import type { Highlight } from "./selection";
import { unpack } from "./transport";

/** A plot's link in a saved page, as Python writes it: per spec layer, uint32 as text (unpack). */
export interface SavedLink {
  group: string;
  /** Keys are below this. */
  size: number;
  layers: (SavedLinkLayer | null)[];
  /** Selections are combined (LinkState), and what they are counted in; none: written by 0.13. */
  combine?: "all" | null;
  noun?: string;
}

export interface SavedLinkLayer {
  keys?: string;
  ends?: string | null;
  starts?: string;
  members?: string;
  share?: boolean;
}

/** A layer's keys, read. */
export interface LinkKeys {
  /** A plain mark's row's key, and a line piece's end's. */
  keys?: Uint32Array;
  ends?: Uint32Array | null;
  /** A summary's mark: the keys of its rows, members[starts[i]..starts[i + 1]]. */
  starts?: Uint32Array;
  members?: Uint32Array;
  /** A histogram's bar: filled to the share of its rows chosen. */
  share?: boolean;
}

const uint32 = async (text: string): Promise<Uint32Array> => new Uint32Array(await unpack(text));

export function readLink(link: SavedLink): Promise<(LinkKeys | null)[]> {
  return Promise.all(
    link.layers.map(async (l) => {
      if (!l) return null;
      if (l.members !== undefined && l.starts !== undefined) return { starts: await uint32(l.starts), members: await uint32(l.members), share: !!l.share };
      if (l.keys !== undefined) return { keys: await uint32(l.keys), ends: l.ends ? await uint32(l.ends) : null };
      return null;
    }),
  );
}

/** The keys a selection chooses: those of the rows of its selected marks (`masks`: per spec
 * layer, 1 where a mark is selected), as a set of `size` flags. */
export function chosenKeys(layers: (LinkKeys | null)[], masks: (Uint8Array | null)[], size: number): Uint8Array {
  const chosen = new Uint8Array(size);
  layers.forEach((l, li) => {
    const m = masks[li];
    if (!l || !m) return;
    for (let i = 0; i < m.length; i++) {
      if (!m[i]) continue;
      if (l.keys) {
        chosen[l.keys[i]] = 1;
        if (l.ends) chosen[l.ends[i]] = 1;
      } else if (l.starts && l.members) {
        for (let j = l.starts[i]; j < l.starts[i + 1]; j++) chosen[l.members[j]] = 1;
      }
    }
  });
  return chosen;
}

/** What the keys chosen highlight in a plot: per spec layer, its marks with a row chosen
 * (a histogram's bars: the share of their rows chosen); null: a layer not linked. */
export function linkHighlight(layers: (LinkKeys | null)[], chosen: Uint8Array): Highlight {
  return {
    layers: layers.map((l) => {
      if (!l) return null;
      if (l.keys) {
        const mask = new Uint8Array(l.keys.length);
        for (let i = 0; i < mask.length; i++) mask[i] = chosen[l.keys[i]] || (l.ends ? chosen[l.ends[i]] : 0) ? 1 : 0;
        return { mask };
      }
      const starts = l.starts!;
      const members = l.members!;
      const n = starts.length - 1;
      const fraction = new Float32Array(n);
      const mask = new Uint8Array(n);
      for (let i = 0; i < n; i++) {
        let hit = 0;
        for (let j = starts[i]; j < starts[i + 1]; j++) hit += chosen[members[j]];
        const size = starts[i + 1] - starts[i];
        fraction[i] = size ? hit / size : 0;
        mask[i] = hit ? 1 : 0;
      }
      return l.share ? { fraction } : { mask };
    }),
  };
}

/** What a linked plot's header says of its link (linking.py: Link._state). */
export interface LinkState {
  /** "all": each plot keeps its selection, and what is in all of them is highlighted; null: a
   * new selection replaces the last. */
  combine: "all" | null;
  /** The selections made, and those of them in other plots than this one. */
  selections: number;
  others: number;
  /** Of selections in several plots: how many are in all, of what ("rows", "values of country"). */
  count?: number;
  noun: string;
}

/** What is in several selections, in words: "59 rows in both selections". */
export function combinedText(link: Pick<LinkState, "selections" | "count" | "noun">): string {
  const n = link.count ?? 0;
  const noun = n === 1 ? link.noun.replace(/^(row|value)s/, "$1") : link.noun;
  return `${n.toLocaleString()} ${noun} in ${link.selections === 2 ? "both" : `all ${link.selections}`} selections`;
}

export interface LinkedView {
  /** Its own selection's marks per spec layer, or null: nothing of its own selected. */
  ownSelection(): (Uint8Array | null)[] | null;
  /** How many selections it has (one per panel, when it combines them). */
  selections(): number;
  setSelection(brush: null): void;
  setHighlight(h: Highlight | null): void;
  setLinked(state: LinkState | null): void;
}

/** The plots of one link on a page, as Python's Link: each highlights what the others select
 * (the keys in all their selections), narrowed by its own brush. Unless they are combined, a
 * new selection takes the others away. A plot that starts later (near the screen) is
 * highlighted too. */
export class LinkGroup {
  private readonly members = new Map<LinkedView, (LinkKeys | null)[]>();
  /** The keys each plot's own selection chooses, the one made last at the end. */
  private readonly chosen = new Map<LinkedView, Uint8Array>();

  constructor(
    private readonly size: number,
    private combine: "all" | null = null,
    private readonly noun = "rows",
  ) {}

  add(view: LinkedView, layers: (LinkKeys | null)[]): void {
    this.members.set(view, layers);
    this.show(view);
    this.tell();
  }

  /** A plot taken off the page: what it chose goes with it. Returns whether any is left. */
  remove(view: LinkedView): boolean {
    this.members.delete(view);
    if (this.chosen.delete(view)) this.relay();
    return this.members.size > 0;
  }

  /** `view`'s own selection changed (a brush, a lasso, a click, a legend entry). */
  changed(view: LinkedView): void {
    const layers = this.members.get(view);
    if (!layers) return;
    const masks = view.ownSelection();
    const had = this.chosen.delete(view);
    if (masks) {
      this.chosen.set(view, chosenKeys(layers, masks, this.size));
      if (!this.combine) this.keepOnly(view);
    } else if (!had) return;
    this.relay();
  }

  /** Nothing selected in any plot of the link. */
  clear(): void {
    this.keepOnly(null);
    this.relay();
  }

  /** Combine the selections, or let the one made last replace the others. */
  setCombine(combine: "all" | null): void {
    this.combine = combine;
    if (!combine && this.chosen.size > 1) this.keepOnly([...this.chosen.keys()].at(-1)!);
    this.relay();
  }

  private keepOnly(view: LinkedView | null): void {
    for (const other of this.members.keys()) {
      if (other === view) continue;
      this.chosen.delete(other);
      other.setSelection(null);
    }
  }

  /** The keys in all selections (but `except`'s), or null: there is none. */
  private inAll(except: LinkedView | null): Uint8Array | null {
    let all: Uint8Array | null = null;
    for (const [view, chosen] of this.chosen) {
      if (view === except) continue;
      if (!all) all = chosen.slice();
      else for (let k = 0; k < all.length; k++) all[k] &= chosen[k];
    }
    return all;
  }

  private show(view: LinkedView): void {
    const others = this.inAll(view);
    view.setHighlight(others ? linkHighlight(this.members.get(view)!, others) : null);
  }

  private relay(): void {
    for (const view of this.members.keys()) this.show(view);
    this.tell();
  }

  private tell(): void {
    const made = new Map([...this.chosen.keys()].map((view) => [view, view.selections()]));
    const selections = [...made.values()].reduce((a, b) => a + b, 0);
    const count = made.size > 1 ? this.inAll(null)!.reduce((a, b) => a + b, 0) : undefined;
    for (const view of this.members.keys()) view.setLinked({ combine: this.combine, selections, others: selections - (made.get(view) ?? 0), count, noun: this.noun });
  }
}
