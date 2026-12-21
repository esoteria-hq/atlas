// Scrolls a chat session to a deep-linked message id and briefly highlights it.
import { type RefObject, useEffect, useRef, useState } from "react";
import { prefersReducedMotion } from "./reduced-motion";
import { after, nextFrame } from "./timers";

const HIGHLIGHT_MS = 2400;
const MAX_OLDER_PAGES = 4;

export function useMessageJump({
  containerRef,
  targetMessage,
  sessionId,
  namedSessionId,
  opened,
  opening,
  messageCount,
  hasOlder,
  showOlder,
}: {
  containerRef: RefObject<HTMLDivElement | null>;
  targetMessage: string | null;
  sessionId: string | null;
  namedSessionId: string | null;
  opened: number;
  opening: boolean;
  messageCount: number;
  hasOlder: boolean;
  showOlder: () => void;
}): string | null {
  const [highlightedMessageId, setHighlightedMessageId] = useState<string | null>(null);
  const attemptsRef = useRef<{ key: string; tries: number }>({ key: "", tries: 0 });

  useEffect(() => {
    if (!targetMessage || opening || (namedSessionId && sessionId !== namedSessionId)) {
      return undefined;
    }
    const key = `${sessionId ?? ""}:${opened}:${targetMessage}`;
    if (attemptsRef.current.key !== key) {
      attemptsRef.current = { key, tries: 0 };
    }
    const target = containerRef.current?.querySelector<HTMLElement>(
      `article[data-message="${CSS.escape(targetMessage)}"]`,
    );
    if (target) {
      let cancelClear: (() => void) | undefined;
      const cancelFrame = nextFrame(() => {
        target.scrollIntoView({
          behavior: prefersReducedMotion() ? "auto" : "smooth",
          block: "center",
        });
        setHighlightedMessageId(targetMessage);
        cancelClear = after(HIGHLIGHT_MS, () => {
          setHighlightedMessageId((cur) => (cur === targetMessage ? null : cur));
        });
      });
      return () => {
        cancelFrame();
        cancelClear?.();
      };
    }
    if (hasOlder && attemptsRef.current.tries < MAX_OLDER_PAGES) {
      attemptsRef.current.tries += 1;
      showOlder();
    }
    return undefined;
  }, [
    containerRef,
    targetMessage,
    sessionId,
    namedSessionId,
    opened,
    opening,
    messageCount,
    hasOlder,
    showOlder,
  ]);

  return highlightedMessageId;
}
