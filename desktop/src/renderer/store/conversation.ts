// The conversation target: where words said over Atlas's window go when they are no say phrase or
// card word.
import { useEffect, useId, useRef } from "react";
import type { Hearing } from "../../preload/bridge";
import type { OnScreen } from "../../contract/generated";

/** question: Atlas waits on the user's answer in the chat on screen. chat: the chat on screen.
 * page: the page's ask. */
export type TargetKind = "question" | "chat" | "page";

/** true: taken. false: it can't take words now, so main runs an ordinary press. `refused`: it
 * shows but won't take them yet, saying why. `acted`: taken, and what the capsule says of it. */
export type Took = boolean | { refused: string } | { acted: string };

export interface ConversationTarget {
  kind: TargetKind;
  /** Takes the user's words, with what was on screen as they spoke, exactly as if typed there. */
  take(words: string, onScreen: OnScreen, follow?: Hearing["follow"]): Took;
}

const MOST_SPECIFIC: readonly TargetKind[] = ["question", "chat", "page"];

const showing = new Map<string, ConversationTarget>();

/** Where words that are no phrase and no card word go now; undefined when nothing on screen
 * takes them, so they start a new chat. */
export function targetNow(): ConversationTarget | undefined {
  const all = [...showing.values()];
  for (const kind of MOST_SPECIFIC) {
    const last = all.filter((target) => target.kind === kind).pop();
    if (last) return last;
  }
  return undefined;
}

/** Registers what this component shows as a conversation target while it shows, with its latest
 * `take`; null registers nothing (an ask Atlas doesn't answer here). */
export function useConversationTarget(kind: TargetKind | null, take: ConversationTarget["take"]) {
  const owner = useId();
  const latest = useRef(take);
  useEffect(() => {
    latest.current = take;
  });
  useEffect(() => {
    if (!kind) return;
    showing.set(owner, {
      kind,
      take: (words, onScreen, follow) => latest.current(words, onScreen, follow),
    });
    return () => void showing.delete(owner);
  }, [owner, kind]);
}
