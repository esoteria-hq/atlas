// When the key went down for the press now going (or verify-atlas's say, which is a press the
// user started), for its timings: compose.pressed carries it, and the speech count counts it
// (FIX-SPEC-QUEUE Q2). A press's time is used once, so a later ask that is no new press (an
// answer to Atlas's questions) never reuses it, and a press the window handled leaves none.
import type { PressOutcome } from "../../preload/bridge";
import type { Beat } from "../beats";

export class PressTime {
  private at: number | undefined;

  /** The key went down (or verify-atlas said words) now. */
  start(): void {
    this.at = Date.now();
  }

  /** Beats compose.pressed for the press, with its time, once: for the run it started, or with no
   * session when Atlas's window handled its words. */
  beatPressed(beat: Beat | undefined, sessionId: string | null, detail: string): void {
    if (this.at !== undefined) beat?.("compose.pressed", sessionId, detail, this.at);
    this.at = undefined;
  }

  /** A said press that ended in the window, nothing sent: its time is no later ask's. */
  endedIn(outcome: PressOutcome): PressOutcome {
    if (outcome.went !== "press") this.at = undefined;
    return outcome;
  }
}
