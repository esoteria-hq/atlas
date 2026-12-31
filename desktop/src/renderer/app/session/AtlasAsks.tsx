// Atlas's questions in a chat: required ones in the reply that waits, optional ones after.
import { answerOf, failureWords } from "../../api";
import { attempt } from "../../lib/attempt";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useDeferredValue, useEffect, useState } from "react";
import { useStore } from "@nanostores/react";
import { atom, type WritableAtom } from "nanostores";
import type { EngineClient } from "../../api";
import type { ChatQuestionAnswer, TaskView } from "../../../contract/generated";
import { $questionAnswers, answerGoes, refreshQuestionAnswer } from "../../store/question-answers";
import { ANSWERED_QUESTIONS } from "../../api/chat-pages";
import { useEngine } from "../../api/engine-context";
import { kept } from "../../api/page-copy";
import { useRepZone } from "../../api/settings";
import { toastSetAside } from "../cards/set-aside-toast";
import { AnsweredQuestionCard, QuestionCard } from "../cards/QuestionCard";
import type { Answer, JustAnswered, QuestionCardProps } from "../cards/use-asking";
import { useTasks, waitsOnAnswer } from "./use-tasks";

const COULD_NOT = "Atlas couldn't take your answer. Try again in a moment.";
const NOT_TAKEN = {
  not_now: "Atlas couldn't set this question aside. Try again in a moment.",
  dismiss: "Atlas couldn't set this question aside. Try again in a moment.",
  back_now: "Atlas couldn't bring this question back. Try again in a moment.",
} as const;

interface DismissedAsk {
  key: string;
  sessionId: string | null;
  task: TaskView;
  under: string | null;
}

const dismissedBy = new WeakMap<EngineClient, WritableAtom<readonly DismissedAsk[]>>();

function useDismissed() {
  const engine = useEngine();
  let dismissed = dismissedBy.get(engine);
  if (!dismissed) {
    dismissed = atom<readonly DismissedAsk[]>([]);
    dismissedBy.set(engine, dismissed);
  }
  return dismissed;
}

/** An answer on its way or taken, shown settled until the chat's own answered list has it. */
interface GivenAnswer extends JustAnswered {
  sessionId: string | null;
  task_id: string;
  /** The task's own state when it took it: a later question of the same task is not answered. */
  updated_at: number;
}

const gave = (given: GivenAnswer, task: TaskView) =>
  given.task_id === task.id &&
  (task.optional_question_id
    ? task.optional_question_id === given.question_id
    : task.updated_at === given.updated_at);

const givenBy = new WeakMap<EngineClient, WritableAtom<readonly GivenAnswer[]>>();

function useGivenAtom() {
  const engine = useEngine();
  let given = givenBy.get(engine);
  if (!given) {
    given = atom<readonly GivenAnswer[]>([]);
    givenBy.set(engine, given);
  }
  return given;
}

/** The answers given here that the engine took; `sending`: those on their way instead. One still
 * held, or refused, leaves its question standing. */
function useGiven(sending = false): readonly GivenAnswer[] {
  const sent = useStore($questionAnswers);
  return useStore(useGivenAtom()).filter((each) => {
    const phase = each.target ? sent[each.target]?.phase : "said";
    return phase === (sending ? "sending" : "said");
  });
}

const give = ($given: WritableAtom<readonly GivenAnswer[]>, answer: GivenAnswer) => {
  $given.set([...$given.get().filter((one) => one.question_id !== answer.question_id), answer]);
};

const answeredKey = (sessionId: string | null) => [ANSWERED_QUESTIONS, sessionId] as const;

function useAnswered(sessionId: string | null): readonly ChatQuestionAnswer[] {
  const engine = useEngine();
  const queries = useQueryClient();
  const read = useQuery({
    queryKey: answeredKey(sessionId),
    enabled: !!sessionId,
    queryFn: async () =>
      (await engine.request("task.answered", { session_id: sessionId ?? "" })).answered,
    ...kept,
  });
  useEffect(() => {
    const refresh = () => void queries.invalidateQueries({ queryKey: answeredKey(sessionId) });
    const stopState = engine.onState((state) => {
      if (state === "open") refresh();
    });
    const stopStale = engine.onStale((stale) => {
      if (stale === sessionId) refresh();
    });
    return () => {
      stopState();
      stopStale();
    };
  }, [engine, queries, sessionId]);
  return read.data ?? [];
}

const answeredNow = (task: TaskView, answered: readonly ChatQuestionAnswer[]) =>
  task.optional_question_id
    ? answered.some(
        (each) => each.task_id === task.id && each.question_id === task.optional_question_id,
      )
    : answered.some((each) => each.task_id === task.id && each.answered_at >= task.updated_at);

const askOf = (task: TaskView) => `${task.id}:${task.optional_question_id ?? task.updated_at}`;

const dismiss = ($dismissed: WritableAtom<readonly DismissedAsk[]>, ask: DismissedAsk) =>
  $dismissed.set([...$dismissed.get().filter((one) => one.key !== ask.key), ask]);

export function AtlasAsks({
  sessionId,
  running,
  canSend,
  under,
  optional = false,
}: {
  optional?: boolean;
  sessionId: string | null;
  running: boolean;
  canSend: boolean;
  under: string | null;
}) {
  const read = useTasks({ sessionId, running });
  const $dismissed = useDismissed();
  const dismissed = useStore($dismissed);
  const answered = useAnswered(sessionId);
  const $given = useGivenAtom();
  const given = useGiven();
  const sending = useGiven(true);
  // A moment behind: the card is drawn as it goes first, which hands on the keyboard and its shape.
  const gone = useDeferredValue(sending.map((each) => each.question_id).join(" ")).split(" ");
  const allVisible = (read.data?.tasks ?? [])
    .filter((task) => (waitsOnAnswer(task) && !running) || !!task.optional_question_id)
    .filter((task) => !dismissed.some((each) => each.key === askOf(task)))
    .filter((task) => !answeredNow(task, answered) && !given.some((each) => gave(each, task)))
    // On its way it has settled to its line; refused, it is a question again.
    .filter(
      (task) =>
        !!task.optional_question_id ||
        !sending.some((each) => gone.includes(each.question_id) && gave(each, task)),
    );
  const waiting = allVisible.filter((task) =>
    optional ? !!task.optional_question_id : waitsOnAnswer(task) && !running,
  );
  const totalWaiting = allVisible.reduce(
    (sum, task) =>
      sum + (waitsOnAnswer(task) && !running ? 1 : 0) + (task.optional_question_id ? 1 : 0),
    0,
  );
  // The task may go on before the engine says it took the answer: its line stands meanwhile.
  const onTheirWay = optional
    ? []
    : sending.filter(
        (each) =>
          each.sessionId === sessionId &&
          !allVisible.some((task) => task.id === each.task_id) &&
          !answered.some((one) => one.question_id === each.question_id),
      );
  if (waiting.length === 0 && onTheirWay.length === 0) return null;
  return (
    <>
      {onTheirWay.map((each) => (
        <AnsweredQuestionCard key={each.question_id} id={each.task_id} answered={each} />
      ))}
      {waiting.map((task) => (
        <TaskAsks
          key={askOf(task)}
          sessionId={sessionId}
          task={task}
          canSend={canSend}
          refresh={() => void read.refetch()}
          takesWords={totalWaiting === 1}
          onDismissed={() => dismiss($dismissed, { key: askOf(task), sessionId, task, under })}
          onAnswered={(said) =>
            give($given, { ...said, sessionId, task_id: task.id, updated_at: task.updated_at })
          }
        />
      ))}
    </>
  );
}

/** One of Atlas's replies showing: its id, and the ids of the steps it took. */
export interface ShownReply {
  id: string;
  callIds: readonly string[];
}

/** Settled questions in reply `replyId` (null: after the thread); `home` takes unshown replies'. */
export function SettledAsks({
  sessionId,
  replyId,
  home,
  replies,
}: {
  sessionId: string | null;
  replyId: string | null;
  home: string | null;
  replies: readonly ShownReply[];
}) {
  const listed = useAnswered(sessionId);
  const given = useGiven().filter(
    (each) =>
      each.sessionId === sessionId &&
      !listed.some((one) => one.question_id === each.question_id && one.task_id === each.task_id),
  );
  const answered = [...listed, ...given].filter(
    (each) =>
      (replies.find((reply) => reply.callIds.includes(each.question_id))?.id ?? home) === replyId,
  );
  const dismissed = useStore(useDismissed()).filter(
    (ask) =>
      ask.sessionId === sessionId &&
      (ask.under !== null && replies.some((reply) => reply.id === ask.under) ? ask.under : home) ===
        replyId,
  );
  return (
    <>
      {answered.map((each) => (
        <AnsweredQuestionCard
          key={`${each.task_id}:${each.question_id}`}
          id={each.task_id}
          answered={each}
        />
      ))}
      {dismissed.map((ask) => (
        <QuestionCard
          key={ask.key}
          task={ask.task}
          chatSessionId={sessionId}
          answer={async () => false}
          settled
        />
      ))}
    </>
  );
}

function TaskAsks({
  sessionId,
  task,
  canSend,
  refresh,
  takesWords,
  onDismissed,
  onAnswered,
}: {
  sessionId: string | null;
  task: TaskView;
  canSend: boolean;
  refresh: () => void;
  takesWords: boolean;
  onDismissed: () => void;
  onAnswered: QuestionCardProps["onAnswered"];
}) {
  const engine = useEngine();
  const queries = useQueryClient();
  const zone = useRepZone();
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const answer: Answer = async ({ text, by, questionId, fileIds, answers }) => {
    setProblem(null);
    const session = sessionId ?? task.session_id;
    const giveBack = task.optional_question_id ? null : answerGoes(engine, session);
    const sent = await attempt(
      engine
        .once("task.answer", {
          task_id: task.id,
          text,
          ...(questionId !== undefined ? { question_id: questionId } : {}),
          ...(by === "spoken" ? { by } : {}),
          ...(fileIds.length ? { file_ids: [...fileIds] } : {}),
          ...(answers.length ? { answers: [...answers] } : {}),
        })
        .then(answerOf),
    );
    const taken = sent.ok && sent.value.accepted;
    if (taken) refreshQuestionAnswer(engine, session, task.id);
    else {
      giveBack?.();
      setProblem(sent.ok ? COULD_NOT : failureWords(sent.error, COULD_NOT));
    }
    refresh();
    return taken;
  };
  const attend = async (
    action: keyof typeof NOT_TAKEN,
    questionId?: string | null,
  ): Promise<boolean> => {
    setProblem(null);
    setBusy(true);
    const done = await attempt(
      engine
        .once("execution.attention", {
          task_id: task.id,
          action,
          ...(questionId !== undefined ? { question_id: questionId } : {}),
        })
        .then(answerOf)
        .then(async ({ accepted, until_at }) => {
          if (!accepted) return false;
          if (until_at)
            toastSetAside(until_at, zone, async () => {
              if (!(await attend("back_now", questionId))) throw new Error(NOT_TAKEN.back_now);
            });
          if (action === "dismiss") onDismissed();
          else await queries.invalidateQueries({ queryKey: ["task-questions", task.id] });
          refresh();
          return true;
        }),
    );
    if (!done.ok) setProblem(failureWords(done.error, NOT_TAKEN[action]));
    else if (!done.value) setProblem(NOT_TAKEN[action]);
    setBusy(false);
    return done.ok && done.value;
  };
  return (
    <QuestionCard
      task={task}
      chatSessionId={sessionId}
      answer={answer}
      onAnswered={onAnswered}
      canSend={canSend}
      takesWords={takesWords}
      meta={
        task.optional_question_id
          ? task.status === "completed"
            ? "Answer when convenient"
            : "Research continues while you answer"
          : task.parent_id
            ? task.instruction
            : undefined
      }
      inChat={!task.parent_id}
      problem={problem}
      notNow={
        task.optional_question_id || !task.parent_id
          ? undefined
          : {
              press: (question) => void attend("not_now", question),
              dismiss: (question) => void attend("dismiss", question),
              backNow: (question) => void attend("back_now", question),
              busy,
            }
      }
    />
  );
}
