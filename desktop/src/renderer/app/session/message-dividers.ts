// Pure placement of in-chat timestamp headers and the "New messages" unread boundary.
import { dayKeyOf } from "../../lib/time";
import type { TranscriptMessage } from "../../store/chat-transcript";

const MESSAGE_TIME_GAP_MS = 15 * 60_000;

interface MessageDivider {
  unread: boolean;
  timeAt: number | null;
  firstAsked: boolean;
}

function messageTimeOf(message: TranscriptMessage): number | null {
  if (message.role === "rep") return message.sentAt;
  return message.sentAt ?? message.comeback?.at ?? null;
}

export function messageDividers(
  messages: readonly TranscriptMessage[],
  {
    hasOlder,
    unreadAfterMs,
    gapMs = MESSAGE_TIME_GAP_MS,
  }: {
    hasOlder: boolean;
    unreadAfterMs: number | null;
    gapMs?: number | undefined;
  },
): MessageDivider[] {
  const firstRepIndex = hasOlder ? -1 : messages.findIndex((message) => message.role === "rep");
  const unreadIndex =
    unreadAfterMs === null
      ? -1
      : messages.findIndex((message) => {
          if (message.role !== "atlas") return false;
          const at = messageTimeOf(message);
          return at !== null && at > unreadAfterMs;
        });

  let prevTime: number | null = null;
  return messages.map((message, index) => {
    const at = messageTimeOf(message);
    const unread = index === unreadIndex;
    const isComeback = message.role === "atlas" && Boolean(message.comeback);
    let timeAt: number | null = null;

    if (at !== null) {
      if (!isComeback) {
        if (prevTime === null) {
          if (!hasOlder || unread) timeAt = at;
        } else if (unread || dayKeyOf(at) !== dayKeyOf(prevTime) || at - prevTime >= gapMs) {
          timeAt = at;
        }
      }
      prevTime = at;
    }

    return {
      unread,
      timeAt,
      firstAsked: timeAt !== null && index === firstRepIndex,
    };
  });
}
