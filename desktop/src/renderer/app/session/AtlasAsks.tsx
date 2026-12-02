// Required chat questions sit in the reply that waits for them. Optional refinements live in
// a stable place after the replies so independent research cannot discard an answer draft or
// uploaded files. Exact answers carry their exact task and question through task.answer, with the
// answer to each question. An answered question stays as its settled line (`SettledAsks`) in the
// reply whose step asked it, else in the newest reply: the engine keeps it (`task.answered`), so
// it outlives a reload. A question dismissed in this window stays where it was asked, for this
// window only.
import { answerOf, failureWords } from "../../api";
import { attempt } from "../../lib/attempt";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { useStore } from "@nanostores/react";
import { atom, type WritableAtom } from "nanostores";
import type { EngineClient } from "../../api";
import { useState } from "react";
import type { ChatQuestionAnswer, TaskView } from "../../../contract/generated";
import { refreshQuestionAnswer } from "../../store/question-answers";
import { useEngine } from "../../api/engine-context";
import { kept } from "../../api/page-copy";
import { useRepZone } from "../../api/settings";
import { toastSetAside } from "../cards/set-aside-toast";
import { type Answer, AnsweredQuestionCard, QuestionCard } from "../cards/QuestionCard";
import { useTasks, waitsOnAnswer } from "./use-tasks";

const COULD_NOT = "Atlas couldn't take your answer. Try again in a moment.";
/** Why the press didn't take, by what it asked. */
const NOT_TAKEN = {
  not_now: "Atlas couldn't set this question aside. Try again in a moment.",
  dismiss: "Atlas couldn't set this question aside. Try again in a moment.",
  back_now: "Atlas couldn't bring this question back. Try again in a moment.",
} as const;

/** A chat's question the user dismissed in this window: the task as it asked, and the reply it
 * sat in when dismissed (null: after the thread). */
interface DismissedAsk {
  key: string;
  task: TaskView;
  under: string | null;
}

/** Each engine's dismissed questions: another profile's never show. */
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

const answeredKey = (sessionId: string | null) => ["answered-questions", sessionId];

/** The chat's answered questions as the engine keeps them, read again on reconnect. Kept
 * (ESO-484): an answered question's settled line came 0.35 s after its chat at a relaunch. */
function useAnswered(sessionId: string | null): readonly ChatQuestionAnswer[] {
  const engine = useEngine();
  const queries = useQueryClient();
  const read = useQuery({
    // Written out, so the page copy's shapes (scripts/copy-shapes.ts) find it.
    queryKey: ["answered-questions", sessionId],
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

/** Whether the question `task` waits on is one the user answered already (the task list not yet
 * read again): answered since the task last changed. */
const answeredNow = (task: TaskView, answered: readonly ChatQuestionAnswer[]) =>
  answered.some((each) => each.task_id === task.id && each.answered_at >= task.updated_at);

/** One question as asked: a new question from the same task is a new card. */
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
  /** A run is going in this window (its reply streams): its required questions wait. Not the turn
   * at work, which a parent waiting on its helpers is while a helper's question is the user's. */
  running: boolean;
  /** A message can go now. */
  canSend: boolean;
  /** The reply these cards sit in, where a settled one stays; null after the thread. */
  under: string | null;
}) {
  const read = useTasks({ sessionId, running });
  const $dismissed = useDismissed();
  const dismissed = useStore($dismissed);
  const answered = useAnswered(sessionId);
  const waiting = (read.data?.tasks ?? [])
    .filter((task) => (optional ? !!task.optional_question_id : waitsOnAnswer(task)))
    .filter((task) => !running || !!task.optional_question_id)
    .filter((task) => !dismissed.some((each) => each.key === askOf(task)))
    .filter((task) => !answeredNow(task, answered));
  if (waiting.length === 0) return null;
  return (
    <>
      {waiting.map((task) => (
        <TaskAsks
          key={askOf(task)}
          task={task}
          canSend={canSend}
          refresh={() => void read.refetch()}
          takesWords={waiting.length === 1}
          onDismissed={() => dismiss($dismissed, { key: askOf(task), task, under })}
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

/** The settled questions that stay in reply `replyId` (null: after the thread): an answered one
 * in the reply whose step asked it, a dismissed one in the reply it sat in; when `replyId` is
 * `home` (the newest reply, or after the thread), those whose reply doesn't show (a helper's
 * question, asked by a step no reply shows, among them). */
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
  const answered = useAnswered(sessionId).filter(
    (each) =>
      (replies.find((reply) => reply.callIds.includes(each.question_id))?.id ?? home) === replyId,
  );
  const dismissed = useStore(useDismissed()).filter(
    (ask) =>
      ask.task.session_id === sessionId &&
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
        <QuestionCard key={ask.key} task={ask.task} answer={async () => false} settled />
      ))}
    </>
  );
}

function TaskAsks({
  task,
  canSend,
  refresh,
  takesWords,
  onDismissed,
}: {
  task: TaskView;
  canSend: boolean;
  refresh: () => void;
  takesWords: boolean;
  /** Dismissed: it stays as its settled line in this window. */
  onDismissed: () => void;
}) {
  const engine = useEngine();
  const queries = useQueryClient();
  const zone = useRepZone();
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const answer: Answer = async ({ text, by, questionId, fileIds, answers }) => {
    setProblem(null);
    const sent = await attempt(
      engine
        .once("task.answer", {
          task_id: task.id,
          text,
          question_id: questionId,
          ...(by === "spoken" ? { by } : {}),
          ...(fileIds.length ? { file_ids: [...fileIds] } : {}),
          ...(answers.length ? { answers: [...answers] } : {}),
        })
        .then(answerOf),
    );
    const taken = sent.ok && sent.value.accepted;
    // Its settled line is the engine's record of it, read again with the task.
    if (taken) refreshQuestionAnswer(engine, task.session_id, task.id);
    else setProblem(sent.ok ? COULD_NOT : failureWords(sent.error, COULD_NOT));
    refresh();
    return taken;
  };
  /** Whether the engine took it; why not, on the card. */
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
          question_id: questionId,
        })
        .then(answerOf)
        .then(async ({ accepted, until_at }) => {
          if (!accepted) return false;
          if (until_at)
            toastSetAside(until_at, zone, async () => {
              if (!(await attend("back_now", questionId))) throw new Error(NOT_TAKEN.back_now);
            });
          // A dismissed question keeps the words it was read with (its stopped run asks nothing
          // now); one set aside reads that it is, and comes back at its morning.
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
      answer={answer}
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
      // The chat's own question has Grok Bot's Dismiss alone (`QuestionCard`'s): Atlas carries on
      // without an answer. A helper job's keeps Not now and Dismiss, which stops that work.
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
