// Waiting approvals, actions in progress and recent receipts, ordered by the engine's card
// revision so an older list cannot restore obsolete buttons. Set-aside cards wake at their morning.
// The list Atlas last sent is in the page copy, so the next window opens Needs you, Home and the
// rail's count with it at once, read again as Atlas answers.
import { hashKey, type QueryClient, queryOptions } from "@tanstack/react-query";
import { atom, onMount, type ReadableAtom } from "nanostores";
import { createContext, use } from "react";
import type { ApprovalCard } from "../../contract/generated";
import type { EngineClient } from "../api";
import { keepNow, kept } from "../api/page-copy";
import { oneReadAtATime, retryDelay } from "../api/read-again";
import type { Decide } from "../app/approvals";
import type { CardPart } from "./chat";
import { setAside } from "../../shared/card-outcome";
import { cardDecisions } from "./chat-cards";
import { updater } from "./updater";
import { keyedTimers, oneTimer } from "../lib/timers";

export interface ApprovalsState {
  /** Newest first: each card waiting (one the rep is deciding included, until the engine says it
   * no longer waits). */
  parts: CardPart[];
  /** False until the engine first answers. */
  loaded: boolean;
  /** The first read was refused or failed, and nothing has been read since (D-b8). */
  failed?: boolean;
  /** A read of the list is in flight: a failed line's Try again greys while it runs. */
  reading?: boolean;
  /** When a read after the first one that succeeded was first seen to fail, until a read succeeds
   * again (R147): Needs you says its cards may be out of date 5 s on. Null while the last read
   * succeeded; absent before the first. */
  refreshFailedAt?: number | null;
  /** When the window opened the list from the page copy, until Atlas sends it (null after): past
   * a moment, Needs you says its cards may be out of date, as for a failed refresh. */
  copiedAt?: number | null;
}

export interface Approvals {
  readonly $approvals: ReadableAtom<ApprovalsState>;
  decide: Decide;
  /** Reads the list again: a result's Dismiss took the approval cards its work prepared. */
  refresh(): void;
}

/** The longest a timer waits (about 24 days); a later morning is read on the next connect. */
const LONGEST_WAIT_MS = 2 ** 31 - 1;

/** The cards as the page copy keeps them: the list this window last held from Atlas. Nothing reads
 * it through a page; the store writes it and opens with it. A copied card decided elsewhere since
 * is refused by the engine if pressed (already decided), and the list read on connect replaces it. */
export const approvalListQuery = (engine: EngineClient) =>
  queryOptions({
    queryKey: ["approval-list"],
    queryFn: async () => (await engine.request("approval.list", { include_recent: true })).cards,
    ...kept,
  });

/**
 * The cards over one engine connection. A card decided anywhere (here, a chat, another computer)
 * keeps an action receipt once the engine says it no longer waits; a refused decision
 * stays on its waiting card, saying why.
 */
export function createApprovals(
  engine: EngineClient,
  /** The rep set a card aside here: say when it comes back. */
  onSetAside: (card: ApprovalCard) => void = () => undefined,
  /** The window's reads, whose page copy keeps the list; none keeps nothing. */
  queries: QueryClient | null = null,
): Approvals {
  const $approvals = atom<ApprovalsState>({ parts: [], loaded: false });
  const copied = approvalListQuery(engine);
  queries?.setQueryDefaults(copied.queryKey, { meta: kept.meta, gcTime: kept.gcTime });
  /** Whether Atlas has sent the list in this window: until then the copy may stand in for it. */
  let read = false;
  /** The cards the user decided here, until the engine says how each went. */
  const decidedHere = new Set<string>();
  const change = updater($approvals);
  /** The cards as the next window opens with them: none the user decided here waits in it. */
  const copyOf = () =>
    $approvals
      .get()
      .parts.filter((part) => !(decidedHere.has(part.card.id) && part.card.status === "pending"))
      .map((part) => part.card);
  /** Puts `cards` in the copy; one that stops waiting there is written at once, so a window closed
   * straight after never brings it back as waiting (live 2026-11-26: for a third of a second, at a
   * relaunch within a second of the decision). */
  const toCopy = (cards: ApprovalCard[]) => {
    if (!queries) return;
    const before = queries.getQueryData(copied.queryKey) ?? [];
    queries.setQueryData(copied.queryKey, cards);
    const waiting = new Set(cards.filter(waits).map((card) => card.id));
    if (before.some((card) => waits(card) && !waiting.has(card.id))) keepNow(copied.queryKey);
  };
  // What Atlas sent, as it changes, is what the next window opens with.
  const update: typeof change = (next) => {
    change(next);
    if (read) toCopy(copyOf());
  };
  const openWithCopy = () => {
    const cards = queries?.getQueryData(copied.queryKey);
    if (read || !cards || $approvals.get().loaded) return;
    const parts = cards.filter((card) => !setAside(card)).map(waitingPart);
    update(() => ({ parts: newestFirst(parts), loaded: true, copiedAt: Date.now() }));
  };
  let eventClock = 0;
  const observed = new Map<string, { card: ApprovalCard; at: number }>();
  const remember = (card: ApprovalCard): boolean => {
    const before = observed.get(card.id)?.card;
    if (before && (before.state_revision ?? 1) > (card.state_revision ?? 1)) return false;
    observed.set(card.id, { card, at: ++eventClock });
    return true;
  };
  const changePart = (id: string, change: (part: CardPart) => CardPart) =>
    update(({ parts }) => ({
      parts: parts.map((part) => (part.card.id === id ? change(part) : part)),
    }));

  // A failed read is tried again while the socket is open, waiting longer each time (1 s, 2 s, 4 s
  // ... 30 s), so a list that went stale on an open socket does not wait for the next connect or
  // event (R2, R176). A good read, or the socket dropping, ends the tries; a connect reads anyway.
  const retry = oneTimer();
  let tries = 0;
  const retryLater = () => {
    if (engine.state !== "open") return;
    retry.start(retryDelay(tries++), () => refresh());
  };
  // One read at a time: a refresh asked while one goes (a burst of financial.changed) reads once
  // more after it lands. A refresh that fails keeps the last list and is tried again (above).
  const refresh = oneReadAtATime(() => {
    update(() => ({ reading: true }));
    const beganAt = eventClock;
    return engine.request("approval.list", { include_recent: true }).then(
      ({ cards }) =>
        update(({ parts }) => {
          const shown = new Map(parts.map((part) => [part.card.id, part]));
          const current = new Map(
            cards.map((card) => {
              const event = observed.get(card.id);
              const keepEvent =
                event &&
                (event.at > beganAt ||
                  (event.card.state_revision ?? 1) > (card.state_revision ?? 1));
              const retry = event?.card.rate_limited;
              const sameRevision =
                event && (event.card.state_revision ?? 1) === (card.state_revision ?? 1);
              const latest = keepEvent
                ? event.card
                : sameRevision && retry && card.status === "sending"
                  ? { ...card, rate_limited: retry, outcome: event.card.outcome }
                  : card;
              observed.set(card.id, { card: latest, at: event?.at ?? 0 });
              return [card.id, latest];
            }),
          );
          for (const [id, event] of observed)
            if (event.at > beganAt && !current.has(id)) current.set(id, event.card);
          // A card set aside (pending, or stuck) is off until its morning.
          const waiting = [...current.values()]
            .filter((card) => !setAside(card))
            .map((card) => ({ ...(shown.get(card.id) ?? waitingPart(card)), card }));
          tries = 0;
          retry.cancel();
          read = true;
          return {
            parts: newestFirst(waiting),
            loaded: true,
            failed: false,
            reading: false,
            refreshFailedAt: null,
            copiedAt: null,
          };
        }),
      // A list already read stays as it was, its failure recorded from when it was first seen
      // (R147); with none, the window knows the read failed. One read at a time, so no older read
      // lands after a newer one.
      () => {
        update(({ loaded, refreshFailedAt }) =>
          loaded
            ? { refreshFailedAt: refreshFailedAt ?? Date.now(), reading: false }
            : { failed: true, reading: false },
        );
        retryLater();
      },
    );
  });

  // At a set-aside card's morning the list is read again, so it is back as it comes back: one
  // wait per card, its latest morning.
  const wakes = keyedTimers<string>();
  const wakeAt = (card: ApprovalCard) => {
    wakes.cancel(card.id);
    const wait = (card.set_aside_until ?? 0) * 1000 - Date.now() + 1000;
    if (wait >= LONGEST_WAIT_MS) return;
    wakes.start(card.id, Math.max(0, wait), refresh);
  };
  const setAsideHere = (card: ApprovalCard) => {
    const mine = decidedHere.delete(card.id);
    update(({ parts }) => ({ parts: parts.filter((part) => part.card.id !== card.id) }));
    wakeAt(card);
    if (mine) onSetAside(card);
  };

  const proposed = (card: ApprovalCard) => {
    if (card.status !== "pending" || setAside(card)) return;
    update(({ parts }) =>
      parts.some((part) => part.card.id === card.id)
        ? {}
        : { parts: newestFirst([waitingPart(card), ...parts]) },
    );
  };

  // A card that failed with nothing gone stays, in place, as a stuck card.
  const keep = (card: ApprovalCard) => {
    decidedHere.delete(card.id);
    update(({ parts }) =>
      parts.some((part) => part.card.id === card.id)
        ? { parts: parts.map((part) => (part.card.id === card.id ? waitingPart(card) : part)) }
        : { parts: newestFirst([waitingPart(card), ...parts]) },
    );
  };
  const changed = (card: ApprovalCard) => {
    if (!remember(card)) return;
    if (setAside(card)) return setAsideHere(card);
    if (stuckCard(card)) return keep(card);
    if (card.status !== "pending") return keep(card);
    const shown = $approvals.get().parts.some((part) => part.card.id === card.id);
    if (!shown) return proposed(card);
    changePart(card.id, (part) => ({ ...part, card }));
  };

  onMount($approvals, () => {
    openWithCopy();
    if (engine.state === "open") refresh();
    const stops = [
      // A copy restored after the window drew (a slow shelf) still opens the list.
      queries?.getQueryCache().subscribe((event) => {
        if (event.query.queryHash === hashKey(copied.queryKey)) openWithCopy();
      }) ?? (() => undefined),
      engine.onState((state) => {
        if (state === "open") refresh();
        else {
          retry.cancel();
          tries = 0;
        }
      }),
      engine.onProfileEvent("financial.changed", refresh),
      engine.onProfileEvent("pages.changed", ({ payload: { pages } }) => {
        if (pages.includes("approvals")) refresh();
      }),
      engine.on("approval.request", (event) => changed(event.payload.card)),
      engine.on("approval.update", (event) => changed(event.payload.card)),
    ];
    return () => {
      for (const stop of stops) stop();
      wakes.cancelAll();
      retry.cancel();
    };
  });

  const send = cardDecisions(engine, {
    updateCard: (id, change) => {
      // A decision the engine refused is the rep's no longer: its card waits again.
      if (change.problem) decidedHere.delete(id);
      if (change.card) {
        const latest = observed.get(id)?.card;
        if (latest && (latest.state_revision ?? 1) > (change.card.state_revision ?? 1)) return;
        changed(change.card);
      }
      changePart(id, (part) => ({ ...part, ...change }));
    },
  });
  const decide: Decide = (cardId, decision, by, edits, expectedRevision, decisionId, ...more) => {
    // Marked before asking, so the update that follows the answer is known as the rep's own.
    decidedHere.add(cardId);
    // Out of the copy at once, the list from Atlas or not.
    const copy = queries?.getQueryData(copied.queryKey);
    if (copy) toCopy(read ? copyOf() : copy.filter((card) => card.id !== cardId));
    void send(cardId, decision, by, edits, expectedRevision, decisionId, ...more);
  };

  return { $approvals, decide, refresh };
}

/** Whether `card` waits for the user's yes (the rail's count). */
const waits = (card: ApprovalCard) => card.status === "pending" && !setAside(card);

/** A card as a part of the stack, nobody deciding it here. */
export function waitingPart(card: ApprovalCard): CardPart {
  return { kind: "approval", card, deciding: false, problem: null };
}

function newestFirst(parts: CardPart[]): CardPart[] {
  return [...parts].sort((a, b) => b.card.proposed_at - a.card.proposed_at);
}

/** A card Approvals and Home show: not one a chat raised, which is decided in its chat. */
export const onApprovals = (part: CardPart): boolean => part.card.place !== "chat";

/** The cards waiting for the rep's yes on Approvals, whichever of Atlas's work prepared them. */
export const waitingParts = ({ parts }: ApprovalsState): CardPart[] =>
  parts.filter((part) => onApprovals(part) && part.card.status === "pending");

/** A card whose yes failed with nothing gone, in front of the rep as a stuck card until they try
 * again or dismiss it. */
export const stuckCard = (card: Pick<ApprovalCard, "status" | "stuck">): boolean =>
  card.status === "failed" && !!card.stuck;

/** The approval cards on Approvals stuck that way. */
export const stuckParts = ({ parts }: ApprovalsState): CardPart[] =>
  parts.filter((part) => onApprovals(part) && stuckCard(part.card));

export const waitingCount = (state: ApprovalsState): number => waitingParts(state).length;

/** The ids of the cards waiting for the rep's yes, newest first. */
export const waitingIds = ({ parts }: ApprovalsState): string[] =>
  parts.filter((part) => part.card.status === "pending").map((part) => part.card.id);

export const ApprovalsContext = createContext<Approvals | null>(null);

export function useApprovals(): Approvals {
  const approvals = use(ApprovalsContext);
  if (!approvals) throw new Error("useApprovals outside the main window");
  return approvals;
}
