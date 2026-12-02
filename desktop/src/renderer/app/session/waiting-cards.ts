// The cards in a chat still waiting on the user: an approval card not yet decided, or a card a
// call of Atlas's asked for that still asks (a sign-in, a connection, an MCP App, a Secure Form, a
// secret). A long chat keeps each one's message drawn (`LongChat.tsx`), and a chat that opens on
// its newest page reads earlier pages until each one's message is in, a helper's waiting Take over
// card's too, so the voice and the light reach every card waiting, however far up it was asked.
import { useStore } from "@nanostores/react";
import { useEffect } from "react";
import {
  ASKED_CARDS,
  type AskedCardName,
  type AskedCards,
  useAskedCards,
} from "../../api/asked-cards";
import { useApprovals } from "../../store/approvals";
import type { TranscriptMessage } from "../../store/chat";
import { underReply } from "../../store/reply";

/** Whether a reply holds a card still waiting on the user: an approval card not yet decided, or
 * a card its calls asked for that still asks (`asking`, by the asking call). */
export function holdsWaitingCard(message: TranscriptMessage, asking: ReadonlySet<string>): boolean {
  if (message.role !== "atlas") return false;
  if (message.parts.some((part) => part.kind === "approval" && part.card.status === "pending"))
    return true;
  return underReply(message).callIds.some((call) => asking.has(call));
}

/** The calls whose asked cards in this chat still ask the user, read as each reply's cards are. */
export function useAskingCalls(sessionId: string | null): ReadonlySet<string> {
  return new Set([
    ...askingIn("saved_login", useAskedCards("saved_login", sessionId)),
    ...askingIn("connect", useAskedCards("connect", sessionId)),
    ...askingIn("mcp_app", useAskedCards("mcp_app", sessionId)),
    ...askingIn("secure_form", useAskedCards("secure_form", sessionId)),
    ...askingIn("secret_request", useAskedCards("secret_request", sessionId)),
  ]);
}

function askingIn<Name extends AskedCardName>(name: Name, cards: AskedCards[Name][]): string[] {
  const asks: (card: AskedCards[Name]) => boolean = ASKED_CARDS[name].asking;
  return cards.filter(asks).map((card) => card.tool_call_id);
}

/** Reads the chat's earlier pages, one at a time, while a card waiting in it was asked in a
 * message not yet read in, as far as the chat store looks for each (`readEarlierFor`). Not while
 * the chat opens or Atlas works in it: a card its run asks for now lands in the reply on screen. */
export function useWaitingCardsRead({
  sessionId,
  messages,
  older,
  handOverCalls,
  idle,
  readEarlierFor,
}: {
  sessionId: string | null;
  messages: TranscriptMessage[];
  /** Where the chat's earlier pages end (`ChatState.older`); null when all of it is read in. */
  older: number | null;
  /** The Task calls that started helpers whose Take over still waits (`waitingHandOverCalls`). */
  handOverCalls: readonly string[];
  /** The chat has opened and no run goes in it. */
  idle: boolean;
  readEarlierFor: (cards: readonly string[]) => void;
}) {
  const asking = useAskingCalls(sessionId);
  const { parts } = useStore(useApprovals().$approvals);
  const replies = messages.flatMap((message) => (message.role === "atlas" ? [message] : []));
  const shownCards = new Set(
    replies.flatMap((reply) =>
      reply.parts.flatMap((part) => (part.kind === "approval" ? [part.card.id] : [])),
    ),
  );
  const shownCalls = new Set(replies.flatMap((reply) => underReply(reply).callIds));
  const unread = [
    ...parts.flatMap(({ card }) =>
      card.session_id === sessionId && card.status === "pending" && !shownCards.has(card.id)
        ? [`card:${card.id}`]
        : [],
    ),
    ...[...asking, ...handOverCalls].flatMap((call) =>
      shownCalls.has(call) ? [] : [`call:${call}`],
    ),
  ].join("\n");
  useEffect(() => {
    if (idle && unread) readEarlierFor(unread.split("\n"));
  }, [idle, unread, older, readEarlierFor]);
}
