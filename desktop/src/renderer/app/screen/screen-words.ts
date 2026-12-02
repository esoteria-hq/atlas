// The cloud computer in words for the chat's Cloud computer entry, its hand-over card and the side
// pane: which parts of a reply are on it, the stage it is at, and the route its browser reaches
// sites by.
import {
  type BrowserPlace,
  type ComputerLifecycle,
  type HumanControlPurpose,
  SCREEN_STEPS,
  type TaskView,
} from "../../../contract/generated";
import type { Reply, ReplyPart, TranscriptMessage } from "../../store/chat";
import { asksToTakeOver, type ScreenState } from "../../store/screen";

/** The tools whose steps put something on the cloud computer's screen to watch, as the engine
 * names them (`browser_state.shows_screen`): the browser's and its desktop's apps. The terminal and
 * other background work show nothing. */
const SHOWS_SCREEN: ReadonlySet<string> = new Set(SCREEN_STEPS.shows);

/** The Subagent types whose work is on the cloud computer (`subagent_types.ON_THE_CLOUD_COMPUTER`). */
const HELPERS: ReadonlySet<string> = new Set(SCREEN_STEPS.helpers);

/** Whether a helper job of `subagentType` works on the cloud computer. */
export const helpsOnCloudComputer = (subagentType: string | null | undefined) =>
  !!subagentType && HELPERS.has(subagentType);

/** How a reply's part is on the cloud computer: Atlas asking the user for a step there (`ask`,
 * its hand-over card), Atlas's own step on its screen (`atlas`), a `Task` handing work there to a
 * helper (`helper`), or not at all (null). The chat's Cloud computer entry and the hand-over card
 * read it; the engine's Status line reads the same lists (`SCREEN_STEPS`), so a step the entry
 * counts reads "On its cloud computer" there. */
export function onCloudComputer(part: ReplyPart): "ask" | "atlas" | "helper" | null {
  if (part.kind === "screen_request") return "ask";
  if (part.kind !== "tool") return null;
  if (asksToTakeOver(part.name)) return "ask";
  if (SHOWS_SCREEN.has(part.name)) return "atlas";
  const type = part.arguments["subagent_type"];
  return part.name === "Task" && typeof type === "string" && helpsOnCloudComputer(type)
    ? "helper"
    : null;
}

/** How a chat's `messages` and its job's `helpers` have Atlas on the cloud computer, as two
 * answers, so the chat's Cloud computer entry draws again only when one changes, not with each
 * streamed word. `now`: the engine's word that Atlas's own step on the screen, or a hand-off to a
 * helper there, runs; a computerUse helper still running counts too, as Grok Bot's live helper
 * tasks do (one started in the background ends its hand-off step at once but keeps the computer).
 * `used`: a reply or a helper of the chat used it. */
export function cloudComputerUse(
  messages: readonly TranscriptMessage[],
  helpers: readonly TaskView[],
): { now: boolean; used: boolean } {
  const newest = messages.at(-1);
  const now =
    (newest?.role === "atlas" && newest.status === "streaming" && !!newest.onCloudComputer) ||
    helpers.some((task) => task.status === "running" && helpsOnCloudComputer(task.subagent_type));
  const used =
    helpers.some((task) => helpsOnCloudComputer(task.subagent_type)) ||
    messages.some(
      (message) =>
        message.role === "atlas" && message.parts.some((part) => onCloudComputer(part) !== null),
    );
  return { now, used };
}

/** Take over's reason (Grok Bot's) as the purpose the Screen is worded by; a step from before the
 * rename names its purpose itself. */
const PURPOSES: Record<string, HumanControlPurpose> = {
  auth: "sign-in",
  captcha: "verification",
  payment: "manual",
  other: "manual",
};

/** Atlas asked the rep to sign in or type a code, and they haven't taken over yet. */
export const waitsForRep = (screen: ScreenState, reply: Reply | null) =>
  screen.holder === "atlas" && !screen.handedBack && askIn(reply) !== null;

/** The step Atlas asked the user for on the cloud computer in a reply: its last
 * `browser_ask_user`, with why and the words Atlas gave; null when the reply asked for none. */
export interface Ask {
  callId: string;
  purpose: HumanControlPurpose;
  reason: string;
  /** When Atlas asked, in Unix seconds; null when unknown. */
  at: number | null;
}

export function askIn(reply: Reply | null): Ask | null {
  const ask = reply?.parts
    .slice()
    .reverse()
    .find(
      (part) => onCloudComputer(part) === "ask" && (part.kind !== "tool" || part.state === "done"),
    );
  if (ask?.kind === "screen_request") return ask;
  if (ask?.kind !== "tool") return null;
  const { purpose, reason, instruction } = ask.arguments;
  const requested =
    typeof purpose === "string" ? purpose : typeof reason === "string" ? PURPOSES[reason] : null;
  return {
    callId: ask.callId,
    purpose: requested === "manual" || requested === "verification" ? requested : "sign-in",
    reason:
      typeof instruction === "string" ? instruction : typeof reason === "string" ? reason : "",
    at: ask.at,
  };
}

/** What a human step on the cloud computer is called while Atlas waits for it, and the ask card's
 * title. */
export function controlWords(purpose: HumanControlPurpose = "sign-in"): {
  waiting: string;
  title: string;
} {
  const words: Record<HumanControlPurpose, { waiting: string; title: string }> = {
    "sign-in": { waiting: "Waiting for you to sign in", title: "Atlas needs you to sign in" },
    verification: {
      waiting: "Waiting for your verification",
      title: "Atlas needs you to verify it's you",
    },
    manual: {
      waiting: "Waiting for your inspection",
      title: "Atlas needs you for a step only you can do",
    },
  };
  return words[purpose];
}

/** The cloud computer's stage in a word or two, as Grok Bot's computer card says it (Asleep,
 * Waking up…, Awake: `~/code/grok-re/static/v0793/extracted/dist/renderer/assets/
 * index.eager-app-Bpx4jnxc.js` app@1717932, `4VqiZG` `pwcnuW` `Oi4K+2`); null until the engine
 * said one. */
export function stageWords(lifecycle: ComputerLifecycle | null): string | null {
  switch (lifecycle) {
    case null:
      return null;
    case "sleeping":
      return "Sleeping";
    case "starting":
    case "recovering":
    case "updating":
      return "Waking up…";
    case "ready":
      return "Awake";
    case "out_of_hours":
    case "unavailable":
      return "Can't be used";
    default: {
      const _exhaustive: never = lifecycle;
      return _exhaustive;
    }
  }
}

/** What the stage's word leaves out, in the engine's words: why the cloud computer can't be used
 * (out of hours, unavailable), or what the awake computer is doing instead of this chat's work
 * (another chat's turn, the user holding it); null otherwise. */
export const stageDetail = (screen: ScreenState): string | null =>
  screen.lifecycle === "out_of_hours" ||
  screen.lifecycle === "unavailable" ||
  screen.computer === "waiting_for_turn" ||
  screen.computer === "rep_has_control"
    ? screen.text
    : null;

/** What the Screen and every Take over call where Atlas browses (`ScreenState.browser`): the cloud
 * computer, whose screen the user takes over; or, with a self-hosted Atlas, its own Chrome on the
 * user's computer, hidden while Atlas works and shown as a window of its own while the user holds
 * it, with no screen to draw. */
export interface PlaceWords {
  /** The kind word on a hand-over card's top line, and the Screen's title with no page open. */
  name: string;
  /** Take over's key. */
  takeOver: string;
  /** A line while Atlas holds it, beside the page; null where the Screen draws it instead. */
  atlasHolds: string | null;
  /** A line while the user holds it. */
  userHolds: string;
  /** A sign-in's stuck card: what Atlas needs and how. */
  signIn: string;
  /** A sign-in's waiting task, under its keys. */
  signInHint: string;
}

const PLACES: Record<BrowserPlace, PlaceWords> = {
  cloud_computer: {
    name: "Cloud computer",
    takeOver: "Take over",
    atlasHolds: null,
    userHolds: "You're in control. Atlas waits until you hand back.",
    signIn:
      "Atlas needs you to sign in on the cloud computer. Take over, sign in, then hand it back and Atlas carries on.",
    signInHint: "Take over to sign in, then explicitly Hand back.",
  },
  atlas_chrome: {
    name: "Atlas's browser",
    takeOver: "Show Atlas's browser",
    atlasHolds: "Atlas's browser runs hidden on this computer.",
    userHolds: "Atlas's browser is open in its own window. Atlas waits until you hand back.",
    signIn:
      "Atlas needs you to sign in. Show Atlas's browser, sign in, then hand it back and Atlas carries on.",
    signInHint: "Show Atlas's browser to sign in, then explicitly Hand back.",
  },
};

export const placeWords = (browser: BrowserPlace): PlaceWords => PLACES[browser];

/** Whether the Screen has a stream to draw: Atlas's Chrome on this computer has none. */
export const drawsScreen = (screen: Pick<ScreenState, "browser">): boolean =>
  screen.browser === "cloud_computer";

/** Which way the cloud computer's browser reaches sites, for the Screen: null while it isn't
 * awake to browse, and for Atlas's Chrome, which browses from this computer. */
export function routeWords(screen: ScreenState): string | null {
  if (!drawsScreen(screen)) return null;
  if (!screen.available || screen.lifecycle !== "ready") return null;
  return screen.route === "mac" ? "Browsing from your Mac's connection" : "Browsing from the cloud";
}

/** What stops the Screen working right now, most important first: what the engine refused, the
 * cloud computer not being up (any stage of its lifecycle but ready), or the stream failing to
 * draw. Null when nothing does. */
export const screenTrouble = (screen: ScreenState, drawing: string | null): string | null =>
  screen.problem ??
  (screen.lifecycle !== null && screen.lifecycle !== "ready" ? screen.text : null) ??
  drawing;

/** What the Screen says after a ⌘V that typed only the first `typed` of `whole` characters
 * (`PASTE_LIMIT`); null when it typed them all. */
export const pasteWords = (typed: number, whole: number): string | null =>
  typed < whole
    ? `Only the first ${typed.toLocaleString("en-US")} characters were pasted. Paste the rest in smaller parts.`
    : null;
