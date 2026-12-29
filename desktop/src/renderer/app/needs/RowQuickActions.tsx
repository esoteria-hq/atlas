// Collapsed-row preview text and hover quick actions for Needs you.
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type { ApprovalStatus, ExecutionListResult } from "../../../contract/generated";
import { setAside } from "../../../shared/card-outcome";
import { answerOf } from "../../api";
import { useEngine } from "../../api/engine-context";
import { EXECUTIONS, isUrgentAlert } from "../../api/executions";
import type { Need } from "../../api/needs";
import { aboutWords } from "../../components/card-frame";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { useApprovals } from "../../store/approvals";
import { hasOwnEdits } from "../../store/group-press";
import { $heard, finishOffScreen, press } from "../../store/voice";
import { useCardAttention } from "../cards/use-card-attention";
import type { AskedRow } from "./asked-row";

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

const CHANGED = "It changed while this waited, so it wasn't sent. Check it again.";
const OUT_OF_REACH = "Atlas was out of reach, so it wasn't sent. Press Send again.";

/** Why the Send didn't go, never that nothing was sent when it went from somewhere else. */
function whyNot(status: ApprovalStatus | undefined): string {
  if (status === "sending" || status === "sent") return "It was already sent.";
  if (status === "unknown") return "It may have been sent: check before you send it again.";
  return CHANGED;
}

/** Hover quick actions for collapsed Needs you rows (safe drafts, suggested answers, stuck retries,
 * alerts). */
export function RowQuickActions({ need, asked }: { need: Need; asked: AskedRow }) {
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
      !card.paused_by_rule &&
      !hasOwnEdits(card);
    if (!safe) return null;
    const revision = card.content_revision ?? 1;
    // Sent as the card's own key sends it: this version, after the same Undo, which the row shows.
    const approve = () => {
      press(card.id, "approve", card.yes_word, undefined, card);
      const heard = $heard.get()[card.id];
      if (heard)
        finishOffScreen(heard, () => {
          const now = approvals.$approvals.get().parts.find((part) => part.card.id === card.id);
          const asRead =
            now?.card.status === "pending" &&
            !setAside(now.card) &&
            (now.card.content_revision ?? 1) === revision;
          if (engine.state !== "open") toast(OUT_OF_REACH);
          else if (!asRead) toast(whyNot(now?.card.status));
          else approvals.decide(card.id, "approve", "pressed", undefined, revision);
        });
    };
    return (
      <>
        <Button
          size="sm"
          variant="ghost"
          tabIndex={-1}
          disabled={need.part.deciding}
          onClick={() => approvals.decide(card.id, "not_now", "pressed", undefined, revision)}
        >
          Not now
        </Button>
        <Button
          size="sm"
          variant="primary"
          tabIndex={-1}
          disabled={need.part.deciding}
          onClick={approve}
        >
          {card.yes_word || "Approve"}
        </Button>
      </>
    );
  }

  const { suggestion } = asked;
  if (work && suggestion) {
    return (
      <>
        <Button
          size="sm"
          variant="ghost"
          tabIndex={-1}
          disabled={attention.busy}
          onClick={() => attention.questionNotNow(asked.questionId, asked.taskId)}
        >
          Not now
        </Button>
        <Button
          size="sm"
          variant="primary"
          tabIndex={-1}
          disabled={attention.busy}
          className="max-w-60"
          onClick={() => asked.held.hold({ text: suggestion.option, by: "pressed" })}
        >
          <span className="truncate">{suggestion.option}</span>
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
