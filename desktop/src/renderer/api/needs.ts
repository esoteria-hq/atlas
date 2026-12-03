// Needs you (ESO-101, decision D1): one list of everything that needs the user,
// wherever it was asked, read by the Needs you page, Home, the rail's count and ⌘K so they always
// say the same thing. Each item is one of three kinds, said from the user's side:
// - yes: an exact action is ready (an approval card waiting: Send, Book, Post, Pay);
// - answer: Atlas needs a fact or a choice to keep going (a question, "did it go through?");
// - unblock: Atlas is stuck on something only the user can do (sign in, connect, take over, try
//   again, a card whose yes failed, a change its routine proposed).
// Tells (what Atlas only says) are never here: they never count (D2); they are on What Atlas did
// (trail/TrailPage.tsx).
// And by who's waiting, the groups the page draws (D4):
// - now: Atlas's work is paused on the user (every answer and unblock);
// - today: a yes proposed today;
// - whenever: an older yes, or a routine's proposed change to itself.
// An engine `urgency` on the card (ESO-101's engine ask) will take precedence once it is served.
// A chat's own cards, questions and stuck waits are never here: chat is the reactive part, and
// what it waits on is in the chat itself and bold in the rail (the user, 2026-11-06). Needs you is
// Atlas's own work's: its wake-ups, its round and the user's routines.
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
import { useOutOfReachSince, useReachNow } from "../store/reach";
import { $whyDismissed, leavingNeed } from "../store/dismiss-reasons";
import { lostAppOf } from "../app/approvals/lost-app";
import { type CustomsRead, failedBeforeWords } from "../app/approvals/failed-before-mark";
import { cardGroups, groupOf, groupTitle } from "./card-groups";
import { type Connector, useConnectors } from "./connectors";
import { useCustomMcp } from "./custom-mcp";
import { groupWorth, type Worth, worthOf } from "./worth";
import { liveTasks, type NeedingCard, needingCardsOf, useExecutionCards } from "./executions";

export type NeedKind = "yes" | "answer" | "unblock";

/** The approval card open on Needs you or Home now, if one is: "Show me the next one" moves on
 * from it (app/needs). */
export const $openNeed = atom<string | null>(null);
export type NeedWhen = "now" | "today" | "whenever";

export type Need =
  | {
      key: string;
      kind: NeedKind;
      when: NeedWhen;
      at: number;
      from: "approval";
      part: CardPart;
      /** A card group's cards (GLOSSARY: Card group), `part` first: one thing to the user, decided
       * with one press. Absent for a card of its own. */
      group?: CardPart[];
      /** The blocker that holds this failed or waiting card (R70, V17): the key of the lost
       * connection's own card, whose Reconnect is the one fix for both. A held need is drawn under
       * its blocker, in no group, and is counted nowhere. */
      heldBy?: string;
      /** A card returned to waiting after its yes failed (V18, FIX-SPEC-QUEUE Q3): the reminder
       * its row says as its second line. */
      reminder?: string;
      leaving?: true;
    }
  | {
      key: string;
      kind: NeedKind;
      when: NeedWhen;
      at: number;
      from: "work";
      work: ExecutionCard;
      heldBy?: undefined;
      /** The card the user just dismissed, kept where it was drawn while its place asks why
       * (store/dismiss-reasons.ts): drawn as the reasons, counted nowhere. */
      leaving?: true;
    };

export const WHENS: readonly NeedWhen[] = ["now", "today", "whenever"];

/** Each group's words on the page: its name and what puts a thing in it. */
export const WHEN_WORDS: Record<NeedWhen, { label: string; why: string }> = {
  now: { label: "Now", why: "Atlas is stopped" },
  today: { label: "Today", why: "ready for your yes" },
  whenever: { label: "Whenever", why: "no rush" },
};

/** What each kind needs, as a notice or a card's eyebrow says it. */
export const KIND_WORDS: Record<NeedKind, string> = {
  yes: "Needs your yes",
  answer: "Needs your answer",
  unblock: "Needs you to unblock",
};

/** The work's one row: its first card that needs the user decides its kind. */
function workKind(cards: readonly NeedingCard[]): { kind: NeedKind; when: NeedWhen } {
  if (cards.includes("question")) return { kind: "answer", when: "now" };
  if (cards.includes("stuck")) return { kind: "unblock", when: "now" };
  return { kind: "unblock", when: "whenever" };
}

const startOfToday = (now: Date) =>
  new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime() / 1000;

/** A waiting card's group: drafted today, or earlier. */
export function yesWhen(card: Pick<ApprovalCard, "proposed_at">, now = new Date()): NeedWhen {
  return card.proposed_at >= startOfToday(now) ? "today" : "whenever";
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

/** A blocker (R70): Atlas's own card for a lost connection, whose one fix is Reconnect. The engine
 * makes it "the one notice for every run waiting on it" (atlas/store/lost_access.py). */
export const isBlocker = (need: Need): need is Extract<Need, { from: "work" }> =>
  need.from === "work" &&
  need.work.origin.kind === "connection" &&
  need.work.stuck_fix === "connect";

/** The blocker that holds an approval card, failed or waiting, by its key: the card's lost app is
 * the blocker's connection (Reconnect), by connector and by the engine's connection id, which a
 * tile carries as `id` (a connection's tile is keyed by the connection), as a custom connection
 * does. Two blockers on one connection hold it in neither. */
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
      blocker.work.stuck_connector === lost.app.connector && blocker.work.origin.id === lost.app.id,
  );
  return holders.length === 1 ? holders[0]?.key : undefined;
}

/** The two counts every place says (R70), made here alone: `stops`, what stops Atlas (Now, not
 * held), and `all`, every thing that needs the user once (a held card is part of its blocker).
 * The Needs you line, the Now label, the rail's badge and name, Home's sentence and `All N`, the
 * Dock and ⌘K read it. */
export function needCounts(items: readonly Need[]): { stops: number; all: number } {
  let stops = 0;
  let all = 0;
  for (const need of items) {
    if (need.heldBy || need.leaving) continue;
    all += 1;
    if (need.when === "now") stops += 1;
  }
  return { stops, all };
}

/** The connections whose loss has its own card in the list (R70): the rail's Connectors badge
 * and the top bar's lost line on Needs you do not say that loss again. */
export function blockedConnections(items: readonly Need[]): Set<string> {
  return new Set(items.filter(isBlocker).map((need) => need.work.origin.id));
}

/** Everything that needs the user, from what the window reads: the groups' order, then within a
 * group what holds Atlas up first, then the newest; a held card straight after its blocker (R70).
 * Pure, for the tests. */
export function needsOf({
  waiting,
  stuck,
  works,
  connectors = [],
  customs = [],
  now = new Date(),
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
  now?: Date;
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
    if (!cards.length) continue;
    items.push({
      key: `work:${work.id}`,
      ...workKind(cards),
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
      at: part.card.proposed_at,
      from: "approval",
      part,
      ...(heldBy && { heldBy }),
    });
  }
  // A draft whose own work is paused on it holds Atlas up, as a question does: it rings, so it is
  // Now (task-notifications.ts).
  const parked = new Set(
    works
      .filter((work) => liveTasks(work).some((task) => task.wait_reason === "approval"))
      .map((work) => work.id),
  );
  // A waiting card its lost connection holds goes only once it is back (V17): it stands under its
  // blocker, never in a group whose one press would try it.
  const heldWaiting = new Map<CardPart, string>();
  for (const part of waiting) {
    const heldBy = holderOf(part, blockers, connectors, customs);
    if (heldBy) heldWaiting.set(part, heldBy);
  }
  // A card group is one thing, listed where its newest card would be.
  const groups = cardGroups(waiting.filter((part) => !heldWaiting.has(part)));
  for (const part of waiting) {
    const heldBy = heldWaiting.get(part);
    const group = heldBy ? undefined : groupOf(groups, part);
    if (group && group[0] !== part) continue;
    // A held card is drawn in its blocker's group, straight under it.
    const blockerWhen = heldBy && blockers.find((blocker) => blocker.key === heldBy)?.when;
    items.push({
      key: `card:${part.card.id}`,
      kind: "yes",
      when:
        blockerWhen ||
        ((group ?? [part]).some(
          (each) => each.card.execution_id && parked.has(each.card.execution_id),
        )
          ? "now"
          : yesWhen(part.card, now)),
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
  const order = (need: Need) => WHENS.indexOf(need.when) * 10 + (need.kind === "yes" ? 1 : 0);
  // Within a group, the yes with the most money on it first (a card group by its total), then the
  // newest.
  const dollars = (need: Need) => needWorth(need)?.usd ?? 0;
  // Same time, same place every read, so lines never swap as the list refreshes.
  const sorted = items.sort(
    (a, b) =>
      order(a) - order(b) || dollars(b) - dollars(a) || b.at - a.at || a.key.localeCompare(b.key),
  );
  // Each held card straight after its blocker, held cards among themselves newest first.
  const held = sorted.filter((need) => need.heldBy);
  if (!held.length) return sorted;
  return sorted
    .filter((need) => !need.heldBy)
    .flatMap((need) => [need, ...held.filter((each) => each.heldBy === need.key)]);
}

/** The figure a need's row shows and the sort counts: a card group's total (`groupWorth`), never
 * its first card's alone, else the card's own; none for Atlas's own work. */
export function needWorth(need: Need): Worth | undefined {
  if (need.from !== "approval") return undefined;
  return need.group ? groupWorth(need.group.map((part) => part.card)) : worthOf(need.part.card);
}

/** The figures a need puts in play, for the page's line: each card of a group, else its own. */
export function needWorths(need: Need): (Worth | undefined)[] {
  if (need.from !== "approval") return [];
  return (need.group ?? [need.part]).map((part) => worthOf(part.card));
}

/** A returned card's reminder (Q3), saying what it waits on while its connection is lost again
 * (Q-R10). */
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

/** Everything that needs the user, read live, with whether both reads have arrived (`loaded`) and
 * whether one of them failed with nothing read before (`failed`). A count or a sentence such as
 * "Nothing needs you" is drawn only once `loaded` (R117, D-b8): a read that failed is not an
 * empty one. */
export function useNeeds(): {
  /** What needs the user: what every count, sentence, badge and menu reads. */
  items: Need[];
  /** What a list of cards draws: `items`, with the card the user just dismissed kept in its
   * place while it asks why. Only the lists read it, never a count. */
  shown: Need[];
  loaded: boolean;
  failed: boolean;
  /** Once both reads are in: since when the latest refresh has been failing with no read
   * succeeding (R147), the earlier of the work list's last good read while its refresh fails and
   * the approval list's first failed refresh; null while both last succeeded. */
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
  // Read on its own line: a hook inside the list's making keeps React's compiler from keeping the
  // list between draws, so every rail redraw would redraw the Work menu.
  const asked = useStore($whyDismissed);
  const leaving = leavingNeed(asked);
  const shown = needsOf({
    waiting: waitingParts(state),
    stuck: stuckParts(state),
    works: read.data?.cards ?? [],
    connectors,
    customs,
    connectorsReadAt: connectorsRead.dataUpdatedAt / 1000,
    customsReadAt: customsRead.dataUpdatedAt / 1000,
    leaving,
  });
  const items = leaving ? shown.filter((need) => !need.leaving) : shown;
  const loaded = state.loaded && read.data !== undefined;
  // One mechanism for both lines (R2, at the merge): what Needs you holds may be out of date from
  // the earliest of the work list's last good read while its read fails, the approval list's first
  // failed refresh, and the moment this window stopped reaching Atlas (main's reach). It "couldn't
  // read its cards" only on a read that failed while Atlas was reached (R180); out of reach, the
  // top bar says so and the page keeps what it last had. Cards from the page copy may be out of
  // date too, from when they were drawn until Atlas sends the list: an Atlas that never answers
  // this window is never "out of reach since" anything.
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
    loaded,
    failed: reached && !loaded && (read.isError || !!state.failed),
    failingSince: loaded && since.length ? Math.min(...since) : null,
    retry: () => {
      approvals.refresh();
      void read.refetch();
    },
    busy: read.isFetching || !!state.reading,
  };
}

/** What a row says: its title and the line under it. */
export function needWords(need: Need): { title: string; line: string; detail: string | null } {
  if (need.from === "approval") {
    const card = need.part.card;
    return {
      title: need.group ? groupTitle(need.group) : card.row_title || card.heading || card.summary,
      detail: need.group ? null : (card.row_detail ?? null),
      // Where the yes really happens when it isn't here: a Link purchase is allowed on the phone.
      line:
        need.kind === "unblock"
          ? (card.stopped_on ?? "Its yes didn't go. Nothing was sent.")
          : need.reminder
            ? need.reminder
            : card.purchase?.provider === "link"
              ? "You allow it in Link on your phone"
              : "",
    };
  }
  return { title: need.work.title, line: "", detail: null };
}

/** How many things need the user, each once: the rail, ⌘K, Home and Needs you say the same number. */
export function useNeedingCount(): number {
  return needCounts(useNeeds().items).all;
}
