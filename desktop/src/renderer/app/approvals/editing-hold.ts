// Holds a waiting card as the user's while they edit it, so a newer draft can't replace it.
import { answerOf } from "../../api";
import { useEffect } from "react";
import { useEngine } from "../../api/engine-context";
import { oneTimer } from "../../lib/timers";

const RETRY_MS = 5_000;

// Several renewals per hold, so one late from a slow network or a throttled background window
// still lands before the hold lapses.
const RENEWALS_PER_HOLD = 3;

export function useEditingHold(approvalId: string, held: boolean): void {
  const engine = useEngine();
  useEffect(() => {
    if (!held) return;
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
        // Unreachable: said again after RETRY_MS, so a reconnect holds it again.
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
