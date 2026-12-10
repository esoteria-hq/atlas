// What a Compose press never looks at: where the screen holds a credential rather than work, and
// any window of a browser Atlas can't check for private mode; of such a window only the app's name
// is kept.
import { CAPTURE_BLOCKLIST } from "../../contract/generated";
import type { Capture } from "./context";

/**
 * The web browsers Atlas can't check for a private window, as `blocked` app entries matched by
 * lowercase name prefix or exact bundle id: Firefox by name; Orion (`com.kagi.kagimacos`, `.rc`)
 * and
 * Zen (`app.zen-browser.zen`) by bundle id only, as a name prefix would catch other apps.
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
  const reason = capture.picture?.kind === "none" ? capture.picture.reason : undefined;
  return (
    reason === "private_window" ||
    reason === "unchecked_browser" ||
    reason === "blocked_app" ||
    reason === "secure_input"
  );
}

/**
 * What matched, so the row names what the rule is about: an app by its name, a page by its host.
 */
export type NeverLook =
  | { why: "unchecked_browser" | "blocked_app"; by: "app" }
  | { why: "blocked_app"; by: "host"; host: string };

/** Why a press never looks at this window, from the desktop's own lists (the helper's match rule),
 * and what matched; null when it may look. */
export function neverLookMatch(
  capture: Pick<Capture, "app" | "bundleId" | "page">,
): NeverLook | null {
  const name = capture.app?.toLowerCase() ?? "";
  const bundleId = capture.bundleId?.toLowerCase();
  const matches = (entry: string) =>
    (name !== "" && name.startsWith(entry)) || bundleId === entry.toLowerCase();
  if (UNCHECKED_BROWSERS.some(matches)) return { why: "unchecked_browser", by: "app" };
  const blocked = composeBlocked();
  if (blocked.apps.some(matches)) return { why: "blocked_app", by: "app" };
  const host = hostOf(capture.page?.url);
  if (host && blocked.hosts.some((entry) => host === entry || host.endsWith(`.${entry}`)))
    return { why: "blocked_app", by: "host", host: host.replace(/^www\./, "") };
  return null;
}

export function neverLookOf(
  capture: Pick<Capture, "app" | "bundleId" | "page">,
): "unchecked_browser" | "blocked_app" | null {
  return neverLookMatch(capture)?.why ?? null;
}

/** A capture as a press keeps it: for a never-look window only the app's name (and its bundle id,
 * which stays on this computer), with why no picture; any other capture as it came. */
export function onlyTheName(capture: Capture): Capture {
  const match = neverLookMatch(capture);
  if (!match && !isNeverLookCapture(capture)) return capture;
  const noImage = capture.picture?.kind === "none" ? capture.picture.reason : undefined;
  let host = match?.by === "host" ? match.host : undefined;
  if (!match && noImage === "blocked_app" && capture.page?.host) {
    const previous = neverLookMatch({ page: { url: `https://${capture.page.host}` } });
    if (previous?.by === "host" && previous.host === capture.page.host) host = previous.host;
  }
  const reason =
    noImage === "private_window" || noImage === "secure_input" ? noImage : (match?.why ?? noImage);
  const keepHost =
    noImage !== "private_window" && noImage !== "unchecked_browser" && noImage !== "secure_input"
      ? host
      : undefined;
  return {
    ...(capture.app && { app: capture.app }),
    ...(capture.bundleId && { bundleId: capture.bundleId }),
    ...(keepHost !== undefined && { page: { host: keepHost } }),
    ...(reason !== undefined && { picture: { kind: "none", reason } }),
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
