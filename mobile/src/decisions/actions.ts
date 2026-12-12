import {
  KIND_FACTS,
  RPC_ERROR_CODES,
  type ApprovalCard,
  type ApprovalDecision,
  type ApprovalEdits,
  type ApprovalDecideAllResult,
} from "../../../desktop/src/contract/generated";
import { setAsideUntilOf } from "../../../desktop/src/shared/card-outcome";
import {
  EngineError,
  NotSentError,
} from "../../../desktop/src/shared/engine-answers";
import type { EngineClient } from "../engine";
import type { Storage } from "../cache";

type Context = {
  engine: Pick<EngineClient, "request">;
  cache: Pick<Storage, "get" | "set">;
};
export function choices(card: ApprovalCard): ApprovalDecision[] {
  const { lifecycle } = card;
  if (lifecycle.status !== card.status) return [];
  if (
    lifecycle.status === "dismissed" &&
    lifecycle.allow_next_time === "offered" &&
    !card.charge
  )
    return ["always_allow_next_time"];
  if (
    lifecycle.status !== "pending" &&
    !(lifecycle.status === "failed" && lifecycle.stuck)
  )
    return [];
  if (setAsideUntilOf(card)) return ["back_now"];
  const options: ApprovalDecision[] = ["dismiss"];
  if (
    card.place !== "chat" &&
    !card.paused_by_rule &&
    card.no_word !== "Not now"
  )
    options.push("not_now");
  if (
    card.charge ||
    card.review_problem ||
    !Object.hasOwn(KIND_FACTS, card.kind) ||
    card.kind !== card.body.kind
  )
    return options;
  if (lifecycle.status === "failed") return [...options, "try_again"];
  if (card.kind === "email.send") options.push("save_draft");
  if (card.always_allow) options.push("always_allow");
  if (card.never_allow) options.push("never");
  return [...options, "approve"];
}

export const pendingKey = (id: string) => "decision/" + id;
export const member = (card: ApprovalCard) => ({
  approval_id: card.id,
  expected_revision: card.content_revision ?? 1,
});

export function groupFor(card: ApprovalCard, cards: ApprovalCard[]) {
  return card.group
    ? cards
        .filter(
          (c) =>
            c.group === card.group &&
            !c.click_only &&
            choices(c).includes("approve"),
        )
        .slice(0, 50)
    : [];
}

export async function receipt({ cache, engine }: Context, cardId: string) {
  const key = pendingKey(cardId);
  const decision_id = cache.get(key);
  if (!decision_id) return null;
  const result = await engine.request("approval.decision_status", {
    decision_id,
  });
  if (result.card?.id === cardId && cache.get(key) === decision_id)
    cache.set(key, null);
  return result;
}

export async function decide(
  { engine, cache }: Context,
  cards: ApprovalCard[],
  decision: ApprovalDecision,
  decision_id: string,
  edits?: ApprovalEdits,
): Promise<ApprovalDecideAllResult> {
  if (!cards.length || cards.some((c) => !choices(c).includes(decision)))
    throw new Error("Review this card again.");
  if (cards.some((c) => cache.get(pendingKey(c.id))))
    throw new Error("Check the previous decision first.");
  const first = cards[0];
  const group = cards.length > 1;
  if (
    group &&
    (groupFor(first, cards).length !== cards.length ||
      edits ||
      (decision !== "approve" && decision !== "dismiss"))
  )
    throw new Error("Review these cards individually.");
  if (edits && decision !== "approve" && decision !== "save_draft")
    throw new Error("Finish your edits first.");
  const identities = cards.map((c) => [
    pendingKey(c.id),
    group ? decision_id + ":" + c.id : decision_id,
  ]);
  const clear = () => {
    for (const [key, id] of identities)
      if (cache.get(key) === id) cache.set(key, null);
  };
  for (const [key, id] of identities) cache.set(key, id);
  try {
    let result: ApprovalDecideAllResult;
    if (group && (decision === "approve" || decision === "dismiss")) {
      result = await engine.request("approval.decide_all", {
        decision_id,
        decision,
        cards: cards.map(member),
      });
    } else {
      const { card } = await engine.request("approval.decide", {
        ...member(first),
        decision_id,
        decision,
        by: "pressed",
        edits,
      });
      result = { cards: [card], left: [] };
    }
    clear();
    return result;
  } catch (error) {
    if (
      error instanceof NotSentError ||
      (error instanceof EngineError &&
        error.code !== null &&
        error.code !== RPC_ERROR_CODES.OUTCOME_UNKNOWN)
    )
      clear();
    throw error;
  }
}
