// The cards one of Atlas's calls asks for under its reply in a chat: the
// Saved-login row, Connect card, MCP App card, Secure Form and Secret request card. For each, how a
// chat's cards are read and kept live, and when one is still asking, which puts its call under the
// run going (`askedCardOf`). `useLiveCards` is the one live list for these five and for any chat
// card kept the same way (the coding job card, `coding-jobs.ts`, which a message shows by id).
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import type {
  ConnectCard,
  EventType,
  McpAppCard,
  McpAppPage,
  ModelSetupCard,
  SavedLoginRow,
  SecretRequest,
  SecureForm,
  SessionEvent,
  TaskView,
} from "../../contract/generated";
import type { EngineClient } from "../../shared/engine-client";
import { useEngine } from "./engine-context";
import { kept } from "./page-copy";
import {
  isOnePasswordCardAsking,
  listOnePasswordRequests,
  ONEPASSWORD_CARDS_KEY,
  onePasswordCardFromEvent,
  type OnePasswordLoginCardView,
} from "./onepassword";

/** An MCP App card with the page it shows; null when the engine has sent none for it. */
export interface McpAppShown extends McpAppCard {
  page: McpAppPage | null;
}

/** Each asked card's own wire shape, by its name here. */
export interface AskedCards {
  saved_login: SavedLoginRow;
  connect: ConnectCard;
  model_setup: ModelSetupCard;
  mcp_app: McpAppShown;
  secure_form: SecureForm;
  secret_request: SecretRequest;
  onepassword_login: OnePasswordLoginCardView;
}

export type AskedCardName = keyof AskedCards;

/** How a chat's cards of one kind are read and kept live. */
export interface LiveCardFacts<Card> {
  /** Its read's key in the query cache, before the session's id. */
  key: string;
  /** A chat's cards, oldest first. */
  list: (engine: EngineClient, sessionId: string) => Promise<Card[]>;
  /** The event that carries a card that is new or changed. */
  event: EventType | "onepassword.login_request";
  /** The card a session event carries; null for any other event. */
  of: (event: SessionEvent) => Card | null;
}

interface AskedCardFacts<Card> extends LiveCardFacts<Card> {
  /** It still asks the user, so the call that asked it is the run going's (a card that settles
   * belongs to the reply that already holds its call). */
  asking: (card: Card) => boolean;
}

export const ASKED_CARDS: { [Name in AskedCardName]: AskedCardFacts<AskedCards[Name]> } = {
  saved_login: {
    key: "saved-logins",
    list: async (engine, sessionId) =>
      (await engine.request("saved_login.list", { session_id: sessionId })).rows,
    event: "saved_login.card",
    of: (event) => (event.type === "saved_login.card" ? event.payload.row : null),
    asking: (row) => row.state === "asking" || (row.state === "filling" && !row.saved_for?.length),
  },
  connect: {
    key: "connect-cards",
    list: async (engine, sessionId) =>
      (await engine.request("connect_card.list", { session_id: sessionId })).cards,
    event: "connect.card",
    of: (event) => (event.type === "connect.card" ? event.payload.card : null),
    asking: (card) => card.state === "waiting",
  },
  model_setup: {
    key: "model-setup-cards",
    list: async (engine, sessionId) =>
      (await engine.request("model_setup_card.list", { session_id: sessionId })).cards,
    event: "model_setup.card",
    of: (event) => (event.type === "model_setup.card" ? event.payload.card : null),
    asking: (card) => card.state === "waiting",
  },
  mcp_app: {
    key: "mcp-app-cards",
    list: async (engine, sessionId) => {
      const { cards, pages } = await engine.request("mcp_app.list", { session_id: sessionId });
      return cards.map((card) => ({
        ...card,
        page: pages.find((page) => page.id === card.page_id) ?? null,
      }));
    },
    event: "mcp_app.card",
    of: (event) =>
      event.type === "mcp_app.card" ? { ...event.payload.card, page: event.payload.page } : null,
    asking: () => true,
  },
  secure_form: {
    key: "secure-forms",
    list: async (engine, sessionId) =>
      (await engine.request("secure_form.list", { session_id: sessionId })).forms,
    event: "secure_form.card",
    of: (event) => (event.type === "secure_form.card" ? event.payload.form : null),
    asking: (form) => form.state === "waiting" || form.state === "uncertain",
  },
  secret_request: {
    key: "secret-requests",
    list: async (engine, sessionId) =>
      (await engine.request("secret_request.list", { session_id: sessionId })).requests,
    event: "secret_request.card",
    of: (event) => (event.type === "secret_request.card" ? event.payload.request : null),
    asking: (request) => request.state === "waiting",
  },
  onepassword_login: {
    key: ONEPASSWORD_CARDS_KEY,
    list: listOnePasswordRequests,
    event: "onepassword.login_request",
    of: onePasswordCardFromEvent,
    asking: isOnePasswordCardAsking,
  },
};

/** The order they sit in under a reply, each kind's cards oldest first. */
export const ASKED_ORDER = [
  "saved_login",
  "connect",
  "model_setup",
  "mcp_app",
  "secure_form",
  "secret_request",
  "onepassword_login",
] as const satisfies readonly AskedCardName[];

const _everyPlaced: Record<Exclude<AskedCardName, (typeof ASKED_ORDER)[number]>, never> = {};
void _everyPlaced;

const liveCardsKey = (key: string, sessionId: string | null) => [key, sessionId];

export const askedCardsKey = (name: AskedCardName, sessionId: string | null) =>
  liveCardsKey(ASKED_CARDS[name].key, sessionId);

/** The asked card a session event carries, by its call and whether it still asks; null for an
 * event that carries none. */
export function askedCardOf(event: SessionEvent): { callId: string; asking: boolean } | null {
  for (const name of ASKED_ORDER) {
    const found = askedOf(name, event);
    if (found) return found;
  }
  return null;
}

function askedOf<Name extends AskedCardName>(name: Name, event: SessionEvent) {
  const facts: AskedCardFacts<AskedCards[Name]> = ASKED_CARDS[name];
  const card = facts.of(event);
  if (!card) return null;
  const asking =
    event.type === "secure_form.card" && event.payload.form.state === "uncertain"
      ? false
      : facts.asking(card);
  return { callId: card.tool_call_id, asking };
}

/**
 * A chat's cards of one kind, oldest first: read once, each card its event carries put in place
 * of the one with its id (or after the rest), and read again when the connection opens again,
 * when the session goes stale (it may have missed events), and on `readAgain`.
 */
export function useLiveCards<Card extends { id: string; session_id: string }>(
  facts: LiveCardFacts<Card>,
  sessionId: string | null,
): { cards: Card[]; loaded: boolean; readAgain: () => void } {
  const engine = useEngine();
  const queries = useQueryClient();
  const read = useQuery({
    queryKey: liveCardsKey(facts.key, sessionId),
    enabled: !!sessionId,
    queryFn: () => facts.list(engine, sessionId ?? ""),
  });
  useEffect(
    () =>
      engine.onEvent((event) => {
        const eventType: string = event.type;
        if (eventType !== facts.event) return;
        const card = facts.of(event);
        if (card)
          queries.setQueryData<Card[]>(liveCardsKey(facts.key, card.session_id), (cards = []) =>
            withCard(cards, card),
          );
      }),
    [engine, queries, facts],
  );
  const readAgain = () =>
    void queries.invalidateQueries({ queryKey: liveCardsKey(facts.key, sessionId) });
  useEffect(() => {
    const refresh = () =>
      void queries.invalidateQueries({ queryKey: liveCardsKey(facts.key, sessionId) });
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
  }, [engine, queries, facts.key, sessionId]);
  return { cards: read.data ?? [], loaded: read.isSuccess, readAgain };
}

/** A chat's asked cards of one kind, oldest first (`useLiveCards`). */
export function useAskedCards<Name extends AskedCardName>(
  name: Name,
  sessionId: string | null,
): AskedCards[Name][] {
  const facts: AskedCardFacts<AskedCards[Name]> = ASKED_CARDS[name];
  return useLiveCards(facts, sessionId).cards;
}

const withCard = <Card extends { id: string }>(cards: Card[], card: Card): Card[] =>
  cards.some((each) => each.id === card.id)
    ? cards.map((each) => (each.id === card.id ? card : each))
    : [...cards, card];

/** Puts a card kept live under `facts`, as an answer to the user's press carried it, in place of
 * the one with its id in its chat's list. */
export function useKeepLiveCard<Card extends { id: string; session_id: string }>(
  facts: LiveCardFacts<Card>,
) {
  const queries = useQueryClient();
  return (card: Card) =>
    queries.setQueryData<Card[]>(liveCardsKey(facts.key, card.session_id), (cards = []) =>
      cards.map((each) => (each.id === card.id ? card : each)),
    );
}

/** Puts an asked card of this kind, as an answer to the user's press carried it, in place of the
 * one with its id in its chat's list. */
export function useKeepAskedCard<Name extends AskedCardName>(name: Name) {
  const facts: AskedCardFacts<AskedCards[Name]> = ASKED_CARDS[name];
  return useKeepLiveCard(facts);
}

/** Reads a task's current questions and refreshes them when the engine reconnects or the session
 * goes stale. */
export function useTaskQuestions(
  task: Pick<TaskView, "id" | "session_id" | "optional_question_id" | "updated_at">,
  {
    enabled = true,
    chatSessionId,
  }: { enabled?: boolean; chatSessionId?: string | null | undefined } = {},
) {
  const engine = useEngine();
  const queries = useQueryClient();
  const asked = useQuery({
    queryKey: ["task-questions", task.id, task.optional_question_id ?? task.updated_at],
    queryFn: () => engine.request("task.questions", { task_id: task.id }),
    ...kept,
    enabled,
  });
  useEffect(() => {
    if (!enabled) return;
    const refresh = () => void queries.invalidateQueries({ queryKey: ["task-questions", task.id] });
    const stopState = engine.onState((state) => {
      if (state === "open") refresh();
    });
    const stopStale = engine.onStale((stale) => {
      if (stale === task.session_id || (chatSessionId && stale === chatSessionId)) refresh();
    });
    return () => {
      stopState();
      stopStale();
    };
  }, [engine, queries, task.id, task.session_id, chatSessionId, enabled]);
  return asked;
}
