// Waiting approvals, actions in progress and recent receipts, ordered by the engine's card
// revision.
import { hashKey, type QueryClient, queryOptions } from "@tanstack/react-query";
import { atom, onMount, type ReadableAtom } from "nanostores";
import { createContext, use } from "react";
import type { ApprovalCard } from "../../contract/generated";
import { isRecord } from "../../shared/narrow";
import type { EngineClient } from "../api";
import { keepNow, kept } from "../api/page-copy";
import { oneReadAtATime, retryDelay } from "../api/read-again";
import type { CardPart } from "./chat";
import { setAside, setAsideUntilOf } from "../../shared/card-outcome";
import { cardDecisions, type Decide } from "./chat-cards";
import { NONE_YET } from "./card-passkeys";
import { updater } from "./updater";
import { keyedTimers, oneTimer } from "../lib/timers";

export interface ApprovalsState {
  /** Newest first: each card waiting, one the user is deciding included until the engine says it
   * no longer waits. */
  parts: CardPart[];
  /** False until the engine first answers. */
  loaded: boolean;
  /** The first read was refused or failed, and nothing has been read since. */
  failed?: boolean;
  /** A read of the list is in flight: a failed line's Try again greys while it runs. */
  reading?: boolean;
  /** When a read after a good one was first seen to fail, until a read succeeds again; null while
   * the last read succeeded, absent before the first. */
  refreshFailedAt?: number | null;
  /** When the window opened the list from the page copy, until Atlas sends it (null after): past
   * a moment, Needs you says its cards may be out of date, as for a failed refresh. */
  copiedAt?: number | null;
}

export interface Approvals {
  readonly $approvals: ReadableAtom<ApprovalsState>;
  decide: Decide;
  /** `decide`, for one with no card on screen to say it: resolves with what stops it from going, or
   * null once Atlas has it. */
  decided(...decision: Parameters<Decide>): Promise<string | null>;
  /** Applies cards already returned by approval.decide_all without waiting for WS events. */
  apply(cards: readonly ApprovalCard[]): void;
  /** Reads the list again: a result's Dismiss took the approval cards its work prepared. */
  refresh(): void;
  /** Drops pre-upgrade in-memory observations and reads the list again once open. */
  reset(): void;
}

function isApprovalCard(value: unknown): value is ApprovalCard {
  return (
    isRecord(value) &&
    typeof value.id === "string" &&
    isRecord(value.lifecycle) &&
    typeof value.lifecycle.status === "string"
  );
}

// setTimeout's longest wait (about 24 days); a later morning is read on the next connect.
const LONGEST_WAIT_MS = 2 ** 31 - 1;

/** The cards as the page copy keeps them: the list this window last held from Atlas. */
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
  /** The user set a card aside here: say when it comes back. */
  onSetAside: (card: ApprovalCard) => void = () => undefined,
  /** The window's reads, whose page copy keeps the list; none keeps nothing. */
  queries: QueryClient | null = null,
): Approvals {
  const $approvals = atom<ApprovalsState>({ parts: [], loaded: false });
  const copied = approvalListQuery(engine);
  queries?.setQueryDefaults(copied.queryKey, { meta: kept.meta, gcTime: kept.gcTime });
  let read = false;
  const decidedHere = new Set<string>();
  const change = updater($approvals);
  const copyOf = () =>
    $approvals
      .get()
      .parts.filter((part) => !(decidedHere.has(part.card.id) && part.card.status === "pending"))
      .map((part) => part.card);
  const toCopy = (cards: ApprovalCard[]) => {
    if (!queries) return;
    const before = queries.getQueryData(copied.queryKey) ?? [];
    queries.setQueryData(copied.queryKey, cards);
    const waiting = new Set(cards.filter(waits).map((card) => card.id));
    if (before.some((card) => waits(card) && !waiting.has(card.id))) keepNow(copied.queryKey);
  };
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

  const retry = oneTimer();
  let tries = 0;
  const retryLater = () => {
    if (engine.state !== "open") return;
    retry.start(retryDelay(tries++), () => refresh());
  };
  const refresh = oneReadAtATime(() => {
    update(() => ({ reading: true }));
    const beganAt = eventClock;
    return engine
      .request("approval.list", { include_recent: true })
      .then(({ cards }) => {
        if (!Array.isArray(cards) || !cards.every(isApprovalCard)) {
          throw new Error("Atlas returned unreadable approval cards.");
        }
        update(({ parts }) => {
          const shown = new Map(parts.map((part) => [part.card.id, part]));
          const nextObserved: [string, { card: ApprovalCard; at: number }][] = [];
          const current = new Map(
            cards.map((card) => {
              const event = observed.get(card.id);
              const keepEvent =
                event &&
                (event.at > beganAt ||
                  (event.card.state_revision ?? 1) > (card.state_revision ?? 1));
              const retry =
                event?.card.lifecycle.status === "sending"
                  ? event.card.lifecycle.rate_limited
                  : null;
              const sameRevision =
                event && (event.card.state_revision ?? 1) === (card.state_revision ?? 1);
              const latest = keepEvent
                ? event.card
                : sameRevision && retry && card.lifecycle.status === "sending"
                  ? {
                      ...card,
                      lifecycle: { ...card.lifecycle, rate_limited: retry },
                      ...(event.card.outcome !== undefined ? { outcome: event.card.outcome } : {}),
                    }
                  : card;
              nextObserved.push([card.id, { card: latest, at: event?.at ?? 0 }]);
              return [card.id, latest];
            }),
          );
          for (const [id, event] of observed)
            if (event.at > beganAt && !current.has(id)) current.set(id, event.card);
          const waiting = [...current.values()]
            .filter((card) => !setAside(card))
            .map((card) => ({ ...(shown.get(card.id) ?? waitingPart(card)), card }));
          for (const [id, entry] of nextObserved) observed.set(id, entry);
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
        });
      })
      .catch(() => {
        update(({ loaded, refreshFailedAt }) =>
          loaded
            ? { refreshFailedAt: refreshFailedAt ?? Date.now(), reading: false }
            : { failed: true, reading: false },
        );
        retryLater();
      });
  });

  const wakes = keyedTimers<string>();
  const wakeAt = (card: ApprovalCard) => {
    wakes.cancel(card.id);
    const wait = (setAsideUntilOf(card) ?? 0) * 1000 - Date.now() + 1000;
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

  const keep = (card: ApprovalCard) => {
    decidedHere.delete(card.id);
    update(({ parts }) =>
      parts.some((part) => part.card.id === card.id)
        ? { parts: parts.map((part) => (part.card.id === card.id ? waitingPart(card) : part)) }
        : { parts: newestFirst([waitingPart(card), ...parts]) },
    );
  };
  const changed = (card: ApprovalCard) => {
    if (!isApprovalCard(card)) return;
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
      queries?.getQueryCache().subscribe((event) => {
        if (event.query.queryHash === hashKey(copied.queryKey)) openWithCopy();
      }) ?? (() => undefined),
      engine.onState((state) => {
        if (state === "open") refresh();
        else {
          observed.clear();
          eventClock = 0;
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
      if (change.problem) decidedHere.delete(id);
      if (change.card) {
        const latest = observed.get(id)?.card;
        if (latest && (latest.state_revision ?? 1) > (change.card.state_revision ?? 1)) return;
        changed(change.card);
      }
      changePart(id, (part) => ({ ...part, ...change }));
    },
  });
  const decided: Approvals["decided"] = async (cardId, ...decision) => {
    decidedHere.add(cardId);
    const copy = queries?.getQueryData(copied.queryKey);
    if (copy) toCopy(read ? copyOf() : copy.filter((card) => card.id !== cardId));
    if (await send(cardId, ...decision)) return null;
    const part = $approvals.get().parts.find((one) => one.card.id === cardId);
    return part?.problem ?? (part?.addPasskey ? NONE_YET : null);
  };
  const decide: Decide = (...decision) => void decided(...decision);

  const apply = (cards: readonly ApprovalCard[]) => {
    for (const card of cards) changed(card);
  };

  const reset = () => {
    observed.clear();
    eventClock = 0;
    tries = 0;
    retry.cancel();
    if (engine.state === "open") refresh();
  };

  return { $approvals, decide, decided, apply, refresh, reset };
}

const waits = (card: ApprovalCard) => card.status === "pending" && !setAside(card);

export function waitingPart(card: ApprovalCard): CardPart {
  return { kind: "approval", card, deciding: false, problem: null };
}

function newestFirst(parts: CardPart[]): CardPart[] {
  return [...parts].sort((a, b) => b.card.proposed_at - a.card.proposed_at);
}

/** A card Approvals and Home show: not one a chat raised, which is decided in its chat. */
export const onApprovals = (part: CardPart): boolean => part.card.place !== "chat";

/** The cards waiting for the user's yes on Approvals, whichever of Atlas's work prepared them. */
export const waitingParts = ({ parts }: ApprovalsState): CardPart[] =>
  parts.filter((part) => onApprovals(part) && part.card.status === "pending");

/** A card whose yes failed with nothing gone, in front of the user as a stuck card until they try
 * again or dismiss it. */
export const stuckCard = (card: Pick<ApprovalCard, "lifecycle">): boolean =>
  card.lifecycle.status === "failed" && !!card.lifecycle.stuck;

export const stuckParts = ({ parts }: ApprovalsState): CardPart[] =>
  parts.filter((part) => onApprovals(part) && stuckCard(part.card));

export const waitingCount = (state: ApprovalsState): number => waitingParts(state).length;

/** The ids of the cards waiting for the user's yes, newest first. */
export const waitingIds = ({ parts }: ApprovalsState): string[] =>
  parts.filter((part) => part.card.status === "pending").map((part) => part.card.id);

export const ApprovalsContext = createContext<Approvals | null>(null);

export function useApprovals(): Approvals {
  const approvals = use(ApprovalsContext);
  if (!approvals) throw new Error("useApprovals outside the main window");
  return approvals;
}
