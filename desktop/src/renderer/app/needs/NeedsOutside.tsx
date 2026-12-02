// What needs the user, handed to main for outside Atlas's window (ESO-101 D3, D4): the Dock's badge,
// the menu bar's count and its first few lines (main/needs.ts). A yes or a Not now pressed there,
// or on a notification's keys, comes back here and goes at once through the window's own decide,
// as a click on the card does, even with no card on screen (store/voice.ts; no Undo since
// 2026-10-30). Only a card a click alone may approve is offered a yes outside the window: money and
// a routine's rule change open Atlas (`actableOf(card).clickOnly`).
import { useEffect, useRef } from "react";
import type { ApprovalCard, NotificationTarget } from "../../../contract/generated";
import { type Need, needCounts, needWords, useNeeds } from "../../api/needs";
import { MENU_ITEMS, type NeedsMenuItem, type NeedsSummary } from "../../../shared/needs-summary";
import { finishOffScreen, hear } from "../../store/voice";
import { actableOf } from "../approvals/card-voice";
import { toast } from "../../components/toast";

const target = (session: string, execution: string | null = null): NotificationTarget => ({
  session_id: session,
  meeting_id: null,
  execution_id: execution,
  document_id: null,
  person_id: null,
  card_id: null,
});

/** A line of the menu bar's list. */
export function menuItemOf(need: Need): NeedsMenuItem {
  const base = {
    key: need.key,
    kind: need.kind,
    now: need.when === "now",
    title: needWords(need).title,
  };
  if (need.from === "approval" && need.group)
    // A card group's line opens the group: its keys decide one exact card, which a line saying
    // "3 emails to send" isn't.
    return {
      ...base,
      cardId: null,
      contentRevision: null,
      yesWord: null,
      open: { card: need.part.card.id },
    };
  if (need.from === "approval") {
    const card = need.part.card;
    const everyday = need.kind === "yes" && !actableOf(card).clickOnly;
    return {
      ...base,
      cardId: card.id,
      contentRevision: card.content_revision ?? 1,
      yesWord: everyday ? card.yes_word || "Approve" : null,
      open: { card: card.id },
    };
  }
  return {
    ...base,
    cardId: null,
    contentRevision: null,
    yesWord: null,
    open: { target: target(need.work.task.session_id, need.work.id) },
  };
}

/** The list as main shows it. */
export function summaryOf(items: readonly Need[]): NeedsSummary {
  const { stops, all } = needCounts(items);
  return {
    count: all,
    now: stops,
    items: items.slice(0, MENU_ITEMS).map(menuItemOf),
    ringing: cardsOf(items, true),
    quiet: cardsOf(items, false),
    together: items.flatMap((need) =>
      need.from === "approval" && need.group ? [need.group.map((part) => part.card.id)] : [],
    ),
  };
}

/** The approval cards waiting, under Now or not, each card of a group among them. */
function cardsOf(items: readonly Need[], now: boolean): string[] {
  return items.flatMap((need) =>
    // A card a blocker holds rings no notice of its own (R70): it is quiet under its blocker.
    need.from === "approval" && (need.when === "now" && !need.heldBy) === now
      ? (need.group ?? [need.part]).map((part) => part.card.id)
      : [],
  );
}

export function NeedsOutside() {
  const { items, loaded } = useNeeds();
  const summary = summaryOf(items);
  // Handed over only when what it says changes, not on every render.
  const sent = useRef("");
  const cards = useRef<ApprovalCard[]>([]);
  useEffect(() => {
    cards.current = items.flatMap((need) => (need.from === "approval" ? [need.part.card] : []));
  });
  useEffect(() => {
    const said = JSON.stringify(summary);
    if (!loaded || said === sent.current) return;
    sent.current = said;
    window.atlas.alerts.publishNeeds?.(summary);
  });
  useEffect(() => {
    const stops = [
      window.atlas.alerts.onNeedsAct?.(({ cardId, contentRevision, verb }) => {
        // An approval card's decision goes at once, from here as from a click on it.
        const reviewedCard = cards.current.find((card) => card.id === cardId);
        if (
          !reviewedCard ||
          (reviewedCard.content_revision ?? 1) !== contentRevision ||
          reviewedCard.status !== "pending" ||
          reviewedCard.click_only ||
          reviewedCard.review_problem
        ) {
          toast("Review the updated card in Needs you");
          return;
        }
        const heard = {
          target: cardId,
          verb,
          words: "",
          at: Date.now(),
          pressed: true,
          reviewedCard,
        };
        hear(heard);
        finishOffScreen(heard);
      }),
    ];
    return () => {
      for (const stop of stops) stop?.();
    };
  }, []);
  return null;
}
