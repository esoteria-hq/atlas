// An answer to Atlas's question held five seconds with Undo before it goes ("Telling Atlas
// “Current” in 4 s"), then said back where the question was ("You said “Current”, 2:05 pm"): every
// answer said over Atlas's window, and a picked one where the question card holds picks
// (QuestionCard's `holdPress`). Said, a question's options are say phrases whose hold is their only Undo
// (`optionsToSay`), and while a question waits in the chat on screen any other words said are the
// rep's own answer (`useQuestionTakesWords`; spec "Atlas's questions in a chat").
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
  sendQuestionAnswer,
  type QuestionAnswer,
  type QuestionReply,
} from "../../store/question-answers";
import { clockAt } from "../../../shared/clock-words";

interface Said {
  words: string;
  at: number;
}

export type Hold = (reply: QuestionReply) => void;

/** Holds a frozen answer through the window's Undo ownership, then uses the exact task/question
 * endpoint. `taken` prevents another answer while that countdown or submission owns the question. */
export function useHeldAnswer(question: Omit<QuestionAnswer, "words" | "answers">) {
  const engine = useEngine();
  const target = questionTarget(engine, question.taskId, question.questionId);
  const pending = useStore($questionAnswers)[target];
  const held = pending?.phase === "held" ? pending.heard : null;
  const said = pending && pending.phase !== "held" ? pending.heard : null;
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
  return { held, said, hold, undo: () => forgetQuestionAnswer(target), taken: !!pending };
}

/** The held answer counting down with Undo, or the answer said back once it went. */
export function HeldAnswer({
  held,
  said,
  onUndo,
}: {
  held: Heard | null;
  said: Said | null;
  onUndo: () => void;
}) {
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
      You said “{said.words}”, {clockAt(said.at)}
    </p>
  );
}

/** A question's options as say phrases: clicked, each does `click`; said, it is held as the rep's
 * answer, the hold being its only Undo. */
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

/** While `takes`, words said over Atlas's window that are no phrase and no card word are the rep's
 * own answer, held as a said option is; this question comes before the open chat. */
export function useQuestionTakesWords({ takes, hold }: { takes: boolean; hold: Hold }) {
  useConversationTarget(takes ? "question" : null, (words) => {
    hold({ text: words, by: "spoken" });
    return true;
  });
}
