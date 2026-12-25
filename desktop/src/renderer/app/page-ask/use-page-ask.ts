// One page's asks: the box's words, and each question with its answer as it lands.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import type { Hearing, WindowReply } from "../../../preload/bridge";
import type { OnScreen } from "../../../contract/generated";
import { useChatApi } from "../../api/chat-engine";
import { type KeptConversation, keptAsksQuery, type PageRef, type Place } from "../../api/page-ask";
import { useReach } from "../../store/reach";
import { useModelOff } from "../../api/health";
import { useChatStores } from "../session";
import { REACH_WORDS } from "../../../shared/reach";

const STILL_ANSWERING = "Atlas is still answering here.";
export const MODEL_OFF_ANSWER = "Atlas can't answer until its model is back.";
const NOT_OPEN = "Atlas hasn't opened what was asked here yet.";

export interface Ask {
  id: number;
  question: string;
  /** Null until the answer lands. */
  answer: string | null;
  looked: readonly Place[];
  failed: string | null;
  /** The kept backend session this ask belongs to, if any. */
  session?: string | null;
}

/** Atlas's answer about a page of this kind; null where this Atlas answers none. */
export function useAnswerAbout(kind: string) {
  const { pageAsks, askAboutPage } = useChatApi();
  return pageAsks && !pageAsks.includes(kind) ? null : askAboutPage;
}

/** `keep`: the key the box's unsent words are kept under while the user is away; without it they
 * go with the page. */
export function usePageAsk(page: PageRef, conversation?: string, keep?: string) {
  const { keptConversation } = useChatApi();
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

  const ask = (said: string, onScreen?: OnScreen, follow?: Hearing["follow"]) => {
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
      follow?.(Promise.resolve({ kind: "failed" }));
      return;
    }
    const before = asks.flatMap((one) =>
      one.answer === null ? [] : [{ question: one.question, answer: one.answer }],
    );
    const id = nextId.current++;
    setAsks((all) => [...all, { id, question, answer: null, looked: [], failed: null }]);
    if (!onScreen) setText("");
    const answering = answerAbout(
      conversation ? { ...page, conversation } : page,
      question,
      before,
      onScreen,
    );
    follow?.(
      answering.then(
        (got): WindowReply => ({ kind: "answer", text: got.text }),
        (): WindowReply => ({ kind: "failed" }),
      ),
    );
    answering.then(
      (got) => {
        update(id, { answer: got.text, looked: got.looked, session: got.session ?? null });
        kept.readAgain();
        if (got.session) setSession(got.session);
      },
      () => {
        update(id, { failed: REACH_WORDS[reach.$reach.get()].askFailed });
        setText((current) => current || question);
      },
    );
  };

  const keptSession = kept.before.reduce<string | null>((found, one) => one.session ?? found, null);

  return {
    text,
    setText,
    asks,
    busy,
    ask,
    refusal: answering ? STILL_ANSWERING : kept.opening || kept.failed ? NOT_OPEN : null,
    session: session ?? keptSession,
    available: answerAbout !== null,
    opening: kept.opening,
    openFailed: kept.failed,
    reopen: kept.reopen,
  };
}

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

/** An ask box's words, kept under `keep` while the user is away, as a chat's composer keeps its
 * words; without `keep`, plain state. */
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
