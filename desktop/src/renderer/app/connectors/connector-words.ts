// Connectors in words and counts: what there is to add, the page's counts line, and each one's
// status.
// Ported from old Atlas apps/desktop/src/renderer/views/atlas/ConnectorsData.ts.
import type { McpConnectionView } from "../../../contract/generated";
import type { MacConnectorState } from "../../../preload/bridge";
import { type Connector, type ConnectorShelf, needsYou } from "../../api/connectors";
import { customLost } from "../../api/custom-mcp";
import { macAppState, type MacAppState } from "../../api/local-connectors";
import { categoryName, connectorCategory } from "./connector-categories";
import { UNDO_MS } from "../../components/toast";
import { clockOf, daysFrom, whenOf } from "../../lib/time";
import { cap } from "../../lib/words";
import type { Section } from "../shell/nav";

/** What every connector's drawers promise Atlas always brings to the user first: the floor,
 * which no rule, permission level or Auto Review lifts. */
export const ALWAYS_ASKS =
  "Before it pays or buys, deletes for good, changes who has access, launches a campaign, or sends to more than 10 people or with an attachment or a link to a private file";

export const NOT_SWITCHED_ON = "Not switched on for this Atlas yet.";

const NOT_ON = "Not switched on";

export const toAdd = (c: Connector) => c.status === "off" || c.status === "unavailable";

export const canConnect = (c: Connector) => c.status === "off";

export const shelfName = (c: Connector) => categoryName(connectorCategory(c));

export function matches(c: Connector, shelves: readonly ConnectorShelf[], words: string): boolean {
  const find = words.trim().toLowerCase();
  if (!find) return true;
  return [
    c.name,
    c.what,
    c.reads,
    c.shelf,
    shelves.find((s) => s.id === c.shelf)?.name ?? "",
    shelfName(c),
  ].some((text) => text.toLowerCase().includes(find));
}

export const connectedCount = (list: readonly Connector[], customs: readonly unknown[]) =>
  connectedRows(list).length + customs.length;

export const lostIds = (list: readonly Connector[], customs: readonly McpConnectionView[]) => [
  ...list.filter(needsYou).map((c) => c.id),
  ...customs.filter(customLost).map((c) => c.id),
];

export const reads = (c: Connector) => c.local?.kind !== "route";

export function countsLine(connected: number, need: number): string {
  if (need === 0) return `${connected} connected. Nothing needs you.`;
  return `${connected} connected, and ${needYou(need)}.`;
}

export const needYou = (need: number) => `${need} ${need === 1 ? "needs" : "need"} you`;

export function cardStatus(
  c: Connector,
  { offline, held }: { offline: boolean; held: boolean },
): { words: string; lost: boolean } {
  if (held) return { words: "Disconnecting", lost: false };
  if (c.local?.kind === "mac") return macStatus(c.local.app);
  if (needsYou(c)) return { words: lostWords(c), lost: true };
  if (offline && !worksOffline(c)) return { words: "Waits for Atlas", lost: false };
  if (c.local?.kind === "route") return { words: "On", lost: false };
  return { words: "Reading", lost: false };
}

export function customStatus(c: McpConnectionView): { words: string; lost: boolean } {
  const lost = customLost(c);
  const tools = c.tools.filter((t) => t.enabled).length;
  const words = lost ? "Needs reconnecting" : c.state === "connected" ? "Reading" : NOT_ON;
  return { words: `${words} · ${tools} ${tools === 1 ? "tool" : "tools"} on`, lost };
}

function heldBack(c: Connector): string | null {
  if (c.local?.kind === "feeds" && !c.local.read.available) return WAITS_FOR_THE_CLOUD_COMPUTER;
  if (c.status === "off") return "Off";
  if (c.status === "unavailable") return NOT_ON;
  return null;
}

export function localStatus(c: Connector, offline: boolean): { words: string; lost: boolean } {
  const held = heldBack(c);
  return held ? { words: held, lost: false } : cardStatus(c, { offline, held: false });
}

export const localRowStatus = (c: Connector, offline: boolean, now: Date): string =>
  heldBack(c) ?? statusOf(c, offline, now);

export const WAITS_FOR_THE_CLOUD_COMPUTER = "Waits for the cloud computer";

const MAC_STATUS: Record<MacAppState, { words: string; lost: boolean }> = {
  off: { words: "Off", lost: false },
  on: { words: "Reading", lost: false },
  kept: { words: "Needs you", lost: true },
};

export const macStatus = (app: MacConnectorState) => MAC_STATUS[macAppState(app)];

const lostWords = (c: Connector) => (c.local ? "Needs you" : "Needs reconnecting");

export function lostLine(c: Connector, settingsOpen: boolean): string {
  const after = settingsOpen ? AFTER_SETTINGS[c.id] : undefined;
  if (after) return `needs you. ${after}`;
  const what = c.local ? (c.note ?? "stopped reading") : "stopped working";
  return `${what}. Atlas can't read ${c.reads} until ${untilYou(c)}.`;
}

export const connectedRows = (list: readonly Connector[]) => [
  ...list.filter(needsYou),
  ...list.filter((c) => c.status === "on"),
];

export const OPENS: Readonly<Record<string, { label: string; section: Section }>> = {
  crm: { label: "Open the Rolodex", section: "rolodex" },
  mail_and_calendar: { label: "Open the Calendar", section: "calendar" },
  finance: { label: "See what it found", section: "approvals" },
};

export const HELD_FOR = `${UNDO_MS / 1000} seconds`;

export function readWhen(at: string, now: Date): string {
  const t = new Date(at);
  return `read ${daysFrom(t.getTime(), now.getTime()) === 0 ? clockOf(t) : whenOf(t, now)}`;
}

const sentence = (text: string) => (/[.!?]$/.test(text) ? cap(text) : `${cap(text)}.`);

const stopped = (c: Connector) => cap(c.note ?? "it stopped reading");

export const worksOffline = (c: Connector) =>
  c.local?.kind === "mac" || c.local?.kind === "vault" || c.local?.kind === "route";

export const fixLabel = (c: Connector) => (worksOffline(c) ? "Fix" : "Reconnect");

export const untilYou = (c: Connector) =>
  c.local?.kind === "mac"
    ? "you allow it"
    : c.local?.kind === "vault"
      ? "you choose it again"
      : "you reconnect it";

const AFTER_SETTINGS: Readonly<Record<string, string>> = {
  imessage: "Switch Atlas on under Full Disk Access, then reopen Atlas so the access takes.",
  apple_notes: "Switch Atlas on for Notes under Automation, then check again.",
  mac_files: "Switch the folders on for Atlas under Files and Folders, then check again.",
};

export function connectedLine(
  c: Connector,
  {
    offline,
    held,
    settingsOpen = false,
  }: { offline: boolean; held: boolean; settingsOpen?: boolean },
): string {
  if (held) {
    const what = c.connect?.kind === "key" ? "key" : "sign-in";
    return `Atlas stops reading it and deletes its ${what} in ${HELD_FOR}, unless you undo it.`;
  }
  if (needsYou(c)) {
    const after = settingsOpen ? AFTER_SETTINGS[c.id] : undefined;
    if (after) return after;
    const cant = `Atlas can't read ${c.reads} until ${untilYou(c)}.`;
    const what = stopped(c);
    return what.toLowerCase() === lostWords(c).toLowerCase() ? cant : `${what}; ${cant}`;
  }
  if (offline && !worksOffline(c)) return "Atlas reads it again once it's back.";
  const by = c.connectedBy ? `Connected by ${c.connectedBy}.` : null;
  return c.note ?? by ?? c.found ?? allowed(c) ?? sentence(c.what);
}

export function allowed(c: Connector): string | null {
  if (!c.products) return null;
  return c.products.join(" · ") || "No products allowed.";
}

export function statusOf(c: Connector, offline: boolean, now: Date): string {
  if (offline && !worksOffline(c)) return "Held until Atlas is back online";
  if (needsYou(c)) return stopped(c);
  return c.readAt ? cap(readWhen(c.readAt, now)) : "Working";
}
