// What a tile on Needs you says under its title, and the keys that show on it under the pointer:
// a flick presses the same ones (`data-flick`, tray-motion.ts).
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type { ApprovalStatus, ExecutionListResult } from "../../../contract/generated";
import { setAside as isSetAside } from "../../../shared/card-outcome";
import { yesKey } from "../../../shared/yes-key";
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
import { partDetail } from "../approvals/BatchDraftStepper";
import { useCardAttention } from "../cards/use-card-attention";
import { NOT_NOW } from "../../components/not-now-key";
import type { AskedRow } from "./asked-row";
import { answerGiven, sendOff } from "./flown";

const oneLine = (words: string) => words.replace(/\s+/g, " ").trim() || undefined;

/** What the card itself says, on the one line under its title: an email's subject, a message's
 * words, a record's new value. Never the title again. */
export function rowPreview(need: Need): string | undefined {
  if (need.from === "approval") {
    if (need.group) {
      const subjects = need.group.map((part) => partDetail(part.card)).filter(Boolean);
      return [...new Set(subjects)].join(" · ") || undefined;
    }
    const { body } = need.part.card;
    if (body.kind === "email.send") return oneLine(body.email.subject || body.email.body);
    if (body.kind === "slack.send") return oneLine(body.slack.text);
    if (body.kind === "imessage.send") return oneLine(body.text_message.text);
    if (body.kind === "notes.append") return oneLine(body.note.text);
    if (body.kind === "browser.send") return oneLine(body.browser.title);
    const [change] = body.kind === "crm.change" ? body.crm.changes : [];
    return change ? `${change.label}: ${change.old || "empty"} → ${change.new}` : undefined;
  }
  if (need.work.stuck) return need.work.stuck.reason;
  if (isUrgentAlert(need.work)) return aboutWords(need.work) ?? undefined;
  return undefined;
}

/** A yes that needs no more than a look: pressed on its tile, or by a flick. */
export function everyday(need: Need): boolean {
  if (need.from !== "approval" || need.group || need.heldBy || need.leaving) return false;
  const { card, deciding } = need.part;
  return (
    need.kind === "yes" &&
    card.status === "pending" &&
    !deciding &&
    !card.click_only &&
    !card.review_problem &&
    !card.paused_by_rule &&
    !hasOwnEdits(card)
  );
}

const CHANGED = "It changed while this waited, so it wasn't sent. Check it again.";
const OUT_OF_REACH = "Atlas was out of reach, so it wasn't sent. Press Send again.";

/** Why the Send didn't go, never that nothing was sent when it went from somewhere else. */
function whyNot(status: ApprovalStatus | undefined): string {
  if (status === "sending" || status === "sent") return "It was already sent.";
  if (status === "unknown") return "It may have been sent: check before you send it again.";
  return CHANGED;
}

/** The keys a tile shows under the pointer: its yes, where that needs no more than a look, the
 * answer Atlas suggests, and Not now, which every thing here takes. */
export function RowQuickActions({ need, asked }: { need: Need; asked?: AskedRow | undefined }) {
  const approvals = useApprovals();
  const engine = useEngine();
  const queries = useQueryClient();
  const [busy, setBusy] = useState(false);
  const work = need.from === "work" ? need.work : null;
  const attention = useCardAttention(work);

  if (need.leaving) return null;

  const yes = (words: string, run: () => void, disabled = false) => (
    <Button
      size="sm"
      variant="primary"
      tabIndex={-1}
      disabled={disabled}
      data-flick="yes"
      className="max-w-60"
      onClick={run}
    >
      <span className="truncate">{words}</span>
    </Button>
  );
  const notNow = (run: () => void, disabled = false) => (
    <Button
      size="sm"
      variant="ghost"
      tabIndex={-1}
      disabled={disabled}
      data-flick="no"
      onClick={run}
    >
      {NOT_NOW}
    </Button>
  );

  if (need.from === "approval") {
    const parts = (need.group ?? [need.part]).filter((part) => !part.deciding);
    const putOff = () => {
      for (const { card } of parts)
        // The user's own Ask first rule paused it: its Not now turns it down, as on its card.
        approvals.decide(card.id, card.paused_by_rule ? "dismiss" : "not_now", "pressed");
    };
    const { card } = need.part;
    const revision = card.content_revision ?? 1;
    // Once its Undo runs out it is looked at again: what goes is what the user saw, or nothing.
    const send = () => {
      const now = approvals.$approvals.get().parts.find((part) => part.card.id === card.id);
      const asRead =
        now?.card.status === "pending" &&
        !isSetAside(now.card) &&
        (now.card.content_revision ?? 1) === revision;
      if (engine.state !== "open") toast(OUT_OF_REACH);
      else if (!asRead) toast(whyNot(now?.card.status));
      else approvals.decide(card.id, "approve", "pressed", undefined, revision);
    };
    return (
      <>
        {notNow(putOff, parts.length === 0)}
        {everyday(need) && yes(yesKey(card) || "Approve", () => sendOff(card, send))}
      </>
    );
  }

  const off = busy || attention.busy;
  const setAside = () =>
    asked?.taskId ? attention.questionNotNow(asked.questionId, asked.taskId) : attention.notNow();
  if (need.work.stuck?.fix === "try_again") {
    const { work: stuck } = need;
    const retry = async () => {
      if (busy) return;
      setBusy(true);
      const went = await attempt(
        engine.once("task.continue", { task_id: stuck.task.id }).then(answerOf),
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
      if (went.value.accepted)
        queries.setQueryData<ExecutionListResult>(EXECUTIONS, (prev) =>
          prev
            ? {
                ...prev,
                cards: prev.cards.map((each) =>
                  each.id === stuck.id ? { ...each, stuck: null, needs_you: false } : each,
                ),
              }
            : prev,
        );
      if (went.value.accepted) toast("Atlas is trying again.");
      else toast("It changed in the meantime. Look again.");
      void queries.invalidateQueries({ queryKey: EXECUTIONS });
    };
    return (
      <>
        {notNow(setAside, off)}
        {yes("Try again", () => void retry(), off)}
      </>
    );
  }
  const { work: asking } = need;
  const suggested = asked?.suggestion?.option;
  return (
    <>
      {notNow(setAside, off)}
      {asked &&
        suggested &&
        yes(
          suggested,
          () => {
            asked.held.hold({ text: suggested, by: "pressed" });
            answerGiven(asking, asked.taskId, asked.questionId);
          },
          off,
        )}
      {isUrgentAlert(need.work) && (
        <Button
          size="sm"
          variant="quiet"
          tabIndex={-1}
          disabled={off}
          onClick={() => attention.dismiss()}
        >
          Dismiss
        </Button>
      )}
    </>
  );
}
