// Where Atlas browses, in words for the chat's entry, its hand-over card and the side pane.
import {
  type BrowserPlace,
  type ComputerLifecycle,
  type HumanControlPurpose,
  SCREEN_STEPS,
  type ScreenHandoffOffer,
  type TaskView,
} from "../../../contract/generated";
import type { Reply, ReplyPart, TranscriptMessage } from "../../store/chat";
import { asksToTakeOver, type ScreenState } from "../../store/screen";

const SHOWS_SCREEN: ReadonlySet<string> = new Set(SCREEN_STEPS.shows);

const HELPERS: ReadonlySet<string> = new Set(SCREEN_STEPS.helpers);

export const helpsOnCloudComputer = (subagentType: string | null | undefined) =>
  !!subagentType && HELPERS.has(subagentType);

/** How a reply's part is on the cloud computer: Atlas asking the user (`ask`), its own step
 * (`atlas`), a `Task` for a helper (`helper`), or not at all (null). */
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

/** Whether Atlas is on the cloud computer `now` and whether the chat `used` it, as two answers so
 * the entry draws again only when one changes. */
export function cloudComputerUse(
  messages: readonly TranscriptMessage[],
  helpers: readonly TaskView[],
  sessionOnCloudComputer = false,
): { now: boolean; used: boolean } {
  const newest = messages.at(-1);
  const now =
    sessionOnCloudComputer ||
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

const PURPOSES: Record<string, HumanControlPurpose> = {
  auth: "sign-in",
  captcha: "verification",
  payment: "manual",
  other: "manual",
};

export const waitsForRep = (screen: ScreenState, reply: Reply | null) =>
  screen.holder === "atlas" && !screen.handedBack && askIn(reply) !== null;

export interface Ask {
  callId: string;
  purpose: HumanControlPurpose;
  reason: string;
  /** When Atlas asked, in Unix seconds; null when unknown. */
  at: number | null;
  offers?: ScreenHandoffOffer[] | undefined;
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

export const stageDetail = (screen: ScreenState): string | null =>
  screen.lifecycle === "out_of_hours" ||
  screen.lifecycle === "unavailable" ||
  screen.computer === "waiting_for_turn" ||
  screen.computer === "rep_has_control"
    ? screen.text
    : null;

export interface PlaceWords {
  name: string;
  takeOver: string;
  atlasHolds: string | null;
  watching: string | null;
  /** Said in the pane's page area while Show's window opens, and while Atlas browses and its
   * Chrome isn't up yet; null where there is no window. */
  opening: string | null;
  userHolds: string;
  /** Held in a window Show opened, which Take over kept; null where there is no window. */
  heldInWindow: string | null;
  signIn: string;
  signInHint: string;
  /** The key that opens the place's browser in a window of its own for the user to watch, Atlas
   * keeping it (#258's Show), and the reason said before it under the picture; null where there is
   * none. */
  showWindow: { why: string; key: string } | null;
  /** The pane's foot while the user watches the page and no window is open. */
  footWatching: string | null;
  open: string;
  closed: string | null;
  picture: string | null;
  pressWhileBusy: string | null;
}

const NO_BROWSER = "Atlas has no browser on this computer.";

const PLACES: Record<BrowserPlace, PlaceWords> = {
  cloud_computer: {
    name: "Cloud computer",
    takeOver: "Take over",
    atlasHolds: null,
    watching: null,
    opening: null,
    userHolds: "You're in control. Atlas waits until you hand back.",
    heldInWindow: null,
    signIn:
      "Atlas needs you to sign in on the cloud computer. Take over, sign in, then hand it back and Atlas carries on.",
    signInHint: "Take over to sign in, then explicitly Hand back.",
    showWindow: null,
    footWatching: null,
    open: "Open computer",
    closed: null,
    picture: null,
    pressWhileBusy: null,
  },
  atlas_chrome: {
    name: "Atlas's browser",
    takeOver: "Take over",
    atlasHolds: null,
    watching:
      "Atlas's browser is open in its own window for you to watch, and Atlas keeps working in it. To click or type there yourself, press Take over first. The window closes once Atlas is done with it.",
    opening: "Opening Atlas's browser…",
    userHolds: "You have Atlas's browser. Atlas waits until you press Hand back.",
    heldInWindow:
      "You have Atlas's browser, in its own window. Atlas waits until you press Hand back.",
    signIn:
      "Atlas needs you to sign in. Press Take over, sign in beside the chat, then press Hand back so Atlas goes on.",
    signInHint: "Press Take over to sign in beside the chat, then press Hand back.",
    showWindow: { why: "For dropdowns, autofill or file pickers", key: "Open in a window" },
    footWatching: "Press Take over to click inside the page.",
    open: "Open Atlas's browser",
    closed: "Atlas's browser is closed. It opens again when Atlas browses.",
    picture: "Atlas's browser's page",
    pressWhileBusy: "Atlas is browsing. Press Take over to use the page.",
  },
  none: {
    name: "No browser",
    takeOver: "Take over",
    atlasHolds: NO_BROWSER,
    watching: null,
    opening: null,
    userHolds: NO_BROWSER,
    heldInWindow: null,
    signIn: "Atlas needs you to sign in, but it has no browser on this computer.",
    signInHint: NO_BROWSER,
    showWindow: null,
    footWatching: null,
    open: "Open computer",
    closed: null,
    picture: null,
    pressWhileBusy: null,
  },
};

const UNHEARD: PlaceWords = {
  name: "Browser",
  takeOver: "Take over",
  atlasHolds: null,
  watching: null,
  opening: null,
  userHolds: "You're in control. Atlas waits until you hand back.",
  heldInWindow: null,
  signIn: "Atlas needs you to sign in. Take over, sign in, then hand back so Atlas carries on.",
  signInHint: "Take over to sign in, then Hand back.",
  showWindow: null,
  footWatching: null,
  open: "Open browser",
  closed: null,
  picture: null,
  pressWhileBusy: null,
};

export const placeWords = (browser: BrowserPlace | null): PlaceWords =>
  browser === null ? UNHEARD : PLACES[browser];

export type Picture = "desktop" | "page";

const PICTURES: Record<BrowserPlace, Picture | null> = {
  cloud_computer: "desktop",
  atlas_chrome: "page",
  none: null,
};

export const pictureOf = (screen: Pick<ScreenState, "browser">): Picture | null =>
  screen.browser === null ? null : PICTURES[screen.browser];

export const isCloudComputer = (screen: Pick<ScreenState, "browser">): boolean =>
  screen.browser === "cloud_computer";

export type BrowserStatusKind = "browsing" | "yours" | "awake" | "sleeping";

export interface BrowserStatus {
  kind: BrowserStatusKind;
  label: "Browsing" | "Yours" | "Awake" | "Sleeping";
}

export function browserStatus(
  screen: Pick<ScreenState, "browser" | "holder" | "chromeStatus" | "opening" | "showing">,
  browsingNow: boolean,
): BrowserStatus | null {
  if (screen.browser !== "atlas_chrome") return null;
  if (screen.holder === "user") return { kind: "yours", label: "Yours" };
  if (browsingNow || screen.opening) return { kind: "browsing", label: "Browsing" };
  if (screen.chromeStatus === "closed") return { kind: "sleeping", label: "Sleeping" };
  if (screen.chromeStatus === "live" || screen.showing) return { kind: "awake", label: "Awake" };
  return { kind: "sleeping", label: "Sleeping" };
}

export function routeWords(screen: ScreenState): string | null {
  if (!isCloudComputer(screen)) return null;
  if (!screen.available || screen.lifecycle !== "ready") return null;
  return screen.route === "mac" ? "Browsing from your Mac's connection" : "Browsing from the cloud";
}

export const screenTrouble = (screen: ScreenState, drawing: string | null): string | null =>
  screen.problem ??
  (screen.lifecycle !== null && screen.lifecycle !== "ready" ? screen.text : null) ??
  drawing;

export const clipWords = (way: "pasted" | "copied", typed: number, whole: number): string | null =>
  typed < whole
    ? `Only the first ${typed.toLocaleString("en-US")} characters were ${way}. ${way === "pasted" ? "Paste" : "Copy"} the rest in smaller parts.`
    : null;
