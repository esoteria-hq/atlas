// The lit card, from one place: of the waiting cards on screen (store/voice.ts `$actable`), the one
// the rep aimed at, else the newest, which is the card a spoken verb lands on (app/shell/heard.ts).
// Every card asks whether it is the one, so exactly one wears the dot light and shows the words to
// say on any screen, a chat with several waiting cards included.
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

/** Whether anything on screen is lit now: a waiting card, a card lit by arrival, or a row opened in
 * place holding the light. While it is, a page's own invitation is not drawn: the lit thing's words
 * are the one invitation (R122, W10). */
export function useSomethingLit(): boolean {
  // Outside the main window (no approvals to light) only an arrival or a row can be lit.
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
