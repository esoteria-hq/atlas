// The work behind Atlas cards (the engine's execution cards), read for the pages and the rail, and
// which cards each piece of work makes (GLOSSARY: Atlas card): a stuck card, a routine change, a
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
  // R180, re-keyed at the merge to main's reach (R2): a read refused because Atlas is out of reach
  // is not a failed read. The list is read only while this window reaches Atlas (`useReachNow`,
  // main's one reach state with this window's own socket), as the approvals store reads its own on
  // an open socket, so `isError` means a read answered with an error, or past its limit, while
  // Atlas was reached.
  const open = useReachNow() === "open";
  return useQuery({ ...executionCardsQuery(engine), enabled: open });
}

/** A followed page's read reads again only when the engine names the page, so a read that failed
 * would wait for the next naming: while its last read failed it is tried again with backoff
 * (`retryDelay`), as the approvals store tries its list (R2, R176). */
function followedWithRetry<Q extends { state: { status: string; fetchFailureCount: number } }>(
  options: ReturnType<typeof followed<Q>>,
) {
  return {
    ...options,
    refetchInterval: (query: Q) => {
      const every = options.refetchInterval(query);
      if (query.state.status !== "error") return every;
      const later = retryDelay(query.state.fetchFailureCount);
      // Read on a timer (not followed): never slower than that timer.
      return every === false ? later : Math.min(every, later);
    },
  };
}

/** Each card with its discussion's newest exchange only, as T3 Code caps its first loads: the
 * whole of a long one was most of what the list sent; an opened card reads the rest
 * (`useDiscussion`). Of its follow-ups, only the live ones (each still going and the newest): a
 * card draws nothing of a finished one but whether the newest is (`liveTasks`,
 * `executionSettled`, ResultCard's working line). */
export const executionCardsQuery = (engine: EngineClient) =>
  queryOptions({
    queryKey: EXECUTIONS,
    queryFn: () =>
      engine.requestNewer("execution.list", { discussion: "newest", followups: "live" }, {}),
    // R144: a failed read is tried again, never once more for every card that mounts under it:
    // Needs you draws what it still holds under a failed read, and each of those cards reads this
    // list (a storm of ~1,300 reads a second in the tests, the page never drawn).
    retryOnMount: false,
    ...followedWithRetry(followed("cards", 1000)),
  });

/** An opened card's discussion: the earlier messages the list left out
 * (`discussion_left_out`), read whole with `execution.get`, then the list's newest exchange,
 * which stays the list's so a question answered meanwhile shows at once. What the card already
 * showed stays while a newer exchange's read comes (the exchange a new question pushed out of the
 * list among it), so an opened card never falls back to less; `missing` counts what is still
 * being read. */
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
    // What came before the newest exchange doesn't change; a new exchange is a new key.
    staleTime: Infinity,
  });
  const first = listed[0]?.id ?? Infinity;
  // By id, the whole read over what the card showed before.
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

/** The cards the rep dismissed, newest first (`trail.dismissed`). */
export function useDismissedCards() {
  const engine = useEngine();
  return useQuery({ queryKey: DISMISSED, queryFn: () => engine.request("trail.dismissed", {}) });
}

/** What a wait means for the rep, as the engine's one table says (atlas/store/waits.py). */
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

/** Whether a task waits on the rep, as its own question or stuck card: not Atlas at work, held,
 * an approval (its own card), or a pause the work's stuck card says (every stuck wait but a
 * sign-in, whose fix is the task's own Take over). */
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
  // The engine says it needs the rep and nothing here says why: a helper's question.
  else if (work.needs_you && !cards.length && !reviewing) cards.push("question");
  return cards;
}

/** The work that makes cards needing the rep, and those cards' kinds, one each. */
export function needingCards(works: ExecutionCard[]) {
  const needing = works.filter((work) => needingCardsOf(work).length > 0);
  const cards = needing.flatMap(needingCardsOf);
  return { needing, cards, count: cards.length };
}

/** The words of the work's result card, or null while it has none: Atlas's message, or a
 * routine's finished result when Atlas wrote none; never while the work is stuck or waits on the
 * rep for anything but an approval card, and never for a brief, which is a document (Home's "Atlas
 * wrote" and Documents, whose reader opens its meeting). */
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

/** The approval cards' ends that mean the rep acted on them: sent (or going) or dismissed. */
const ACTED = new Set(["sending", "sent", "dismissed"]);

/** Whether the rep acted on every approval card the work prepared: its result leaves Home
 * (card-system decision 5), as its words were about those cards ("The intro waits for your Send",
 * live 2026-10-20) and would read stale. A failed send is still the rep's to deal with; a notice
 * still opens the result on Approvals. */
const actedOn = (work: ExecutionCard) =>
  !!work.reviews?.length && work.reviews.every((review) => ACTED.has(review.status));

/** Home's result cards: the work with one the rep hasn't acted on, newest first. */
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
