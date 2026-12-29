// Canvas 2D backend: the same draws without a GPU. Runs of instances of one colour are
// filled or stroked as one path.

import { shapePath } from "../channels";
import type { RendererKind } from "../types";
import { CANVAS_MOST, type Draw, type Frame, KIND_CAPSULE, KIND_POINT, KIND_RECT, KIND_TRAP, type Renderer, fitDpr } from "./renderer";

export class Canvas2DRenderer implements Renderer {
  readonly kind: RendererKind = "canvas2d";
  readonly description = "Canvas 2D";
  onFailure: ((reason: string) => void) | null = null;
  private readonly ctx: CanvasRenderingContext2D;
  private dpr = 1;

  static create(canvas: HTMLCanvasElement): Canvas2DRenderer | null {
    const ctx = canvas.getContext("2d");
    return ctx ? new Canvas2DRenderer(canvas, ctx) : null;
  }

  private constructor(
    readonly canvas: HTMLCanvasElement,
    ctx: CanvasRenderingContext2D,
  ) {
    this.ctx = ctx;
  }

  resize(cssWidth: number, cssHeight: number, screen: number): void {
    const dpr = fitDpr(cssWidth, cssHeight, screen, CANVAS_MOST);
    this.dpr = dpr;
    const w = Math.max(1, Math.round(cssWidth * dpr));
    const h = Math.max(1, Math.round(cssHeight * dpr));
    if (this.canvas.width !== w) this.canvas.width = w;
    if (this.canvas.height !== h) this.canvas.height = h;
  }

  render(frame: Frame): void {
    const ctx = this.ctx;
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, this.canvas.width, this.canvas.height);
    ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
    drawMarks(ctx, frame.draws);
  }

  retain(): void {}

  destroy(): void {}
}

/** The marks of `draws`, in CSS pixels, on any 2D context: this renderer's canvas, or an
 * exported image's (a PNG's canvas, or the SVG recorder of ../export). */
export function drawMarks(ctx: CanvasRenderingContext2D, draws: Draw[]): void {
  for (const d of draws) {
    if (d.count <= 0) continue;
    ctx.save();
    ctx.beginPath();
    ctx.rect(d.clip.x, d.clip.y, d.clip.w, d.clip.h);
    ctx.clip();
    ctx.globalAlpha = d.opacity;
    ctx.lineCap = "round";
    ctx.lineWidth = Math.max(0.5, d.halfWidth * 2);
    const { coords, colors, base } = d.set;
    // device pixels a CSS pixel: rects snap to them, so tiles edge to edge show no seams
    const s = typeof ctx.getTransform === "function" ? Math.abs(ctx.getTransform().a) || 1 : 1;
    const snap = (v: number): number => Math.round(v * s) / s;
    let style = -1;
    let lineWidth = Math.max(0.5, d.halfWidth * 2);
    let open = false;
    const flush = (): void => {
      if (!open) return;
      if (d.kind === KIND_RECT || d.kind === KIND_TRAP || d.kind === KIND_POINT) ctx.fill();
      else ctx.stroke();
      open = false;
    };
    for (let i = d.start; i < d.start + d.count; i++) {
      const rgba = (colors[i * 4] << 24) | (colors[i * 4 + 1] << 16) | (colors[i * 4 + 2] << 8) | colors[i * 4 + 3];
      // a width column's segment: its own width (a share of the layer's; 0: none given)
      const width = d.kind === KIND_CAPSULE && base && base[i * 2 + 1] > 0 ? Math.max(0.5, d.halfWidth * 2 * base[i * 2 + 1]) : Math.max(0.5, d.halfWidth * 2);
      if (rgba !== style || width !== lineWidth) {
        flush();
        style = rgba;
        lineWidth = width;
        ctx.lineWidth = width;
        const css = `rgba(${colors[i * 4]},${colors[i * 4 + 1]},${colors[i * 4 + 2]},${colors[i * 4 + 3] / 255})`;
        ctx.fillStyle = css;
        ctx.strokeStyle = css;
        ctx.beginPath();
        open = true;
      }
      const ax = d.ox + coords[i * 4] * d.sx;
      const ay = d.oy + coords[i * 4 + 1] * d.sy;
      const bx = d.ox + coords[i * 4 + 2] * d.sx;
      const by = d.oy + coords[i * 4 + 3] * d.sy;
      if (!Number.isFinite(ax + ay + bx + by)) continue;
      if (d.kind === KIND_POINT && base) {
        // a shape (channels.ts), its size a share of the layer's
        const r = d.halfWidth * base[i * 2 + 1];
        if (r > 0) shapePath(ctx, Math.round(base[i * 2]), ax, ay, r);
      } else if (d.kind === KIND_TRAP && base) {
        const ba = d.oy + base[i * 2] * d.sy;
        const bb = d.oy + base[i * 2 + 1] * d.sy;
        if (!Number.isFinite(ba + bb)) continue;
        ctx.moveTo(ax, ay);
        ctx.lineTo(bx, by);
        ctx.lineTo(bx, bb);
        ctx.lineTo(ax, ba);
        ctx.closePath();
      } else if (d.kind === KIND_RECT) {
        const x = snap(Math.min(ax, bx));
        const y = snap(Math.min(ay, by));
        const w = Math.max(1, snap(Math.max(ax, bx)) - x);
        const h = Math.max(1, snap(Math.max(ay, by)) - y);
        ctx.rect(x, y, w, h);
      } else {
        ctx.moveTo(ax, ay);
        // a zero-length segment draws nothing in some browsers: nudge it
        ctx.lineTo(bx === ax && by === ay ? bx + 0.01 : bx, by);
      }
    }
    flush();
    ctx.restore();
  }
}
