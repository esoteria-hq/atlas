// The Status line's words and pace as the chat and the capsule show them.

/** The least time one Status line stays before the next replaces it. */
export const HOLD_MS = 800;

/** A third-person line ("is checking your calendar") as it shows: "Checking your calendar…". */
export function shownLine(line: string): string {
  const doing = line.replace(/^is\s+/i, "").replace(/[.…]+$/, "");
  return `${doing.charAt(0).toUpperCase()}${doing.slice(1)}…`;
}

/** A Status line for assistive technology: "Atlas is checking Gmail" with no trailing dots. */
export function ariaLine(line: string): string {
  const clean = line.replace(/[.…]+$/, "");
  return /^is\s+/i.test(clean)
    ? `Atlas ${clean}`
    : `Atlas is ${clean.charAt(0).toLowerCase()}${clean.slice(1)}`;
}

/** The Status line as it shows: the first line at once, then each next one no
 * sooner than `HOLD_MS` after the one before it appeared, skipping any that a newer line replaced
 * while it waited, so quick steps don't flicker. `show` hears each line as it appears. */
export class HeldLine {
  private shown: string | null;
  private shownAt = Number.NEGATIVE_INFINITY;
  private waiting: ReturnType<typeof setTimeout> | undefined;

  constructor(
    first: string | null,
    private readonly show: (line: string | null) => void,
  ) {
    this.shown = first;
  }

  /** The engine's line now; it shows at once or once the line before it has held long enough. */
  set(line: string | null): void {
    this.stop();
    if (line === this.shown) return;
    const wait = this.shown === null ? 0 : this.shownAt + HOLD_MS - Date.now();
    if (wait <= 0) this.appear(line);
    else this.waiting = setTimeout(() => this.appear(line), wait);
  }

  stop(): void {
    clearTimeout(this.waiting);
    this.waiting = undefined;
  }

  private appear(line: string | null): void {
    this.waiting = undefined;
    this.shown = line;
    this.shownAt = Date.now();
    this.show(line);
  }
}
