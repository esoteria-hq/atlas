// One page's asks (old Atlas apps/desktop/src/renderer/paper/page-ask.tsx `usePageThread`): the
// box's words, each question with its answer as it lands, and what was asked before sent with the
// next question. A question asked while Atlas is still answering stays in the box; one Atlas
// couldn't answer says why and goes back in the box. A page with a kept conversation opens with
// what was asked there before, and asks nothing until it has. Words said over the window leave the
// box as the rep left it, whether asked or, while it can't ask, refused, saying why. An answer
// names the session the page's asks are kept in, where a routine Atlas proposed answering waits to
// be saved.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import type { OnScreen } from "../../../contract/generated";
import { type KeptConversation, keptAsksQuery, type PageRef, type Place } from "../../api/page-ask";
import { useSources } from "../../api/sources";
import { useReach } from "../../store/reach";
import { useModelOff } from "../../api/health";
import { useChatStores } from "../session";
import { REACH_WORDS } from "../../../shared/reach";

const STILL_ANSWERING = "Atlas is still answering here.";
/** An ask while Atlas's model can't be called (R31): answered in place, the words kept. */
export const MODEL_OFF_ANSWER = "Atlas can't answer until its model is back.";
const NOT_OPEN = "Atlas hasn't opened what was asked here yet.";

/** One question asked on the page, and its answer once it lands. */
export interface Ask {
  id: number;
  question: string;
  /** Null until the answer lands. */
  answer: string | null;
  looked: readonly Place[];
  /** Why there is no answer, in the rep's words. */
  failed: string | null;
}

/** Atlas's answer about a page of this kind; null where this Atlas answers none (its ask hides). */
export function useAnswerAbout(kind: string) {
  const { pageAsks, askAboutPage } = useSources();
  return pageAsks && !pageAsks.includes(kind) ? null : askAboutPage;
}

/** `keep`: the key the box's unsent words are kept under while the user is elsewhere (R139):
 * `document:<id>`, `person:<id>`, `meeting:<id>`. Without it the words go with the page. */
export function usePageAsk(page: PageRef, conversation?: string, keep?: string) {
  const sources = useSources();
  const { keptConversation } = sources;
  const answerAbout = useAnswerAbout(page.kind);
  const reach = useReach();
  const modelOff = useModelOff();
  const [text, setText] = useKeptAsk(keep);
  const [asked, setAsks] = useState<Ask[]>([]);
  const [session, setSession] = useState<string | null>(null);
  const nextId = useRef(0);
  const kept = useKept(answerAbout ? conversation : undefined, keptConversation);
  const asks = [...kept.before, ...asked];
  const answering = asked.some((one) => one.answer === null && one.failed === null);
  const busy = kept.opening || answering;

  const update = (id: number, change: Partial<Ask>) =>
    setAsks((all) => all.map((one) => (one.id === id ? { ...one, ...change } : one)));

  /** Asks it as typed in the box; `onScreen` goes with a question said over the window. */
  const ask = (said: string, onScreen?: OnScreen) => {
    const question = said.trim();
    if (!question || !answerAbout) return;
    if (busy || kept.failed) {
      setText(question);
      return;
    }
    if (modelOff) {
      const id = nextId.current++;
      setAsks((all) => [
        ...all,
        { id, question, answer: null, looked: [], failed: MODEL_OFF_ANSWER },
      ]);
      setText(question);
      return;
    }
    const before = asks.flatMap((one) =>
      one.answer === null ? [] : [{ question: one.question, answer: one.answer }],
    );
    const id = nextId.current++;
    setAsks((all) => [...all, { id, question, answer: null, looked: [], failed: null }]);
    // A question said over the window leaves what the rep was typing in the box.
    if (!onScreen) setText("");
    answerAbout(conversation ? { ...page, conversation } : page, question, before, onScreen).then(
      (got) => {
        update(id, { answer: got.text, looked: got.looked });
        kept.readAgain();
        if (got.session) setSession(got.session);
      },
      () => {
        // Offline only by the one rule (shared/reach.ts); a drop shorter than that is a reconnect.
        update(id, { failed: REACH_WORDS[reach.$reach.get()].askFailed });
        setText((current) => current || question);
      },
    );
  };

  return {
    text,
    setText,
    asks,
    busy,
    ask,
    /** Why words said over the window aren't asked here now, as the capsule says it; null when
     * they are. Said, they never take the box's place. */
    refusal: answering ? STILL_ANSWERING : kept.opening || kept.failed ? NOT_OPEN : null,
    /** The session the page's asks are kept in, once an answer names it: what Atlas proposed
     * there (a routine) waits under the answers. */
    session,
    available: answerAbout !== null,
    opening: kept.opening,
    openFailed: kept.failed,
    reopen: kept.reopen,
  };
}

/** What was asked in the page's kept conversation before, as this visit opened it: from the page
 * copy at once when the window holds it, read again behind it. A read again while the page is open
 * moves nothing on it; once an ask on this visit is answered, the history is read again from Atlas
 * for the next (`readAgain`), so the copy holds what Atlas kept: an ask whose task failed, which
 * Atlas keeps no record of, isn't drawn at the next launch and gone at the one after. */
function useKept(conversation: string | undefined, read: KeptConversation) {
  const queries = useQueryClient();
  const options = keptAsksQuery(read, conversation ?? "");
  const asked = useQuery({ ...options, enabled: conversation !== undefined });
  const [opened, setOpened] = useState(asked.data);
  if (opened === undefined && asked.data !== undefined) setOpened(asked.data);
  const before: Ask[] = (conversation ? (opened ?? []) : []).map((one, i) => ({
    ...one,
    id: -1 - i,
    looked: [],
    failed: null,
  }));
  const waiting = conversation !== undefined && opened === undefined;
  return {
    before,
    opening: waiting && !asked.isError,
    failed: waiting && asked.isError,
    reopen: () => void asked.refetch(),
    readAgain: () => {
      if (conversation) void queries.invalidateQueries({ queryKey: options.queryKey, exact: true });
    },
  };
}

/** An ask box's words, kept under `keep` in the window's unsent store for as long as the user is
 * away (R139: an unsent ask is the user's, and leaving does not lose it), exactly as a chat's
 * composer keeps its words: they go when the question is asked (the box empties) or when the user
 * empties the box. Each page keeps its own; none is carried to another. Without `keep`, plain
 * state. */
export function useKeptAsk(
  keep: string | undefined,
): [string, (next: string | ((current: string) => string)) => void] {
  const { unsent } = useChatStores();
  const [text, setText] = useState(() => (keep ? unsent.get(keep) : ""));
  const kept = (value: string) => {
    if (keep) unsent.set(keep, value);
    return value;
  };
  return [
    text,
    (next) =>
      typeof next === "function" ? setText((current) => kept(next(current))) : setText(kept(next)),
  ];
}
