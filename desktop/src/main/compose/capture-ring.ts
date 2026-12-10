// The ring around the window Compose photographed (old Atlas apps/desktop/src/main/dictation/
// capture-flash.ts): the picture is never taken unseen.

export interface Bounds {
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface RingWindow {
  setOpacity(value: number): void;
  setBounds?(bounds: Bounds): void;
  hide?(): void;
  showInactive(): void;
  destroy(): void;
  isDestroyed(): boolean;
}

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

/** One parked ring window reused across captures: a newer picture updates its bounds and restarts
 * its hold. */
export class CaptureRing {
  private current: RingWindow | undefined;
  private generation = 0;

  constructor(private readonly ports: { createWindow(bounds: Bounds): RingWindow | null }) {}

  /** Ring the window just photographed. A ring that can't be drawn is a missing mark, never a
   * failed press, so this never throws. */
  show(bounds: Bounds): void {
    try {
      let window = this.current;
      if (window && !window.isDestroyed()) {
        window.setBounds?.(bounds);
        window.setOpacity(1);
      } else {
        window = this.ports.createWindow(bounds) ?? undefined;
        if (!window) return;
        this.current = window;
      }
      const generation = ++this.generation;
      window.showInactive();
      void this.fadeAfterHold(window, generation);
    } catch {
      // No ring this time; the press goes on.
    }
  }

  /** Destroys the parked ring window on shutdown. */
  dispose(): void {
    this.generation += 1;
    const window = this.current;
    this.current = undefined;
    if (window && !window.isDestroyed()) window.destroy();
  }

  private async fadeAfterHold(window: RingWindow, generation: number): Promise<void> {
    await sleep(HOLD_MS);
    for (let step = FADE_STEPS - 1; step >= 0; step--) {
      if (generation !== this.generation || window.isDestroyed()) return;
      window.setOpacity(step / FADE_STEPS);
      await sleep(FADE_MS / FADE_STEPS);
    }
    if (generation === this.generation && !window.isDestroyed()) {
      window.setOpacity(0);
      window.hide?.();
    }
  }
}

const sleep = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

export const RING_PAGE = `<!doctype html><meta charset="utf-8"><style>
html,body{margin:0;height:100%;background:transparent;overflow:hidden}
.ring{position:fixed;inset:0;border-radius:12px;box-sizing:border-box;border:1px solid rgba(9,9,13,.7);box-shadow:inset 0 0 0 1px #edebf0;opacity:1}
</style><div class="ring"></div>`;
