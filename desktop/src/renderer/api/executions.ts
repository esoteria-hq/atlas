// The work behind Atlas cards (the engine's execution cards), read for the pages and the rail, and
// which cards each piece of work makes: a stuck card, a routine change, a
// question (or a step to check, a sign-in, a check-in) while one of its tasks waits on the rep,
// and a result card once it has something for the rep to know. Its approval cards are the
// approval store's, each on its own.
import { keepPreviousData, queryOptions, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import type { EngineClient } from "../../shared/engine-client";
import { followed } from "./followed-pages";
import { retryDelay } from "./read-again";
import { useReachNow } from "../store/reach";
import {
  type ApprovalCard,
  type ExecutionCard,
  type HistoryMessage,
  type TaskView,
  WAIT_MEANINGS,
} from "../../contract/generated";
import { useEngine } from "./engine-context";

/** The query keys a card's Not now, Dismiss, fix and Bring back read again. */
export const EXECUTIONS = ["executions"];
export const DISMISSED = ["dismissed-cards"];

export function useExecutionCards() {
  const engine = useEngine();
  const open = useReachNow() === "open";
  return useQuery({ ...executionCardsQuery(engine), enabled: open });
}

function followedWithRetry<Q extends { state: { status: string; fetchFailureCount: number } }>(
  options: ReturnType<typeof followed<Q>>,
) {
  return {
    ...options,
    refetchInterval: (query: Q) => {
      const every = options.refetchInterval(query);
      if (query.state.status !== "error") return every;
      const later = retryDelay(query.state.fetchFailureCount);
      return every === false ? later : Math.min(every, later);
    },
  };
}

/** Each card with its discussion's newest exchange only, and only its live follow-ups; an opened
 * card reads the rest (`useDiscussion`). */
export const executionCardsQuery = (engine: EngineClient) =>
  queryOptions({
    queryKey: EXECUTIONS,
    queryFn: () =>
      engine.requestNewer("execution.list", { discussion: "newest", followups: "live" }, {}),
    retryOnMount: false,
    ...followedWithRetry(followed("cards", 1000)),
  });

/** An opened card's discussion: the earlier messages the list left out, read whole, then the list's
 * newest exchange; what the card showed stays while a newer read comes, so it never falls back. */
export function useDiscussion(work: ExecutionCard) {
  const engine = useEngine();
  const listed = work.discussion ?? [];
  const leftOut = work.discussion_left_out ?? 0;
  const [seen, setSeen] = useState<readonly HistoryMessage[]>(listed);
  if (listed.some((message) => seen.find((was) => was.id === message.id)?.text !== message.text))
    setSeen([...seen.filter((was) => !listed.some((message) => message.id === was.id)), ...listed]);
  const read = useQuery({
    queryKey: ["execution", work.id, "discussion", leftOut],
    queryFn: () => engine.request("execution.get", { task_id: work.id }),
    enabled: leftOut > 0,
    placeholderData: keepPreviousData,
    staleTime: Infinity,
  });
  const first = listed[0]?.id ?? Infinity;
  const known = new Map<number, HistoryMessage>();
  for (const message of [...seen, ...(read.data?.card.discussion ?? [])])
    if (message.id < first) known.set(message.id, message);
  const earlier = leftOut ? [...known.values()].sort((a, b) => a.id - b.id) : [];
  return {
    messages: [...earlier, ...listed],
    missing: Math.max(leftOut - earlier.length, 0),
    failed: read.isError,
    retry: () => void read.refetch(),
  };
}

/** The cards the user dismissed, newest first. */
export function useDismissedCards() {
  const engine = useEngine();
  return useQuery({ queryKey: DISMISSED, queryFn: () => engine.request("trail.dismissed", {}) });
}

const meaningOf = (wait: string | null | undefined) => WAIT_MEANINGS[wait ?? ""];
/** Waits whose continuing is trying the work again: connecting an app, or the work itself. */
export const STUCK_WAITS = new Set(["connect", "try-again", "blocked"]);
const FINISHED = new Set(["completed", "failed", "stopped"]);

/** The work's tasks still going: its own and its follow-ups'. */
export function liveTasks(work: ExecutionCard): TaskView[] {
  return [work.task, ...(work.followups ?? [])].filter(
    (task) => !task.superseded && (task === work.task || !FINISHED.has(task.status)),
  );
}

/** Whether a task waits on the user, as its own question or stuck card: not Atlas at work, held,
 * an approval, or a pause the work's stuck card says. */
export function waitsOnRep(task: TaskView, work?: ExecutionCard): boolean {
  const wait = task.wait_reason ?? "";
  const meaning = meaningOf(wait);
  return (
    task.status === "waiting" &&
    !task.superseded &&
    meaning !== "working" &&
    meaning !== "held" &&
    meaning !== "approval" &&
    !(work?.stuck_reason && meaning === "stuck" && wait !== "sign-in")
  );
}

/** A card that needs the user, its approval cards aside: a question (or a step to check), or a
 * stuck card (or a sign-in, a check-in). */
export type NeedingCard = "question" | "stuck";

/** The cards that need the user the work makes: its stuck card, and what one of its tasks (or a
 * helper's) waits on. */
export function needingCardsOf(work: ExecutionCard): NeedingCard[] {
  const cards: NeedingCard[] = [];
  if (work.stuck_reason) cards.push("stuck");
  const waits = liveTasks(work)
    .filter((task) => waitsOnRep(task, work))
    .map((task) => task.wait_reason ?? "");
  const reviewing = (work.reviews ?? []).some((review) => review.status === "pending");
  if (waits.some((wait) => meaningOf(wait) === "question")) cards.push("question");
  else if (waits.length) cards.push("stuck");
  else if (work.needs_you && !cards.length && !reviewing) cards.push("question");
  return cards;
}

/** The work that makes cards needing the user, and those cards' kinds, one each. */
export function needingCards(works: ExecutionCard[]) {
  const needing = works.filter((work) => needingCardsOf(work).length > 0);
  const cards = needing.flatMap(needingCardsOf);
  return { needing, cards, count: cards.length };
}

/** The words of the work's result card, or null while it has none: never while the work is stuck
 * or waits on the user for anything but an approval card, and never for a brief. */
export function resultWords(work: ExecutionCard): string | null {
  if (needingCardsOf(work).length) return null;
  if (isBrief(work.routine_id)) return null;
  if (work.communication) return work.communication;
  return work.origin.kind === "routine" && work.task.status === "completed" && work.task.result
    ? work.task.result
    : null;
}

/** Whether the routine (a card's work's, a routine's own) is one of the built-in briefs (morning,
 * pre-meeting, write-up). */
export const isBrief = (routineId: string | null | undefined) => !!routineId?.startsWith("brief:");

const ACTED = new Set(["sending", "sent", "dismissed"]);

const actedOn = (work: ExecutionCard) =>
  !!work.reviews?.length && work.reviews.every((review) => ACTED.has(review.status));

/** An urgent completed finding (for example a failed renewal or imminent deadline) that should
 * surface in Needs you under Stopping Atlas instead of sitting passively on Home. */
export function isUrgentAlert(work: ExecutionCard): boolean {
  return (
    work.urgency === "now" &&
    !work.status_card &&
    !work.dismissed &&
    !work.set_aside_until &&
    resultWords(work) !== null &&
    !actedOn(work)
  );
}

/** Home's result cards: the work with one the user hasn't acted on, newest first. */
export const resultsOf = (works: ExecutionCard[]) =>
  works
    .filter((work) => resultWords(work) !== null && !actedOn(work))
    .sort((a, b) => b.scheduled_at - a.scheduled_at);

/** The work that prepared an approval card, for its about line; null for one from a chat. */
export function workOf(works: ExecutionCard[]) {
  const byId = new Map(works.map((work) => [work.id, work]));
  return (card: ApprovalCard) => (card.execution_id ? (byId.get(card.execution_id) ?? null) : null);
}

/** Whether the card and every follow-up on it have finished: nothing on it moves by itself. */
export function executionSettled(card?: ExecutionCard): boolean {
  return (
    !!card && [card.task, ...(card.followups ?? [])].every((task) => FINISHED.has(task.status))
  );
}
