// What Atlas looked at for a press, named by a page's host or the app's name, never the window's
// title (it can hold a subject line or an account number); and when it did not look, why.
import type { SeenRow } from "../../preload/bridge";
import {
  CANT_READ_WINDOWS,
  COULD_NOT_SEE_SCREEN,
  couldNotSee,
  NO_WINDOW,
  neverLooksAt,
  PICTURE_FAILED,
  PRIVATE_WINDOW,
} from "./capsule-words";
import type { Capture } from "./context";
import { neverLookMatch } from "./never-look";

export type Unseen =
  | "unchecked_browser"
  | "blocked_app"
  | "private_window"
  | "screen_recording_denied"
  | "no_window"
  | "text_only"
  | "capture_failed";

export type Seen =
  { state: "seen"; name: string } | { state: "unseen"; name: string | null; why: Unseen };

const NAME_MOST = 28;

const HELPER_REASONS: readonly Unseen[] = [
  "blocked_app",
  "private_window",
  "screen_recording_denied",
  "no_window",
  "capture_failed",
  "text_only",
  "unchecked_browser",
];
const reasonOf = (said: string | undefined): Unseen =>
  HELPER_REASONS.find((reason) => reason === said) ?? "capture_failed";

/** What the press looked at; null for a press that took no capture (Atlas's own window in front,
 * "what needs me?"). */
export function seenOf(capture: Capture | null): Seen | null {
  if (!capture) return null;
  const noImage = capture.picture?.kind === "none" ? capture.picture.reason : undefined;
  if (capture.page?.host)
    return { state: "unseen", name: cut(capture.page.host), why: "blocked_app" };
  if (noImage === "unchecked_browser")
    return { state: "unseen", name: cut(capture.app ?? null), why: "unchecked_browser" };
  const never = neverLookMatch(capture);
  if (never)
    return {
      state: "unseen",
      name: cut(never.by === "host" ? never.host : (capture.app ?? null)),
      why: never.why,
    };
  if (noImage === "blocked_app") return { state: "unseen", name: null, why: "blocked_app" };
  const name = cut(hostOf(capture.page?.url) ?? capture.app ?? null);
  if (capture.picture?.kind === "image")
    return name ? { state: "seen", name } : { state: "unseen", name, why: "capture_failed" };
  const why = reasonOf(noImage);
  return { state: "unseen", name, why };
}

function cut(name: string | null): string | null {
  if (!name) return null;
  return name.length > NAME_MOST ? `${name.slice(0, NAME_MOST)}…` : name;
}

function hostOf(url: string | undefined): string | null {
  if (!url) return null;
  try {
    return new URL(url).hostname.toLowerCase().replace(/^www\./, "");
  } catch {
    return null;
  }
}

/** The answer's row for what Atlas looked at or why not, first match winning: `Allow` only where
 * allowing would make Atlas look at this window; `accessibilityOn` decides `no_window`'s row. */
export function seenRow(seen: Seen, accessibilityOn: boolean): SeenRow {
  if (seen.state === "seen")
    return { mark: "eye", words: seen.name, label: `Atlas looked at ${seen.name}` };
  const row = (words: string, act?: SeenRow["act"]): SeenRow => ({
    mark: "eye-off",
    words,
    label: words,
    ...(act && { act }),
  });
  switch (seen.why) {
    case "blocked_app":
    case "unchecked_browser":
      return row(neverLooksAt(seen.name ?? "this window"));
    case "private_window":
      return row(PRIVATE_WINDOW);
    case "screen_recording_denied":
      return row(seen.name ? couldNotSee(seen.name) : COULD_NOT_SEE_SCREEN, "screen-settings");
    case "no_window":
      return accessibilityOn ? row(NO_WINDOW) : row(CANT_READ_WINDOWS, "typing-settings");
    case "text_only":
      return row(seen.name ? `${seen.name} · No screenshot` : "No screenshot");
    case "capture_failed":
      return row(PICTURE_FAILED);
  }
}
