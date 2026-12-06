// Starting a session from outside the Session page: Home's ask box and ⌘K's "Ask Atlas" open it;
// a background ask (Find a time, Send the link, check-ins, a promise) starts one beside it.
import { useDayAsk } from "../../api/starters";
import type { OnScreen } from "../../../contract/generated";
import { type EngineClient, reason } from "../../api";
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
  { onScreen, from }: { onScreen?: OnScreen; from?: StartedFrom } = {},
): boolean {
  if (chat.$chat.get().connection !== "open") {
    toast("Atlas hasn't answered yet, so it can't answer yet. Ask again when it's back.");
    return false;
  }
  chat.startNew(from);
  if (!chat.send(text, { onScreen })) return false;
  navigator.go("session");
  return true;
}

/** How starting a session with files went. */
export type StartedWithFiles =
  | { kind: "started" }
  /** Nothing was asked; the files and words stay on the box, with why when there is one to show
   * there (a toast says it when Atlas can't be reached). */
  | { kind: "kept"; why: string | null }
  /** The user opened another chat while the files went: they went to the new session, which the
   * words never follow into the chat now open. */
  | { kind: "elsewhere" };

/** `startSession` with files on the message: they go to Atlas first, into the new session, and the
 * words go with them, as the chat's box sends a new chat's first message. The page stays where it
 * is until the words go. */
export async function startSessionWithFiles(
  chat: Chat,
  navigator: Navigator,
  text: string,
  files: readonly File[],
): Promise<StartedWithFiles> {
  if (chat.$chat.get().connection !== "open") {
    toast("Atlas hasn't answered yet, so it can't answer yet. Ask again when it's back.");
    return { kind: "kept", why: null };
  }
  chat.startNew();
  const sent = await attempt(chat.sendFiles(files));
  if (!sent.ok)
    return { kind: "kept", why: `Atlas couldn't take those files: ${reason(sent.error)}` };
  if (chat.$chat.get().sessionId !== sent.value.sessionId) return { kind: "elsewhere" };
  if (!chat.send(text, { files: sent.value.files }))
    return { kind: "kept", why: "Atlas couldn't send that. Try again." };
  navigator.go("session");
  return { kind: "started" };
}

/** A question printed for the user to say or click ("What did you do today?"): either way it asks
 * Atlas in a new chat. A question never opens a page; only a page's name does (ESO-159). */
export function useAskPhrase(words: string) {
  const { chat } = useChatStores();
  const navigator = useNavigator();
  return {
    words,
    run: () => void startSession(chat, navigator, words),
    effect: "goes" as const,
    doing: "Asking Atlas",
  };
}

/** Home's door line and an empty Needs you's phrase: the first of the day's starters, else "What
 * did you do today?", asked in a new chat; a starter's pick reported as clicked or said. */
export function useDayPhrase() {
  const day = useDayAsk();
  const phrase = useAskPhrase(day.words);
  return {
    ...phrase,
    run: () => {
      day.picked("click");
      phrase.run();
    },
    spoken: () => {
      day.picked("voice");
      phrase.run();
    },
  };
}

/** The same background ask pressed again this soon is the same press. */
const ASKED_AGAIN_MS = 5_000;

/** Asks Atlas `text` in a chat of its own without leaving the page (Find a time's offer, Send the
 * link, a check-in, Ask Atlas to do it): the chat the rep has open stays open and untouched, what
 * Atlas drafts comes back as a card on Approvals, and `said` tells the rep so. False, with a toast
 * and nothing sent, while Atlas can't be reached; a refusal after that is said in a toast. */
export function askInBackground(
  { engine, sessions }: Background,
  text: string,
  said: string,
): boolean {
  if (engine.state !== "open") {
    toast("Atlas hasn't answered yet, so it can't do this yet. Try again when it's back.");
    return false;
  }
  // One ask, however often it is pressed: its chat and its message go under the ask's request
  // key, so a second press, or one after a lost answer, is answered as the first, never a second
  // chat drafting the same thing.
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

/** What a background ask goes through: the engine itself, and the rail's chats to show it in. */
export interface Background {
  engine: EngineClient;
  sessions: SessionList;
}

/** The main window's way to ask in the background, for `askInBackground`. */
export function useBackground(): Background {
  return { engine: useEngine(), sessions: useChatStores().sessions };
}
