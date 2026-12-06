// The lit card, from one place: of the waiting cards on screen, the one the user aimed at, else the
// newest.
import { useStore } from "@nanostores/react";
import { atom } from "nanostores";
import { use } from "react";
import { ApprovalsContext, type ApprovalsState, useApprovals, waitingIds } from "./approvals";
import type { SpokenRule } from "../../shared/spoken-rule";
import { $actable, $arrived, $target, $unlit, litBy, litNow, onRow, takesSpokenYes } from "./voice";

/** The id of the lit card on screen now; null while no waiting card shows. */
export function useLitCard(): string | null {
  const shown = useStore($actable);
  const target = useStore($target);
  const unlit = useStore($unlit);
  return litNow(waitingIds(useStore(useApprovals().$approvals)), shown, target, unlit);
}

/** Whether the card invites a spoken yes as it is lit now (`takesSpokenYes`). */
export function useTakesSpokenYes(cardId: string, rule: SpokenRule): boolean {
  return takesSpokenYes(litBy(cardId, useStore($target), useStore($arrived)), rule);
}

/** Whether anything on screen is lit now; while it is, a page's own invitation is not drawn. */
export function useSomethingLit(): boolean {
  const approvals = use(ApprovalsContext);
  const drafts = useStore(approvals?.$approvals ?? NONE);
  const shown = useStore($actable);
  const target = useStore($target);
  const unlit = useStore($unlit);
  const arrived = useStore($arrived);
  return (
    litNow(waitingIds(drafts), shown, target, unlit) !== null || arrived !== null || onRow(target)
  );
}

const NONE = atom<ApprovalsState>({ parts: [], loaded: false });
