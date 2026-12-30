// An answer to Atlas's question held five seconds with Undo, then said back in place.
import { useStore } from "@nanostores/react";
import { useEngine } from "../../api/engine-context";
import { useSpokenAfterUndo } from "../../components/proposal-card";
import { type Sayable, UndoBar } from "../../components/say";
import { useConversationTarget } from "../../store/conversation";
import { type Heard, pressUndoMs, UNDO_MS } from "../../store/voice";
import {
  $questionAnswers,
  forgetQuestionAnswer,
  holdQuestionAnswer,
  questionTarget,
  sendAnswerAgain,
  sendQuestionAnswer,
  type QuestionAnswer,
  type QuestionReply,
} from "../../store/question-answers";
import { useRepZone } from "../../api/settings";
import { clockIn } from "../../lib/day-clock";

interface Said {
  words: string;
  at: number;
}

export type Hold = (reply: QuestionReply) => void;

/** `taken` holds off another answer while the countdown or its sending owns the question. */
export function useHeldAnswer(question: Omit<QuestionAnswer, "words" | "answers">) {
  const engine = useEngine();
  const target = questionTarget(engine, question.taskId, question.questionId);
  const pending = useStore($questionAnswers)[target];
  const held = pending?.phase === "held" ? pending.heard : null;
  const said = pending?.phase === "sending" || pending?.phase === "said" ? pending.heard : null;
  const problem = pending?.phase === "failed" ? (pending.problem ?? null) : null;
  useSpokenAfterUndo(
    held,
    () => {
      if (held) void sendQuestionAnswer(target);
    },
    () => {
      void sendQuestionAnswer(target);
    },
  );
  const hold: Hold = ({ text, by, answers }) =>
    holdQuestionAnswer(
      engine,
      {
        target,
        verb: "approve",
        words: text,
        at: Date.now(),
        pressed: by === "pressed",
      },
      { ...question, words: text, ...(answers ? { answers } : {}) },
    );
  return {
    held,
    said,
    /** Why the answer given didn't go; it stands on its card until it is changed or sent again. */
    problem,
    again: () => sendAnswerAgain(target),
    hold,
    undo: () => forgetQuestionAnswer(target),
    taken: !!pending && !problem,
  };
}

export function HeldAnswer({
  held,
  said,
  onUndo,
}: {
  held: Heard | null;
  said: Said | null;
  onUndo: () => void;
}) {
  const zone = useRepZone();
  if (held) {
    return (
      <UndoBar
        said={null}
        doing={`Telling Atlas “${held.words}”`}
        at={held.at}
        wait={held.pressed ? pressUndoMs() : UNDO_MS}
        onUndo={onUndo}
      />
    );
  }
  if (!said) return null;
  return (
    <p role="status" className="m-0 text-meta text-ink-3">
      You said “{said.words}”, {clockIn(said.at, zone)}
    </p>
  );
}

/** Said, each option is held as the user's answer, the hold being its only Undo. */
export const optionsToSay = ({
  options,
  click,
  hold,
}: {
  options: readonly string[];
  click: (option: string) => void;
  hold: Hold;
}): Sayable[] =>
  options.map((option) => ({
    words: option,
    run: () => click(option),
    spoken: () => hold({ text: option, by: "spoken" }),
    effect: "goes",
    doing: `Telling Atlas “${option}”`,
  }));

/** While `takes`, other words said over the window are the user's answer, held as an option is. */
export function useQuestionTakesWords({ takes, hold }: { takes: boolean; hold: Hold }) {
  useConversationTarget(takes ? "question" : null, (words) => {
    hold({ text: words, by: "spoken" });
    return true;
  });
}
