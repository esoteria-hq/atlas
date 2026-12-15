// The cards in a chat still waiting on the user, read in however far up the chat they were asked.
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

export function holdsWaitingCard(message: TranscriptMessage, asking: ReadonlySet<string>): boolean {
  if (message.role !== "atlas") return false;
  if (message.parts.some((part) => part.kind === "approval" && part.card.status === "pending"))
    return true;
  return underReply(message).callIds.some((call) => asking.has(call));
}

export function useAskingCalls(sessionId: string | null): ReadonlySet<string> {
  return new Set([
    ...askingIn("saved_login", useAskedCards("saved_login", sessionId)),
    ...askingIn("connect", useAskedCards("connect", sessionId)),
    ...askingIn("model_setup", useAskedCards("model_setup", sessionId)),
    ...askingIn("mcp_app", useAskedCards("mcp_app", sessionId)),
    ...askingIn("secure_form", useAskedCards("secure_form", sessionId)),
    ...askingIn("secret_request", useAskedCards("secret_request", sessionId)),
    ...askingIn("onepassword_login", useAskedCards("onepassword_login", sessionId)),
  ]);
}

function askingIn<Name extends AskedCardName>(name: Name, cards: AskedCards[Name][]): string[] {
  const asks: (card: AskedCards[Name]) => boolean = ASKED_CARDS[name].asking;
  return cards.filter(asks).map((card) => card.tool_call_id);
}

/** Reads earlier pages one at a time until each waiting card's message is in; only while idle. */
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
  older: number | null;
  handOverCalls: readonly string[];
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
