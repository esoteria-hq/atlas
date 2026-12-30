// Starting a session from outside the Session page: Home's ask box, ⌘K and background asks.
import type { Hearing } from "../../../preload/bridge";
import { followSpokenReply } from "../../store/spoken-reply";
import { useDayAsk } from "../../api/starters";
import type { Effort, OnScreen } from "../../../contract/generated";
import { ASKED_AGAIN_MS, type EngineClient, reason } from "../../api";
import { useEngine } from "../../api/engine-context";
import { submitOnce } from "../../store/sent-once";
import { toast } from "../../components/toast";
import { attempt } from "../../lib/attempt";
import type { Chat, StartedFrom } from "../../store/chat";
import { type Navigator, useNavigator } from "../../store/nav";
import type { SessionList } from "../../store/sessions";
import { useChatStores } from "./chat-context";

/** Asks Atlas `text` in a new session and opens the Session page on it, Back returning to the
 * page the user was on. While Atlas can't be reached nothing is sent, a toast says why, and false
 * keeps the words where the user typed them. `onScreen` goes with words said over the window;
 * `from`, the area page the chat is started from, goes with the session. */
export function startSession(
  chat: Chat,
  navigator: Navigator,
  text: string,
  {
    onScreen,
    from,
    modelOverride,
    effortOverride,
  }: {
    onScreen?: OnScreen;
    from?: StartedFrom;
    modelOverride?: string | null;
    effortOverride?: Effort | null;
  } = {},
): boolean {
  if (chat.$chat.get().connection !== "open") {
    toast("Atlas hasn't answered yet, so it can't answer yet. Ask again when it's back.");
    return false;
  }
  chat.startNew(from, null, {
    chatMode: "direct",
    ...(modelOverride !== undefined ? { modelOverride } : {}),
    ...(effortOverride !== undefined ? { effortOverride } : {}),
  });
  if (!chat.send(text, onScreen !== undefined ? { onScreen } : {})) return false;
  navigator.go("session");
  return true;
}

export type StartedWithFiles =
  | { kind: "started" }
  /** Nothing was asked; the files and words stay on the box, with why when there is one to show. */
  | { kind: "kept"; why: string | null }
  /** The user opened another chat meanwhile: the files went to the new chat, the words didn't. */
  | { kind: "elsewhere" };

/** `startSession` with files: they go first, into the new session, then the words with them. */
export async function startSessionWithFiles(
  chat: Chat,
  navigator: Navigator,
  text: string,
  files: readonly File[],
  {
    modelOverride,
    effortOverride,
  }: {
    modelOverride?: string | null;
    effortOverride?: Effort | null;
  } = {},
): Promise<StartedWithFiles> {
  if (chat.$chat.get().connection !== "open") {
    toast("Atlas hasn't answered yet, so it can't answer yet. Ask again when it's back.");
    return { kind: "kept", why: null };
  }
  chat.startNew(null, null, {
    chatMode: "direct",
    ...(modelOverride !== undefined ? { modelOverride } : {}),
    ...(effortOverride !== undefined ? { effortOverride } : {}),
  });
  const sent = await attempt(chat.sendFiles(files));
  if (!sent.ok)
    return { kind: "kept", why: `Atlas couldn't take those files: ${reason(sent.error)}` };
  if (chat.$chat.get().sessionId !== sent.value.sessionId) return { kind: "elsewhere" };
  if (!chat.send(text, { files: sent.value.files }))
    return { kind: "kept", why: "Atlas couldn't send that. Try again." };
  navigator.go("session");
  return { kind: "started" };
}

export function useAskPhrase(words: string) {
  const { chat } = useChatStores();
  const navigator = useNavigator();
  return {
    words,
    run: () => void startSession(chat, navigator, words),
    spoken: (follow?: Hearing["follow"]) => {
      if (startSession(chat, navigator, words)) followSpokenReply(chat, follow);
    },
    effect: "goes" as const,
    doing: "Asking Atlas",
  };
}

export function useDayPhrase(printed = true) {
  const day = useDayAsk(printed);
  const phrase = useAskPhrase(day.words);
  return {
    ...phrase,
    run: () => {
      day.picked("click");
      phrase.run();
    },
    spoken: (follow?: Hearing["follow"]) => {
      day.picked("voice");
      phrase.spoken(follow);
    },
  };
}

/** Asks in a chat of its own without leaving the page; false, with a toast and nothing sent, while
 * Atlas can't be reached. */
export function askInBackground(
  { engine, sessions }: Background,
  text: string,
  said: string,
): boolean {
  if (engine.state !== "open") {
    toast("Atlas hasn't answered yet, so it can't do this yet. Try again when it's back.");
    return false;
  }
  engine
    .command(
      "ask in background",
      { text },
      async (key) => {
        const { session_id } = await engine.once("session.create", {}, { under: key });
        await submitOnce(engine, { session_id, text }, { current: () => true, id: key.value });
      },
      { repeatMs: ASKED_AGAIN_MS },
    )
    .then(
      () => sessions.refresh(),
      (error: unknown) => toast(`Atlas couldn't start on that: ${reason(error)}`),
    );
  toast(said);
  return true;
}

export interface Background {
  engine: EngineClient;
  sessions: SessionList;
}

export function useBackground(): Background {
  return { engine: useEngine(), sessions: useChatStores().sessions };
}
