// Where the capsule is in a press (old Atlas AssistPill.tsx's opening, closing and rest): up with
// a view (unfurling for its first beat), closing while its exit plays after a press ends, parked
// once the exit is over, on the clock main parks the window by (shared/capsule-pace.ts).
import { useRef, useState } from "react";
import type { CapsuleView } from "../../../preload/bridge";
import {
  CAPSULE_OPEN_MS,
  CLOSE_ALONE_MS,
  CLOSE_FAST_MS,
  CLOSE_WITH_SHEET_MS,
} from "../../../shared/capsule-pace";
import { useTimer } from "../../lib/timers";

export type Shown = Exclude<CapsuleView, { kind: "hidden" }>;

export type Stage =
  | { kind: "up"; view: Shown }
  /** `withSheet`: a sheet leaves too, with the capsule; `fast`: Esc or a click away, one quick
   * fade of everything. */
  | { kind: "closing"; view: Shown; withSheet: boolean; fast: boolean }
  /** `view`: what the capsule last showed, kept invisible so its orb holds its frame. */
  | { kind: "parked"; view: Shown };

/** Views with a sheet over the capsule, as main reckons them for the exit's length. */
export function hasSheet(view: Shown): boolean {
  return (
    view.kind === "meeting-offer" ||
    view.kind === "answer" ||
    view.kind === "questions" ||
    (view.kind === "listening" && Boolean(view.under))
  );
}

/** The bead: the key is down and the press hasn't begun (FIX-SPEC-PILL P2). */
/** The bar drawn as the closed bead, the orb alone: a press whose key is down and has not begun,
 * and the bar under any sheet at rest (P33: the dots of a waiting lane would mean nothing there). */
export const isBead = (view: Shown): boolean =>
  (view.kind === "listening" && view.bead === true) ||
  view.kind === "answer" ||
  view.kind === "questions" ||
  view.kind === "meeting-offer";

/**
 * The capsule's stage, whether it is unfurling (`opening`, for CAPSULE_OPEN_MS after it comes up),
 * whether its lane alone unfurls (`unfurling`: listening grown out of the bead, which was already
 * up, so nothing fades in), and `hear`, which takes each view from main. A view after parked or
 * mid-exit comes up unfurling (the exit is dropped); hidden with `closing` plays the exit; plain
 * hidden parks at once.
 */
export function useStage(): {
  stage: Stage;
  opening: boolean;
  unfurling: boolean;
  hear: (next: CapsuleView) => void;
} {
  const [stage, setStage] = useState<Stage>({ kind: "parked", view: { kind: "listening" } });
  const [opening, setOpening] = useState(false);
  const [unfurling, setUnfurling] = useState(false);
  const unfurlTimer = useTimer();
  const current = useRef<Stage>(stage);
  const openTimer = useTimer();
  const closeTimer = useTimer();

  const enter = (next: Stage) => {
    current.current = next;
    setStage(next);
  };

  const hear = (next: CapsuleView) => {
    const was = current.current;
    if (next.kind !== "hidden") {
      closeTimer.cancel();
      enter({ kind: "up", view: next });
      if (was.kind === "up") {
        if (isBead(was.view) && next.kind === "listening" && !next.bead) {
          // The bead's own arrival is over or cut short: only the lane moves now.
          openTimer.cancel();
          setOpening(false);
          setUnfurling(true);
          unfurlTimer.start(CAPSULE_OPEN_MS, () => setUnfurling(false));
        }
        return;
      }
      setOpening(true);
      openTimer.start(CAPSULE_OPEN_MS, () => setOpening(false));
      return;
    }
    // An exit outranks an entrance: a press cancelled inside its own open still leaves.
    openTimer.cancel();
    setOpening(false);
    unfurlTimer.cancel();
    setUnfurling(false);
    if (was.kind === "parked" || (next.closing && was.kind === "closing")) return;
    closeTimer.cancel();
    if (!next.closing) {
      enter({ kind: "parked", view: was.view });
      return;
    }
    const withSheet = hasSheet(was.view);
    const fast = next.closing === "fast";
    enter({ kind: "closing", view: was.view, withSheet, fast });
    closeTimer.start(fast ? CLOSE_FAST_MS : withSheet ? CLOSE_WITH_SHEET_MS : CLOSE_ALONE_MS, () =>
      enter({ kind: "parked", view: was.view }),
    );
  };
  return { stage, opening, unfurling, hear };
}
