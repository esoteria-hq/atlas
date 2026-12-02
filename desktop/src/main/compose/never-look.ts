// What a Compose press never looks at (FIX-SPEC-PILL P24; FIX-SPEC-PILL-2 P-R203, law L6). A press
// is the user asking Atlas to look, so it looks at what is in front, a bank statement included,
// and says what it looked at. It never looks where the screen holds a credential rather than work
// (password managers, authenticators, sign-in and account-security pages), and never at any window
// of a browser Atlas cannot check for private mode. For such a window the helper takes no picture
// and reads no highlight (`blocked`, native/contract.md `capture`), and the desktop keeps only the
// app's name of what came back: no title, address, highlight, picture or target leaves this
// computer, whatever the helper sent.
import { CAPTURE_BLOCKLIST } from "../../contract/generated";
import type { Capture } from "./context";

/**
 * The web browsers Atlas cannot check for a private window (the helper tells one only in Chrome
 * and its kin and in Safari, `Browsers.swift`), as `blocked` app entries: an entry matches the app's
 * name by lowercase prefix or its bundle id exactly. Every window of these is never looked at.
 * - `firefox`: Firefox and its editions (Developer Edition, Nightly) by name.
 * - `com.kagi.kagimacos`, `com.kagi.kagimacos.rc`: Orion and Orion RC, by bundle id only (a name
 *   prefix like "orion" would catch other apps). Source: Kagi's own Orion FAQ
 *   (https://help.kagi.com/orion/faq/faq.html), whose `defaults write com.kagi.kagimacOS` names
 *   the app's defaults domain, its bundle id, and "replace with com.kagi.kagimacOS.RC" for the RC.
 * - `app.zen-browser.zen`: verified from Zen 1.24.2b's official macOS app Info.plist and
 *   codesign Identifier (2026-11-14); never the name prefix "zen".
 * This fixed list needs maintenance when another browser is supported. Atlas does not guess
 * an id or classify an arbitrary app as a browser.
 * Native `unchecked_browser` refusals are honored independently of this list.
 */
export const UNCHECKED_BROWSERS: readonly string[] = [
  "firefox",
  "com.kagi.kagimacos",
  "com.kagi.kagimacos.rc",
  "app.zen-browser.zen",
];

/** The canonical password and sign-in list, plus browsers whose private mode is unknown. */
export function composeBlocked(): { apps: string[]; hosts: string[] } {
  return {
    apps: [...CAPTURE_BLOCKLIST.apps, ...UNCHECKED_BROWSERS],
    hosts: [...CAPTURE_BLOCKLIST.hosts],
  };
}

/** A native privacy refusal is authoritative even when a malformed reply carries context. */
export function isNeverLookCapture(capture: Capture): boolean {
  return (
    capture.noImage === "private_window" ||
    capture.noImage === "unchecked_browser" ||
    capture.noImage === "blocked_app"
  );
}

/** What matched, so the row names what the rule is about (REVIEW-1-3 F1): an app by its name, a
 * page by its host. */
export type NeverLook =
  | { why: "unchecked_browser" | "blocked_app"; by: "app" }
  | { why: "blocked_app"; by: "host"; host: string };

/** Why a press never looks at this window, from the desktop's own lists (the helper's match rule),
 * and what matched; null when it may look. */
export function neverLookMatch(
  capture: Pick<Capture, "app" | "bundleId" | "url">,
): NeverLook | null {
  const name = capture.app?.toLowerCase() ?? "";
  const bundleId = capture.bundleId?.toLowerCase();
  const matches = (entry: string) =>
    (name !== "" && name.startsWith(entry)) || bundleId === entry.toLowerCase();
  if (UNCHECKED_BROWSERS.some(matches)) return { why: "unchecked_browser", by: "app" };
  const blocked = composeBlocked();
  if (blocked.apps.some(matches)) return { why: "blocked_app", by: "app" };
  const host = hostOf(capture.url);
  if (host && blocked.hosts.some((entry) => host === entry || host.endsWith(`.${entry}`)))
    return { why: "blocked_app", by: "host", host: host.replace(/^www\./, "") };
  return null;
}

/** Why a press never looks at this window; null when it may look. */
export function neverLookOf(
  capture: Pick<Capture, "app" | "bundleId" | "url">,
): "unchecked_browser" | "blocked_app" | null {
  return neverLookMatch(capture)?.why ?? null;
}

/** A capture as a press keeps it: for a never-look window only the app's name (and its bundle id,
 * which stays on this computer), with why no picture; any other capture as it came. */
export function onlyTheName(capture: Capture): Capture {
  const match = neverLookMatch(capture);
  if (!match && !isNeverLookCapture(capture)) return capture;
  let host = match?.by === "host" ? match.host : undefined;
  if (!match && capture.noImage === "blocked_app" && capture.host) {
    // A prior pass already removed the URL. Keep only the same canonical blocked hostname,
    // never a URL, userinfo or path smuggled into the local wording field.
    const previous = neverLookMatch({ url: `https://${capture.host}` });
    if (previous?.by === "host" && previous.host === capture.host) host = previous.host;
  }
  return {
    ...(capture.app && { app: capture.app }),
    ...(capture.bundleId && { bundleId: capture.bundleId }),
    ...(capture.noImage !== "private_window" &&
      capture.noImage !== "unchecked_browser" &&
      host && { host }),
    noImage:
      capture.noImage === "private_window" ? "private_window" : (match?.why ?? capture.noImage),
  };
}

function hostOf(url: string | undefined): string | null {
  if (!url) return null;
  try {
    return new URL(url).hostname.toLowerCase().replace(/\.+$/, "");
  } catch {
    return null;
  }
}
