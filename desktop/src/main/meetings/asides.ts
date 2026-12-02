// When the rep talked to Atlas itself during a recording (a Dictate or Talk to Atlas take), in
// seconds from the audio's start: the engine leaves their mic words then out of the meeting
// (live 2026-10-20 a question to Atlas became a turn of the call, live-test-fixes 21).
import type { TimeSpan } from "../../contract/generated";

export class TakeAsides {
  private openedAt: number | null = null;
  private readonly done: TimeSpan[] = [];

  /** `zero`: when the recording's audio began (ms). */
  constructor(private readonly zero: number) {}

  /** The mic opened or closed for a key's take at `at` (ms). */
  mic(open: boolean, at: number): void {
    if (open) this.openedAt ??= at;
    else if (this.openedAt !== null) this.close(at);
  }

  /** Every span so far, one still open ending at `now` (ms). */
  spans(now: number): TimeSpan[] {
    if (this.openedAt !== null) this.close(now);
    return [...this.done];
  }

  private close(at: number): void {
    const start = Math.max(0, ((this.openedAt ?? at) - this.zero) / 1000);
    this.done.push({ start, end: Math.max((at - this.zero) / 1000, start + 0.1) });
    this.openedAt = null;
  }
}
