// A waiting card held as the user's while they have edits in it (its editor open, or its files
// taken off): what they type lives only here until they press its key, so the engine must know,
// or a newer reply Atlas drafts on the same thread replaces the card and their words are lost
// (`approval.editing`). The hold is a lease: said again `RENEWALS_PER_HOLD` times within what the
// engine answers while the edits stay, let go when they close, and lapsing by itself if this app
// goes away.
import { answerOf } from "../../api";
import { useEffect } from "react";
import { useEngine } from "../../api/engine-context";
import { oneTimer } from "../../lib/timers";

/** How soon to say again after the engine couldn't be reached (reconnecting, restarting). */
const RETRY_MS = 5_000;

/** How many times the hold is said again within each hold the engine answers
 * (`held_for_seconds`): a renewal late by a slow network or a throttled background window still
 * lands before the hold lapses. The engine's figure sets the pace, so changing it there needs
 * nothing here. */
const RENEWALS_PER_HOLD = 3;

export function useEditingHold(approvalId: string, held: boolean): void {
  const engine = useEngine();
  useEffect(() => {
    if (!held) return;
    // This editor's own name, so another window editing the same card keeps its hold.
    const editor = crypto.randomUUID();
    let stopped = false;
    const next = oneTimer();
    const say = async () => {
      let wait = RETRY_MS;
      try {
        const { held_for_seconds } = await engine
          .once("approval.editing", {
            approval_id: approvalId,
            editor,
            editing: true,
          })
          .then(answerOf);
        if (held_for_seconds <= 0) return;
        wait = (held_for_seconds * 1000) / RENEWALS_PER_HOLD;
      } catch {
        // Unreachable for now: said again soon, so a reconnect holds it again.
      }
      if (!stopped) next.start(wait, () => void say());
    };
    void say();
    return () => {
      stopped = true;
      next.cancel();
      engine
        .once("approval.editing", { approval_id: approvalId, editor, editing: false })
        .catch(() => undefined);
    };
  }, [engine, approvalId, held]);
}
