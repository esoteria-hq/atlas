// The conversation target: where words said over Atlas's window go when they are no say phrase and
// no card word (app/shell/heard.ts; the spec's "The conversation target"). What takes them
// registers itself while it shows, as say phrases do (store/say.ts): a question Atlas waits on in
// the chat on screen, the open chat, a page's ask. The most specific one showing takes the words,
// in that order, the one that showed last within a kind, or refuses them saying why (a page's ask
// still answering); with none, the window starts a new chat.
import { useEffect, useId, useRef } from "react";
import type { OnScreen } from "../../contract/generated";

/** question: Atlas waits on the rep's answer in the chat on screen. chat: the chat on screen.
 * page: the page's ask. */
export type TargetKind = "question" | "chat" | "page";

/** true: taken. false: it can't take words now (Atlas not reached, the chat still opening), so
 * main runs an ordinary press. `refused`: it shows but won't take them yet, saying why ("Atlas is
 * still answering here."), and they go nowhere else. `acted`: taken, and what the capsule says of
 * it ("Making it.", Make's box, FIX-SPEC-R6 S14). */
export type Took = boolean | { refused: string } | { acted: string };

export interface ConversationTarget {
  kind: TargetKind;
  /** Takes the rep's words, with what was on screen as they spoke, exactly as if typed there. */
  take(words: string, onScreen: OnScreen): Took;
}

const MOST_SPECIFIC: readonly TargetKind[] = ["question", "chat", "page"];

/** By who shows them, in the order they showed. */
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
    showing.set(owner, { kind, take: (words, onScreen) => latest.current(words, onScreen) });
    return () => void showing.delete(owner);
  }, [owner, kind]);
}
