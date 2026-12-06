// When the key went down for the press now going, for its timings: used once, so a later ask that
// is no new press never reuses it.
import type { PressOutcome } from "../../preload/bridge";
import type { Beat } from "../beats";

export class PressTime {
  private at: number | undefined;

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
