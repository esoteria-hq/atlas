// Collapsed-row preview text and hover quick actions for Needs you.
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type { ExecutionListResult } from "../../../contract/generated";
import { answerOf } from "../../api";
import { useEngine } from "../../api/engine-context";
import { EXECUTIONS, isUrgentAlert } from "../../api/executions";
import type { Need } from "../../api/needs";
import { aboutWords } from "../../components/card-frame";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { useApprovals } from "../../store/approvals";
import { useCardAttention } from "../cards/use-card-attention";

/** Short one-line context shown under a collapsed Needs you row when no other detail is printed. */
export function rowPreview(need: Need): string | undefined {
  if (need.from === "approval") {
    if (need.group) return `${need.group.length} drafts ready`;
    const { body } = need.part.card;
    if (body.kind === "email.send") return body.email.to[0] ? `To ${body.email.to[0]}` : undefined;
    if (body.kind === "slack.send" && body.slack.destination.label)
      return body.slack.destination.label;
    return undefined;
  }
  if (need.work.stuck) return need.work.stuck.reason;
  if (isUrgentAlert(need.work)) return aboutWords(need.work) ?? undefined;
  return undefined;
}

/** Hover quick actions for collapsed Needs you rows (safe drafts, stuck retries, alerts). */
export function RowQuickActions({ need }: { need: Need }) {
  const approvals = useApprovals();
  const engine = useEngine();
  const queries = useQueryClient();
  const [busy, setBusy] = useState(false);
  const work = need.from === "work" ? need.work : null;
  const attention = useCardAttention(work);

  if (need.leaving || need.heldBy) return null;

  if (need.from === "approval" && !need.group) {
    const card = need.part.card;
    const safe =
      need.kind === "yes" &&
      card.status === "pending" &&
      !need.part.deciding &&
      !card.click_only &&
      !card.review_problem &&
      !card.paused_by_rule;
    if (!safe) return null;
    const act = (decision: "approve" | "not_now") => {
      if (need.part.deciding) return;
      approvals.decide(card.id, decision, "pressed");
    };
    return (
      <>
        <Button
          size="sm"
          variant="ghost"
          tabIndex={-1}
          disabled={need.part.deciding}
          onClick={() => act("not_now")}
        >
          Not now
        </Button>
        <Button
          size="sm"
          variant="primary"
          tabIndex={-1}
          disabled={need.part.deciding}
          onClick={() => act("approve")}
        >
          {card.yes_word || "Approve"}
        </Button>
      </>
    );
  }

  if (work?.stuck?.fix === "try_again") {
    const retry = async () => {
      if (busy) return;
      setBusy(true);
      const went = await attempt(
        engine.once("task.continue", { task_id: work.task.id }).then(answerOf),
      );
      setBusy(false);
      if (!went.ok) {
        toast(
          went.error instanceof Error && went.error.message
            ? went.error.message
            : "Atlas couldn't carry the work on.",
        );
        return;
      }
      if (!went.value.accepted) {
        toast("It changed in the meantime. Look again.");
        void queries.invalidateQueries({ queryKey: EXECUTIONS });
        return;
      }
      queries.setQueryData<ExecutionListResult>(EXECUTIONS, (prev) =>
        prev
          ? {
              ...prev,
              cards: prev.cards.map((each) =>
                each.id === work.id ? { ...each, stuck: null, needs_you: false } : each,
              ),
            }
          : prev,
      );
      void queries.invalidateQueries({ queryKey: EXECUTIONS });
    };
    return (
      <>
        <Button
          size="sm"
          variant="ghost"
          tabIndex={-1}
          disabled={busy || attention.busy}
          onClick={() => attention.notNow()}
        >
          Not now
        </Button>
        <Button
          size="sm"
          variant="primary"
          tabIndex={-1}
          disabled={busy || attention.busy}
          onClick={() => void retry()}
        >
          Try again
        </Button>
      </>
    );
  }

  if (work && isUrgentAlert(work)) {
    return (
      <>
        <Button
          size="sm"
          variant="ghost"
          tabIndex={-1}
          disabled={attention.busy}
          onClick={() => attention.notNow()}
        >
          Not now
        </Button>
        <Button
          size="sm"
          variant="quiet"
          tabIndex={-1}
          disabled={attention.busy}
          onClick={() => attention.dismiss()}
        >
          Dismiss
        </Button>
      </>
    );
  }

  return null;
}
