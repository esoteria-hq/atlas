// The question a lit card asks before its first spoken yes goes (V7, L5; FIX-SPEC-QUEUE Q-R5):
// when it goes by itself, its clock along the card's foot, and Escape closing it as one layer.
import { useStore } from "@nanostores/react";
import { useEffect, useState } from "react";
import type { ApprovalCard } from "../../../contract/generated";
import { FoldLayer } from "../../components/open-layer";
import { useReducedMotion } from "../../lib/reduced-motion";
import { bringOpenedIntoView } from "../../lib/scroll-into-view";
import { nextFrame } from "../../lib/timers";
import { useKeysWait } from "../../store/reach";
import { $arrived, $asking, type Asking, dropAsking } from "../../store/voice";

/** The question this card asks before its first spoken yes goes (V7, Q-R5), while it waits. It
 * goes when the card is reworded, decided or leaves the screen (F2's rule), and when Atlas has
 * been out of reach for the window's 2 s (nothing is queued or replayed). */
export function useAsking(card: ApprovalCard, waiting: boolean, lit: boolean): Asking | null {
  const asking = useStore($asking);
  const mine = asking?.target === card.id ? asking : null;
  const revision = card.content_revision ?? 1;
  const keysWait = useKeysWait();
  // Lit by arrival counts: the card wears the light (`CardFrame`'s `arrived`).
  const arrived = useStore($arrived) === card.id;
  const shines = lit || arrived;
  // The question is the lit card's: when the light leaves it with no target moved (a newer card
  // arriving in a chat, R189), it goes too (REVIEW-1-2 fix B).
  const stale = !!mine && (!waiting || !shines || revision !== mine.revision || keysWait);
  useEffect(() => {
    if (stale) dropAsking();
  }, [stale]);
  // The question grows the card by a line: it comes into view in one eased move, as a row opened
  // on Needs you does (R141), so its keys and its invitation stay on screen. Once per question;
  // nothing moves when it closes (REVIEW-FINAL fix E).
  const opened = stale ? null : mine;
  useEffect(() => {
    if (!opened) return;
    return bringOpenedIntoView(() =>
      document.querySelector<HTMLElement>(`[data-card="${CSS.escape(card.id)}"]`),
    );
  }, [opened, card.id]);
  useEffect(
    () => () => {
      if ($asking.get()?.target === card.id) dropAsking();
    },
    [card.id],
  );
  return stale ? null : mine;
}

/** Where focus goes when Escape closes the question: nowhere, so it stays where it was. */
const STAY = { current: null };

/** The question's clock (Q-R5): a 1 px ink hairline along the card's foot, inside its radius,
 * shrinking to nothing, left-anchored and linear, over the wait. Never vermilion, which is
 * recording. Under Reduce Motion it is drawn full and goes when the wait ends. */
export function AskingClock({ asking }: { asking: Asking }) {
  const still = useReducedMotion();
  // Where the wait stands as the line is drawn: a card drawn again mid-wait (a remount) starts
  // at what is left, and runs over what is left, so it ends with the store's clock.
  const [left] = useState(() => Math.max(0, asking.endsAt - Date.now()));
  const [running, setRunning] = useState(false);
  // Drawn at what is left, then set running on the next frame.
  useEffect(() => (still ? undefined : nextFrame(() => setRunning(true))), [still, asking]);
  const share = asking.waitMs > 0 ? Math.min(1, left / asking.waitMs) : 0;
  return (
    <div aria-hidden="true" data-asking-clock="" className="-mb-3 h-px w-full">
      <div
        className="h-px origin-left bg-ink/[0.32]"
        style={{
          width: running ? "0%" : `${still ? 100 : share * 100}%`,
          transition: running ? `width ${left}ms linear` : undefined,
        }}
      />
    </div>
  );
}

/** The question's clock and its Escape, drawn while it waits. */
export function AskingParts({ asking }: { asking: Asking }) {
  return (
    <>
      <AskingClock asking={asking} />
      {/* Escape closes the question as one layer (Rule B), focus where it was. */}
      <FoldLayer onClose={dropAsking} back={STAY} />
    </>
  );
}
