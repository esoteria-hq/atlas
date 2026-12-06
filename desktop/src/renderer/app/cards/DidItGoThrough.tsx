// The one "did this go through?" question card: a step Atlas started but can't tell finished, and
// couldn't check itself; the user looks and says (`task.resolve`), so Atlas never does it twice. A
// helper job's is named by what that job was doing, which says more than its last step ("Clicking
// on the page"). Its two answers are a question's options, letter keys and all (QuestionCard's
// Options), each the user saying it went through or didn't: a pick chooses one and Answer tells
// Atlas with what they saw ("Send" is only a message's yes). In a chat under the reply;
// outside one with its about line, Not now and its work's Grow or Save figure (no tag without one,
// as on every question card).
import { answerOf } from "../../api";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type { TaskStepView, TaskView } from "../../../contract/generated";
import { useEngine } from "../../api/engine-context";
import {
  CARD_KIND,
  CardFrame,
  type CardFrom,
  CardHead,
  CardHeading,
  CardMainKey,
  CardProblem,
} from "../../components/card-frame";
import { WorkCategoryTag, workBookOf, workMoney, type WorkWorth } from "../approvals/CategoryTag";
import { FigureSource } from "../approvals/FigureSource";
import { AnswerBox } from "./answer-box";
import { Options } from "./QuestionCard";
import { ANSWER, letterKey } from "./question-steps";
import type { WorkNotNow } from "./use-card-attention";
import { NotNowKey } from "../../components/not-now-key";
import { useCardRequest } from "./use-card-request";

const OUTCOMES: Record<string, "completed" | "failed"> = {
  "Yes, it went through": "completed",
  "No, it didn't": "failed",
};

export function DidItGoThrough({
  task,
  step,
  from,
  work,
  refresh,
  notNow,
}: {
  task: TaskView;
  step: TaskStepView;
  from?: CardFrom | null;
  /** The work that asks, outside a chat, for its Grow or Save figure. */
  work?: WorkWorth | null;
  refresh?: () => void;
  /** Outside a chat: Not now, setting the work aside until the morning. */
  notNow?: WorkNotNow;
}) {
  const engine = useEngine();
  const queries = useQueryClient();
  const [saw, setSaw] = useState("");
  const [chosen, setChosen] = useState<string | undefined>(undefined);
  // Answer pressed before a pick: the card says to pick one.
  const [nudged, setNudged] = useState(false);
  const { busy, problem, request } = useCardRequest();
  const tag = <WorkCategoryTag work={work} />;
  const settle = (outcome: "completed" | "failed") =>
    request(async () => {
      const result = await engine
        .once("task.resolve", {
          task_id: task.id,
          call_id: step.call_id,
          outcome,
          receipt:
            saw.trim() ||
            (outcome === "completed"
              ? "Checked by hand: it went through."
              : "Checked by hand: it didn't go through."),
        })
        .then(answerOf);
      if (!result.accepted) throw new Error("It changed in the meantime. Look again.");
      refresh?.();
      void queries.invalidateQueries({ queryKey: ["durable-tasks"] });
    }, "Atlas couldn't take that just now.");
  const heading = `Did this go through: ${task.parent_id ? task.instruction : step.doing}?`;
  const asked = {
    question: heading,
    options: Object.keys(OUTCOMES),
    answer_kind: "choice" as const,
    presentation: "question" as const,
  };
  const pick = (option: string) => {
    setChosen(option);
    setNudged(false);
  };
  const send = () => (chosen === undefined ? undefined : void settle(OUTCOMES[chosen] ?? "failed"));
  return (
    // The id a notice opens it by (`card_id`): the task waiting on the user.
    <div onKeyDown={(event) => letterKey(event, asked, pick)}>
      <CardFrame id={task.id} label="Did this go through?" book={workBookOf(work)}>
        <CardHead icon="help" kind={CARD_KIND.question} from={from} tag={tag} />
        {/* Where its figure comes from, first under its Details (R131). */}
        {work && <FigureSource of={workMoney(work)} />}
        <div className="flex flex-col gap-1">
          <CardHeading>{heading}</CardHeading>
          <p className="m-0 text-ink-2">
            Atlas started it but couldn&apos;t confirm whether it finished. Look, then tell Atlas,
            so it never does it twice.
          </p>
        </div>
        <Options question={asked} answer={chosen} disabled={busy} onPick={pick} />
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2 border-t border-hair-2 pt-3">
          <AnswerBox
            label="What you saw (optional)"
            value={saw}
            disabled={busy}
            maxLength={4000}
            onChange={setSaw}
          />
          {notNow && <NotNowKey disabled={notNow.busy} onClick={notNow.press} />}
          <CardMainKey
            disabled={busy}
            onClick={() => (chosen === undefined ? setNudged(true) : send())}
          >
            {ANSWER}
          </CardMainKey>
        </div>
        {nudged && (
          <p role="status" className="m-0 text-meta text-ink-2">
            Pick one first.
          </p>
        )}
        {(problem || notNow?.problem) && <CardProblem>{problem || notNow?.problem}</CardProblem>}
      </CardFrame>
    </div>
  );
}
