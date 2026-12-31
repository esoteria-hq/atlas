// Needs you: one list of everything that needs the user, read by the Needs you page, Home, the rail
// and ⌘K.
import { useStore } from "@nanostores/react";
import { atom } from "nanostores";
import type {
  ApprovalCard,
  ExecutionCard,
  McpConnectionView,
  TaskView,
} from "../../contract/generated";
import { WAIT_MEANINGS } from "../../contract/generated";
import type { CardPart } from "../store/chat";
import { stuckParts, useApprovals, waitingParts } from "../store/approvals";
import { roughDollars } from "../../shared/money";
import { useToday } from "../lib/use-now";
import { useOutOfReachSince, useReachNow } from "../store/reach";
import { $whyDismissed, leavingNeed } from "../store/dismiss-reasons";
import { $stopping } from "../store/stopping";
import { lostAppOf } from "./lost-app";
import { shortTitle } from "./need-title";
import { type CustomsRead, failedBeforeWords } from "./failed-before-mark";
import { cardGroups, groupOf, groupTitle } from "./card-groups";
import { type Connector, useConnectors } from "./connectors";
import { useCustomMcp } from "./custom-mcp";
import { groupWorth, type CardWorth, worthOf } from "./worth";
import {
  isUrgentAlert,
  liveTasks,
  type NeedingCard,
  needingCardsOf,
  useExecutionCards,
} from "./executions";

export type NeedKind = "yes" | "answer" | "unblock";

/** The `Need.key` currently open on Needs you, so the queue stepper reflects the open item. */
export const $openNeedKey = atom<string | null>(null);
export type NeedWhen = "now" | "today" | "whenever";

export type Need =
  | {
      key: string;
      kind: NeedKind;
      when: NeedWhen;
      /** Atlas's work waits on this and carries on once the user acts. Every such need is under
       * Now, beside what is only urgent: a draft due soon, or news of finished work. */
      stops: boolean;
      at: number;
      from: "approval";
      part: CardPart;
      /** A card group's cards, `part` first: one thing to the user, decided
       * with one press. Absent for a card of its own. */
      group?: CardPart[];
      /** The blocker that holds this failed or waiting card: the key of the lost connection's own
       * card, whose Reconnect is the one fix for both. A held need is counted nowhere. */
      heldBy?: string;
      /**
       * A card returned to waiting after its yes failed: the reminder its row says as its second
       * line.
       */
      reminder?: string;
      leaving?: true;
    }
  | {
      key: string;
      kind: NeedKind;
      when: NeedWhen;
      stops: boolean;
      at: number;
      from: "work";
      work: ExecutionCard;
      heldBy?: undefined;
      /** The card the user just dismissed, kept where it was drawn while its place asks why
       * (store/dismiss-reasons.ts): drawn as the reasons, counted nowhere. */
      leaving?: true;
    };

export const WHENS: readonly NeedWhen[] = ["now", "today", "whenever"];

/** Each group's words on the page: its name and what puts a thing in it (`whenWords`). */
const WHEN_WORDS: Record<NeedWhen, { label: string; why: string }> = {
  now: { label: "Now", why: "can't wait" },
  today: { label: "Today", why: "ready for your yes" },
  whenever: { label: "Whenever", why: "no rush" },
};

/** A group's words: Now says Atlas is stopped only when everything in it stops Atlas. */
export function whenWords(
  when: NeedWhen,
  group: readonly Need[],
): { label: string; why: string; allStop: boolean } {
  const own = group.filter((need) => !need.heldBy && !need.leaving);
  const allStop = own.length > 0 && own.every((need) => need.stops);
  return { ...WHEN_WORDS[when], ...(allStop && { why: "Atlas is stopped" }), allStop };
}

/** What each kind needs, as a notice or a card's eyebrow says it. */
const KIND_WORDS: Record<NeedKind, string> = {
  yes: "Needs your yes",
  answer: "Needs your answer",
  unblock: "Needs you to unblock",
};

/** Urgent news: words Atlas's own work wrote that can't wait. It stops nothing, asks for no yes. */
export const isNews = (need: Need): boolean => need.from === "work" && !need.stops;

/** What a need asks for, in words. */
export const kindWords = (need: Need): string => (isNews(need) ? "Urgent" : KIND_WORDS[need.kind]);

function moreUrgent(a: NeedWhen, b: NeedWhen): NeedWhen {
  return WHENS.indexOf(a) <= WHENS.indexOf(b) ? a : b;
}

function workKind(
  cards: readonly NeedingCard[],
  urgency?: NeedWhen | null,
): { kind: NeedKind; when: NeedWhen } {
  if (cards.includes("question")) return { kind: "answer", when: "now" };
  if (cards.includes("stuck")) return { kind: "unblock", when: "now" };
  return { kind: "unblock", when: urgency ?? "whenever" };
}

const startOfToday = (now: Date) =>
  new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime() / 1000;

/** A waiting card's group: engine urgency when urgent or due today, else drafted today or
 * earlier. */
export function yesWhen(card: Pick<ApprovalCard, "proposed_at" | "urgency">, now: Date): NeedWhen {
  const byAge: NeedWhen = card.proposed_at >= startOfToday(now) ? "today" : "whenever";
  return card.urgency ? moreUrgent(card.urgency, byAge) : byAge;
}

/** A chat task's own wait on the user: a question to answer or a fix only the user can make. Its
 * approval cards are the approval store's; Atlas at work or a hold isn't the user's turn. */
export function chatWaitKind(task: TaskView): NeedKind | null {
  if (task.status !== "waiting" || task.superseded) return null;
  const meaning = WAIT_MEANINGS[task.wait_reason ?? ""];
  if (meaning === "question") return "answer";
  if (meaning === "stuck") return "unblock";
  return null;
}

/** A blocker: Atlas's own card for a lost connection, whose one fix is Reconnect. */
export const isBlocker = (need: Need): need is Extract<Need, { from: "work" }> =>
  need.from === "work" &&
  need.work.origin.kind === "connection" &&
  need.work.stuck?.fix === "connect";

/** Whether the work waits on a yes for a card it made. A task with a card of its own waiting waits
 * on `approval`; one whose helper made the card waits on `children`, as the engine doesn't count a
 * helper that waits on a yes as finished. */
const waitsOnItsCard = (work: ExecutionCard): boolean =>
  liveTasks(work).some(
    (task) =>
      task.status === "waiting" &&
      (task.wait_reason === "approval" || task.wait_reason === "children"),
  );

/** The groups' order, and in Now what stops Atlas before what is only urgent. */
const placeOf = (need: Need): number => WHENS.indexOf(need.when) * 2 + (need.stops ? 0 : 1);

function holderOf(
  part: CardPart,
  blockers: readonly Extract<Need, { from: "work" }>[],
  connectors: readonly Connector[],
  customs: readonly McpConnectionView[],
): string | undefined {
  if (!blockers.length) return undefined;
  const lost = lostAppOf(part.card, connectors, customs);
  if (lost?.fix !== "Reconnect") return undefined;
  const holders = blockers.filter(
    (blocker) =>
      blocker.work.stuck?.fix === "connect" &&
      blocker.work.stuck.connector === lost.app.connector &&
      blocker.work.origin.id === lost.app.id,
  );
  return holders.length === 1 ? holders[0]?.key : undefined;
}

/** The counts every place says, made here alone: `stops`, what stops Atlas; `now`, everything under
 * Now, which is those and what is only urgent; and `all`, every thing that needs the user once (a
 * held card is part of its blocker). */
export function needCounts(items: readonly Need[]): { stops: number; now: number; all: number } {
  let stops = 0;
  let now = 0;
  let all = 0;
  for (const need of items) {
    if (need.heldBy || need.leaving) continue;
    all += 1;
    if (need.when === "now") now += 1;
    if (need.stops) stops += 1;
  }
  return { stops, now, all };
}

/** What waits on the user, in the one wording every page says it: "5 blocked · 27 to approve". A
 * page that is one area or one person counts its own needs and says them the same way. */
export function waitingWords({
  stops,
  all,
  news = 0,
}: {
  stops: number;
  all: number;
  /** Of them, urgent news: it stops nothing and asks for no yes. */
  news?: number;
}): string {
  const ready = all - stops - news;
  return [
    stops > 0 && `${stops} blocked`,
    news > 0 && `${news} urgent`,
    ready > 0 && `${ready} to approve`,
  ]
    .filter(Boolean)
    .join(" · ");
}

/** The connections whose loss has its own card in the list, which no other place says again. */
export function blockedConnections(items: readonly Need[]): Set<string> {
  return new Set(items.filter(isBlocker).map((need) => need.work.origin.id));
}

/** Everything that needs the user, from what the window reads: the groups' order, then what holds
 * Atlas up first, then the cards that end by noon tomorrow, then the most money, the soonest end
 * and the newest; a held card straight after its blocker. */
export function needsOf({
  waiting,
  stuck,
  works,
  connectors = [],
  customs = [],
  now,
  connectorsReadAt = now.getTime() / 1000,
  customsReadAt = connectorsReadAt,
  leaving = null,
}: {
  waiting: readonly CardPart[];
  stuck: readonly CardPart[];
  works: readonly ExecutionCard[];
  /** The connections the engine lists, for which lost connection holds a failed card. */
  connectors?: readonly Connector[];
  /** The custom connections, which hold a card through one of them the same way. */
  customs?: readonly McpConnectionView[];
  now: Date;
  /** When `connectors` were read, in seconds: a returned card says its app is back only from a
   * read made after it came back. */
  connectorsReadAt?: number;
  /** When `customs` were read, in seconds, the same way. */
  customsReadAt?: number;
  /** The card the user just dismissed, as it was drawn: it takes the place of an entry with its
   * key, or is added, and the one sort puts it where it stood. A listed approval card whose
   * Dismiss was refused (its `problem`) stays itself. */
  leaving?: Need | null;
}): Need[] {
  const items: Need[] = [];
  for (const work of works) {
    const cards = needingCardsOf(work);
    const urgent = !cards.length && isUrgentAlert(work);
    if (!cards.length && !urgent) continue;
    items.push({
      key: `work:${work.id}`,
      ...(cards.length
        ? workKind(cards, work.urgency)
        : { kind: "unblock" as const, when: "now" as const }),
      stops: cards.length > 0,
      at: work.scheduled_at,
      from: "work",
      work,
    });
  }
  const blockers = items.filter(isBlocker);
  for (const part of stuck) {
    const heldBy = holderOf(part, blockers, connectors, customs);
    items.push({
      key: `card:${part.card.id}`,
      kind: "unblock",
      when: "now",
      stops: true,
      at: part.card.proposed_at,
      from: "approval",
      part,
      ...(heldBy && { heldBy }),
    });
  }
  const parked = new Set(works.filter(waitsOnItsCard).map((work) => work.id));
  const workUrgency = new Map(
    works
      .filter((work): work is ExecutionCard & { urgency: NeedWhen } => !!work.urgency)
      .map((work) => [work.id, work.urgency]),
  );
  const heldWaiting = new Map<CardPart, string>();
  for (const part of waiting) {
    const heldBy = holderOf(part, blockers, connectors, customs);
    if (heldBy) heldWaiting.set(part, heldBy);
  }
  const groups = cardGroups(waiting.filter((part) => !heldWaiting.has(part)));
  for (const part of waiting) {
    const heldBy = heldWaiting.get(part);
    const group = heldBy ? undefined : groupOf(groups, part);
    if (group && group[0] !== part) continue;
    const blockerWhen = heldBy && blockers.find((blocker) => blocker.key === heldBy)?.when;
    const members = group ?? [part];
    const memberWhen = members.reduce<NeedWhen>((best, each) => {
      const cardWhen = yesWhen(each.card, now);
      const ownerWhen = each.card.execution_id
        ? workUrgency.get(each.card.execution_id)
        : undefined;
      return moreUrgent(best, ownerWhen ? moreUrgent(cardWhen, ownerWhen) : cardWhen);
    }, "whenever");
    const stops = members.some(
      (each) => !!each.card.execution_id && parked.has(each.card.execution_id),
    );
    items.push({
      key: `card:${part.card.id}`,
      kind: "yes",
      when: blockerWhen || (stops ? "now" : memberWhen),
      stops,
      at: part.card.proposed_at,
      from: "approval",
      part,
      ...(group && { group }),
      ...(heldBy && { heldBy }),
      ...reminderOf(part, connectors, connectorsReadAt, {
        connections: customs,
        readAt: customsReadAt,
      }),
    });
  }
  if (leaving) {
    const at = items.findIndex((need) => need.key === leaving.key);
    const listed = items[at];
    const refused = listed?.from === "approval" && !!listed.part.problem;
    if (!refused)
      items.splice(at < 0 ? items.length : at, at < 0 ? 0 : 1, { ...leaving, leaving: true });
  }
  const soon = endOfNextMorning(now);
  const order = (need: Need) =>
    WHENS.indexOf(need.when) * 10 +
    (need.kind === "yes" ? 2 : 0) +
    (needEnds(need) <= soon ? 0 : 1);
  const sorted = items.sort(
    (a, b) =>
      placeOf(a) - placeOf(b) ||
      order(a) - order(b) ||
      needDollars(b) - needDollars(a) ||
      sooner(needEnds(a), needEnds(b)) ||
      b.at - a.at ||
      a.key.localeCompare(b.key),
  );
  const held = sorted.filter((need) => need.heldBy);
  if (!held.length) return sorted;
  return sorted.flatMap((need) =>
    need.heldBy ? [] : [need, ...held.filter((each) => each.heldBy === need.key)],
  );
}

/** The figure a need's row shows and the sort counts: a card group's total (`groupWorth`), never
 * its first card's alone, else the card's own; none for Atlas's own work. */
export function needWorth(need: Need): CardWorth | undefined {
  if (need.from !== "approval") return undefined;
  return need.group ? groupWorth(need.group.map((part) => part.card)) : worthOf(need.part.card);
}

/** About how many dollars a need is worth, only to put the most money first. */
function needDollars(need: Need): number {
  const worth = needWorth(need);
  if (!worth) return 0;
  if (worth.other) return roughDollars(worth.other.amount, worth.other.currency);
  return worth.inPlay === undefined ? worth.usd : (worth.inPlay ?? worth.usd);
}

/** When a card waiting on a yes leaves the list if the user does nothing, in seconds: a card
 * group's soonest, and Infinity for one with no end of its own (`CardEnd`). Atlas's own work has
 * none here: its questions leave at the end of the working day, which `ends` doesn't say. */
function needEnds(need: Need): number {
  if (need.from === "work") return Infinity;
  return Math.min(...(need.group ?? [need.part]).map((part) => part.card.ends?.at ?? Infinity));
}

const sooner = (a: number, b: number) => (a === b ? 0 : a - b);

/** Noon tomorrow, in seconds. What ends by then goes before what can wait: the user may not be
 * back before it lapses (evals/needs-you). A time of day, so the order holds still all day. */
const endOfNextMorning = (now: Date) =>
  new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1, 12).getTime() / 1000;

/** The figures a need puts in play, for the page's line: each card of a group, else its own. */
export function needWorths(need: Need): (CardWorth | undefined)[] {
  if (need.from !== "approval") return [];
  return (need.group ?? [need.part]).map((part) => worthOf(part.card));
}

function reminderOf(
  part: CardPart,
  connectors: readonly Connector[],
  readAt: number,
  customs: CustomsRead,
): { reminder?: string } {
  const lost = lostAppOf(part.card, connectors, customs.connections);
  const waitsOn = lost?.fix === "Reconnect" ? lost.app.name : null;
  const reminder = failedBeforeWords(part.card, connectors, { readAt, waitsOn, customs });
  return reminder ? { reminder } : {};
}

/** Everything that needs the user, read live, whether both its lists have been read, and whether
 * one failed with nothing read before (`failed`): a failed read is not an empty one. */
export function useNeeds(): {
  /** What needs the user: what every count, sentence, badge and menu reads. */
  items: Need[];
  /** What a list of cards draws: `items`, with the card the user just dismissed kept in its
   * place while it asks why. Only the lists read it, never a count. */
  shown: Need[];
  bothListsRead: boolean;
  failed: boolean;
  /** Once both reads are in: since when the latest refresh has been failing with no read
   * succeeding; null while both last succeeded. */
  failingSince: number | null;
  /** Reads both again: what a failed line's Try again runs. */
  retry: () => void;
  /** A read is in flight: a failed line's Try again greys while it runs. */
  busy: boolean;
} {
  const approvals = useApprovals();
  const state = useStore(approvals.$approvals);
  const read = useExecutionCards();
  const connectorsRead = useConnectors();
  const connectors = connectorsRead.data?.connectors;
  const customsRead = useCustomMcp();
  const customs = customsRead.data?.connections;
  const today = useToday();
  // On its own line: read inside the list's making, React's compiler couldn't keep the list between
  // draws.
  const asked = useStore($whyDismissed);
  const leaving = leavingNeed(asked);
  const stopping = useStore($stopping);
  const works = read.data?.cards ?? [];
  const shown = needsOf({
    waiting: waitingParts(state),
    stuck: stuckParts(state),
    works: stopping.size > 0 ? works.filter((work) => !stopping.has(work.id)) : works,
    ...(connectors !== undefined ? { connectors } : {}),
    ...(customs !== undefined ? { customs } : {}),
    now: today,
    connectorsReadAt: connectorsRead.dataUpdatedAt / 1000,
    customsReadAt: customsRead.dataUpdatedAt / 1000,
    leaving,
  });
  const items = leaving ? shown.filter((need) => !need.leaving) : shown;
  const bothListsRead = state.loaded && read.data !== undefined;
  const reached = useReachNow() === "open";
  const outSince = useOutOfReachSince();
  const since = [
    read.isError ? read.dataUpdatedAt : null,
    state.refreshFailedAt ?? null,
    state.copiedAt ?? null,
    outSince,
  ].filter((at): at is number => at !== null);
  return {
    items,
    shown,
    bothListsRead,
    failed: reached && !bothListsRead && (read.isError || !!state.failed),
    failingSince: bothListsRead && since.length ? Math.min(...since) : null,
    retry: () => {
      approvals.refresh();
      void read.refetch();
    },
    busy: read.isFetching || !!state.reading,
  };
}

/** What a row says: its whole title, by which it is named and found, the short one it shows, and
 * the line under it. */
export function needWords(need: Need): {
  title: string;
  short: string;
  line: string;
  detail: string | null;
} {
  if (need.from === "approval") {
    const card = need.part.card;
    return {
      title: need.group ? groupTitle(need.group) : card.row_title || card.heading || card.summary,
      short: need.group ? groupTitle(need.group) : shortTitle(card),
      detail: need.group ? null : (card.row_detail ?? null),
      line:
        need.kind === "unblock"
          ? ((card.lifecycle.status === "failed" ? card.lifecycle.stopped_on : null) ??
            "Its yes didn't go. Nothing was sent.")
          : need.reminder
            ? need.reminder
            : card.body.kind === "finance.buy" && card.body.purchase.provider === "link"
              ? "You allow it in Link on your phone"
              : "",
    };
  }
  return { title: need.work.title, short: need.work.title, line: "", detail: null };
}

/** How many things need the user, each once: the rail, ⌘K, Home and Needs you say the same
 * number. */
export function useNeedingCount(): number {
  return needCounts(useNeeds().items).all;
}
