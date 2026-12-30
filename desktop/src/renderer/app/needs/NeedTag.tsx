// What stands at the ends of a Needs you row: the day it is about, who it reaches, whose work it
// is, and its state or its money.
import type { workOf } from "../../api/executions";
import { type Need, needWorth } from "../../api/needs";
import { useTeammateAttention } from "../../api/teammates";
import { CardStatePill } from "../../components/card-frame";
import type { ApprovalCard } from "../../../contract/generated";
import { leafOf } from "../approvals/CalendarCard";
import { useCardState } from "../approvals/CardActionState";
import { reachedBy } from "../approvals/card-people";
import { CategoryTag, type CategoryOf, WorkCategoryTag } from "../approvals/CategoryTag";

export type FromOf = ReturnType<typeof workOf>;

/** The day a calendar card would change, for its row's leaf. */
export function dayOfCard(card: ApprovalCard) {
  if (card.body.kind !== "calendar.change") return null;
  const { start, zone, all_day } = card.body.calendar;
  return leafOf(start, zone ?? "", all_day);
}

export function reachedByNeed(need: Need): readonly string[] {
  if (need.from !== "approval") return [];
  return [...new Set((need.group ?? [need.part]).flatMap((part) => reachedBy(part.card)))];
}

function TeammatePill({ name }: { name: string }) {
  return (
    <span
      data-teammate-pill=""
      className="inline-flex items-center rounded-[6px] bg-paper-3 px-2 py-0.5 text-faint font-medium text-ink-2"
    >
      {name}
    </span>
  );
}

export function NeedTag({ need, fromOf }: { need: Need; fromOf: FromOf }) {
  const attention = useTeammateAttention().data ?? [];
  if (need.from === "work") {
    const match = attention.find(
      (item) =>
        (item.kind === "stuck_routine" &&
          (item.routine_id === need.work.origin.id || item.task_id === need.work.task.id)) ||
        (item.kind === "question" && item.task_id === need.work.task.id) ||
        (item.kind === "login" &&
          (item.routine_id === need.work.origin.id || item.task_id === need.work.task.id)) ||
        (item.kind === "connect" && item.task_id === need.work.task.id),
    );
    const tag = <WorkCategoryTag work={need.work} figureOnly />;
    if (!match) return tag;
    return (
      <span className="inline-flex items-center gap-1.5">
        <TeammatePill name={match.teammate_name} />
        {tag}
      </span>
    );
  }
  const card = need.part.card;
  const money: CategoryOf = need.group
    ? { worth: needWorth(need), category: card.category }
    : {
        financial: card.financial,
        worth: needWorth(need),
        estimate: fromOf(card)?.estimate,
        category: card.category,
      };
  return <ApprovalTag card={card} money={money} />;
}

function ApprovalTag({ card, money }: { card: ApprovalCard; money: CategoryOf }) {
  const state = useCardState(card);
  const tag = state ? <CardStatePill state={state} /> : <CategoryTag figureOnly {...money} />;
  if (!card.teammate) return tag;
  return (
    <span className="inline-flex items-center gap-1.5">
      <TeammatePill name={card.teammate.name} />
      {tag}
    </span>
  );
}
