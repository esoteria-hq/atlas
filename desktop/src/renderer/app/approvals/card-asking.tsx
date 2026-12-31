// The question a lit card asks before its first spoken yes goes, its clock, and Escape closing it.
import { useStore } from "@nanostores/react";
import { useEffect, useState } from "react";
import type { ApprovalCard } from "../../../contract/generated";
import { FoldLayer } from "../../components/open-layer";
import { useReducedMotion } from "../../lib/reduced-motion";
import { bringOpenedIntoView } from "../../lib/scroll-into-view";
import { nextFrame } from "../../lib/timers";
import { useKeysWait } from "../../store/reach";
import { $arrived, $asking, type Asking, dropAsking } from "../../store/voice";

/** Goes when the card is reworded, decided or leaves view, or Atlas is unreachable for 2 s. */
export function useAsking(card: ApprovalCard, waiting: boolean, lit: boolean): Asking | null {
  const asking = useStore($asking);
  const mine = asking?.target === card.id ? asking : null;
  const revision = card.content_revision ?? 1;
  const keysWait = useKeysWait();
  const arrived = useStore($arrived) === card.id;
  const shines = lit || arrived;
  const stale = !!mine && (!waiting || !shines || revision !== mine.revision || keysWait);
  useEffect(() => {
    if (stale) dropAsking();
  }, [stale]);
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

const STAY = { current: null };

export function AskingClock({ asking }: { asking: Asking }) {
  const still = useReducedMotion();
  const [left] = useState(() => Math.max(0, asking.endsAt - Date.now()));
  const [running, setRunning] = useState(false);
  // A CSS transition runs only from a drawn start: set running on the next frame.
  useEffect(() => (still ? undefined : nextFrame(() => setRunning(true))), [still, asking]);
  const share = asking.waitMs > 0 ? Math.min(1, left / asking.waitMs) : 0;
  return (
    <div aria-hidden="true" data-asking-clock="" className="-mb-3 h-0.5 w-full">
      <div
        className="h-0.5 rounded-full bg-[linear-gradient(to_right,var(--ice-to-amber))]"
        style={{
          width: running ? "0%" : `${still ? 100 : share * 100}%`,
          transition: running ? `width ${left}ms linear` : undefined,
        }}
      />
    </div>
  );
}

export function AskingParts({ asking }: { asking: Asking }) {
  return (
    <>
      <AskingClock asking={asking} />
      <FoldLayer onClose={dropAsking} back={STAY} />
    </>
  );
}
