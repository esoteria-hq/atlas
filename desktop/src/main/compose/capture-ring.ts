// The ring around the window Compose photographed (old Atlas apps/desktop/src/main/dictation/
// capture-flash.ts, ADR-288): the picture is never taken unseen. Two hairlines round the window at
// the capture (FIX-SPEC-PILL P12: void outside, chalk inside, no glow) that hold, fade and are
// gone; the ring marks the photograph, never the run.
//
// Its window never shows in a screenshot (content protection, and it is drawn only after the
// picture), never takes focus and never takes a click; this file is its timing and placement,
// testable without Electron, and ring-window.ts builds the window.

export interface Bounds {
  x: number;
  y: number;
  width: number;
  height: number;
}

/** The slice of a BrowserWindow the ring drives. */
export interface RingWindow {
  setOpacity(value: number): void;
  showInactive(): void;
  destroy(): void;
  isDestroyed(): boolean;
}

/** Outside the window, so the ring rims it instead of covering its edge. */
const OUTSET = 8;
/** Drawn, then held this long, then faded over FADE_MS in FADE_STEPS: under a second. */
export const HOLD_MS = 500;
export const FADE_MS = 300;
const FADE_STEPS = 8;

/** The ring's frame: the window grown by the outset, then kept on `display` (a maximized or
 * docked window's ring would otherwise be pushed off its far edges). */
export function ringFrame(window: Bounds, display?: Bounds): Bounds {
  const x = Math.round(window.x - OUTSET);
  const y = Math.round(window.y - OUTSET);
  const right = x + Math.round(window.width + OUTSET * 2);
  const bottom = y + Math.round(window.height + OUTSET * 2);
  if (!display) return { x, y, width: right - x, height: bottom - y };
  const left = Math.max(x, display.x);
  const top = Math.max(y, display.y);
  const width = Math.max(0, Math.min(right, display.x + display.width) - left);
  const height = Math.max(0, Math.min(bottom, display.y + display.height) - top);
  return { x: left, y: top, width, height };
}

/** One ring at a time: a newer picture's ring replaces the one still showing. */
export class CaptureRing {
  private current: RingWindow | undefined;
  private generation = 0;

  constructor(private readonly ports: { createWindow(bounds: Bounds): RingWindow | null }) {}

  /** Ring the window just photographed. A ring that can't be drawn is a missing mark, never a
   * failed press, so this never throws. */
  show(bounds: Bounds): void {
    try {
      const window = this.ports.createWindow(bounds);
      if (!window) return;
      this.drop();
      const generation = ++this.generation;
      this.current = window;
      window.showInactive();
      void this.fadeAfterHold(window, generation);
    } catch {
      // No ring this time; the press goes on.
    }
  }

  private async fadeAfterHold(window: RingWindow, generation: number): Promise<void> {
    await sleep(HOLD_MS);
    for (let step = FADE_STEPS - 1; step >= 0; step--) {
      if (generation !== this.generation || window.isDestroyed()) return;
      window.setOpacity(step / FADE_STEPS);
      await sleep(FADE_MS / FADE_STEPS);
    }
    if (generation === this.generation) this.drop();
  }

  private drop(): void {
    const window = this.current;
    this.current = undefined;
    if (window && !window.isDestroyed()) window.destroy();
  }
}

const sleep = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

/** The ring's page: two hairlines over a fully transparent fill, void outside and chalk inside so
 * it reads on any window, never a glow; drawn in CSS so nothing has to reach it mid-press. */
export const RING_PAGE = `<!doctype html><meta charset="utf-8"><style>
html,body{margin:0;height:100%;background:transparent;overflow:hidden}
.ring{position:fixed;inset:0;border-radius:12px;box-sizing:border-box;border:1px solid rgba(9,9,13,.7);box-shadow:inset 0 0 0 1px #edebf0;animation:ring 800ms linear forwards}
@keyframes ring{0%{opacity:0}8%{opacity:1}62%{opacity:1}100%{opacity:0}}
@media (prefers-reduced-motion:reduce){.ring{animation:none;opacity:.9}}
</style><div class="ring"></div>`;
