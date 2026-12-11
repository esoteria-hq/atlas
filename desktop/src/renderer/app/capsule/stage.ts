// Where the capsule is in a press: up with a view, closing while its exit plays, or parked.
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
  | { kind: "closing"; view: Shown; withSheet: boolean; fast: boolean }
  | { kind: "parked"; view: Shown };

export function hasSheet(view: Shown): boolean {
  return (
    view.kind === "meeting-offer" ||
    view.kind === "answer" ||
    view.kind === "questions" ||
    view.kind === "point-ask" ||
    (view.kind === "listening" && Boolean(view.under))
  );
}

export const isBead = (view: Shown): boolean =>
  (view.kind === "listening" && view.bead === true) ||
  view.kind === "answer" ||
  view.kind === "questions" ||
  view.kind === "meeting-offer";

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
