import type { ApprovalCard } from "../../../desktop/src/contract/generated";
import { setAsideUntilOf } from "../../../desktop/src/shared/card-outcome";

export function draftPreview(text: string) {
  return text.replace(/\s+/g, " ").trim();
}

export function partition(visible: ApprovalCard[], saved: ApprovalCard[]) {
  const waiting: ApprovalCard[] = [],
    aside: ApprovalCard[] = [],
    recent: ApprovalCard[] = [];
  const cards = new Map<string, ApprovalCard>();
  for (const card of [...visible, ...saved]) {
    if (
      (cards.get(card.id)?.state_revision ?? -1) <= (card.state_revision ?? 0)
    )
      cards.set(card.id, card);
  }
  for (const card of cards.values()) {
    if (setAsideUntilOf(card)) aside.push(card);
    else if (
      card.lifecycle.status === "pending" ||
      (card.lifecycle.status === "failed" && card.lifecycle.stuck)
    )
      waiting.push(card);
    else recent.push(card);
  }
  return { waiting, aside, recent };
}

export function changed(before: ApprovalCard[], after: ApprovalCard[]) {
  return (
    before.length !== after.length ||
    before.some((c, index) => {
      const now = after[index];
      return (
        c.id !== now.id ||
        c.content_revision !== now.content_revision ||
        c.state_revision !== now.state_revision ||
        c.status !== now.status ||
        setAsideUntilOf(c) !== setAsideUntilOf(now) ||
        c.review_problem !== now.review_problem
      );
    })
  );
}
