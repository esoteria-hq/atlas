// The clock an answer, a card or questions stand on in the capsule (FIX-SPEC-PILL P7): it runs out
// and the capsule closes, but it stops while the user reads (the pointer in the sheet, or text
// selected) and goes on from where it stopped. In its last LAST_MS it tells the capsule when it
// will close, so the sheet can draw a hairline running out.

/** How long before the end the capsule is told when it closes. */
export const LAST_MS = 5_000;

export class ReadingClock {
  private left: number;
  private startedAt = 0;
  private timer: ReturnType<typeof setTimeout> | undefined;
  private lastTimer: ReturnType<typeof setTimeout> | undefined;
  private paused = false;
  private over = false;
  /** When it closes (epoch ms) once inside its last LAST_MS and running; null before or paused. */
  closesAt: number | null = null;

  constructor(
    ms: number,
    private readonly ends: () => void,
    /** Its last LAST_MS began (or a pause inside them ended): it closes at `closesAt`; null when it
     * paused there. */
    private readonly last: (closesAt: number | null) => void = () => undefined,
    private readonly now: () => number = Date.now,
  ) {
    this.left = Math.max(0, ms);
    this.run();
  }

  /** How long it has left to run (ms). */
  get remaining(): number {
    if (this.over) return 0;
    if (this.paused) return this.left;
    return Math.max(0, this.left - (this.now() - this.startedAt));
  }

  /** The user is reading: it stops where it is. */
  pause(): void {
    if (this.paused || this.over) return;
    this.paused = true;
    this.left = Math.max(0, this.left - (this.now() - this.startedAt));
    this.clear();
    if (this.closesAt !== null) {
      this.closesAt = null;
      this.last(null);
    }
  }

  /** The user stopped reading: it goes on from where it stopped. */
  resume(): void {
    if (!this.paused || this.over) return;
    this.paused = false;
    this.run();
  }

  cancel(): void {
    this.over = true;
    this.clear();
  }

  private run(): void {
    this.startedAt = this.now();
    this.timer = setTimeout(() => {
      this.over = true;
      this.clear();
      this.ends();
    }, this.left);
    const tell = () => {
      this.closesAt = this.now() + Math.max(0, this.left - (this.now() - this.startedAt));
      this.last(this.closesAt);
    };
    if (this.left <= LAST_MS) tell();
    else this.lastTimer = setTimeout(tell, this.left - LAST_MS);
  }

  private clear(): void {
    clearTimeout(this.timer);
    clearTimeout(this.lastTimer);
  }
}
