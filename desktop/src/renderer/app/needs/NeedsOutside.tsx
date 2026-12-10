// What needs the user, handed to main for the Dock's badge and the menu bar.
import { useEffect, useRef } from "react";
import type { ApprovalCard, NotificationTarget } from "../../../contract/generated";
import { type Need, needCounts, needWords, useNeeds } from "../../api/needs";
import { MENU_ITEMS, type NeedsMenuItem, type NeedsSummary } from "../../../shared/needs-summary";
import { type Heard, finishOffScreen, hear } from "../../store/voice";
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

export function menuItemOf(need: Need): NeedsMenuItem {
  const base = {
    key: need.key,
    kind: need.kind,
    now: need.when === "now",
    title: needWords(need).title,
  };
  if (need.from === "approval" && need.group)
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

function cardsOf(items: readonly Need[], now: boolean): string[] {
  return items.flatMap((need) =>
    need.from === "approval" && (need.when === "now" && !need.heldBy) === now
      ? (need.group ?? [need.part]).map((part) => part.card.id)
      : [],
  );
}

export function NeedsOutside() {
  const { items, bothListsRead } = useNeeds();
  const summary = summaryOf(items);
  const sent = useRef("");
  const cards = useRef<ApprovalCard[]>([]);
  useEffect(() => {
    cards.current = items.flatMap((need) => (need.from === "approval" ? [need.part.card] : []));
  });
  useEffect(() => {
    const said = JSON.stringify(summary);
    if (!bothListsRead || said === sent.current) return;
    sent.current = said;
    window.atlas.alerts.publishNeeds?.(summary);
  });
  useEffect(() => {
    const stops = [
      window.atlas.alerts.onNeedsAct?.(({ cardId, contentRevision, verb }) => {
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
        const heard: Heard = {
          target: cardId,
          verb,
          words: "",
          at: Date.now(),
          pressed: true,
          submission: { reviewedCard },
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
