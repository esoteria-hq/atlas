// Connectors in words and counts (old Atlas apps/desktop/src/renderer/views/atlas/ConnectorsData.ts
// `addMoreCounts`, `matchesConn`, `connectedRows`, `GROUP_GO`, `NOT_ON_NOTE`, ConnectorsConnected.tsx
// `connectedLine` and ConnectorsSheet.tsx's Manage status; old Atlas ADR-2156): what there is to
// add and what isn't switched on, the shelves with something on them, a shelf's name, what a word
// finds, the page's counts line, and a connected one's tile (the products the user allowed there)
// and status.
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

/** What every connector's drawers promise Atlas always brings to the user first: the floor
 * (GLOSSARY: Floor), which no rule, permission level or Auto Review lifts. */
export const ALWAYS_ASKS =
  "Before it pays or buys, deletes for good, changes who has access, launches a campaign, or sends to more than 10 people or with an attachment or a link to a private file";

/** What a connector this Atlas hasn't switched on says, when Atlas says nothing more. */
export const NOT_SWITCHED_ON = "Not switched on for this Atlas yet.";

/** The same as a status, a short phrase as "Reading" and "Off" are. */
const NOT_ON = "Not switched on";

/** A connector not connected, whether it can be or not yet: what Add an app's search looks in. */
export const toAdd = (c: Connector) => c.status === "off" || c.status === "unavailable";

/** A connector the user can connect now: what Add an app lists and counts with no search. */
export const canConnect = (c: Connector) => c.status === "off";

/** The business category shown on search results. */
export const shelfName = (c: Connector) => categoryName(connectorCategory(c));

/** A word finds a connector by its name, what Atlas reads there, or its shelf ("crm"). */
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

/** How many apps are connected, as Connected's heading counts its cards and the page's line says
 * it: every connected app, a lost one and a custom connection among them. */
export const connectedCount = (list: readonly Connector[], customs: readonly unknown[]) =>
  connectedRows(list).length + customs.length;

/** Every connection that needs the user, by id: a lost app, one on this computer among them, and a
 * lost custom connection. Connectors' line and the account menu count these alike. */
export const lostIds = (list: readonly Connector[], customs: readonly McpConnectionView[]) => [
  ...list.filter(needsYou).map((c) => c.id),
  ...customs.filter(customLost).map((c) => c.id),
];

/** Browsing through this Mac is connected, but reads nothing. */
export const reads = (c: Connector) => c.local?.kind !== "route";

/** The page's line once anything is connected: how many are connected (`connectedCount`, the
 * number Connected's heading shows) and how many of them need the user, "3 connected, and 1
 * needs you." or "3 connected. Nothing needs you." */
export function countsLine(connected: number, need: number): string {
  if (need === 0) return `${connected} connected. Nothing needs you.`;
  return `${connected} connected, and ${needYou(need)}.`;
}

/** How many connectors need the user, "1 needs you" or "2 need you": the page's line and the
 * account menu's Connectors item say it alike. */
export const needYou = (need: number) => `${need} ${need === 1 ? "needs" : "need"} you`;

/** A connected card's status under its name: whether it reads, and lost when it stopped. */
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

/** A custom connection's status on its card and its Manage panel: "Reading · 2 tools on". */
export function customStatus(c: McpConnectionView): { words: string; lost: boolean } {
  const lost = customLost(c);
  const tools = c.tools.filter((t) => t.enabled).length;
  const words = lost ? "Needs reconnecting" : c.state === "connected" ? "Reading" : NOT_ON;
  return { words: `${words} · ${tools} ${tools === 1 ? "tool" : "tools"} on`, lost };
}

/** What holds back a connector Atlas reaches without a sign-in (browsing through this Mac, the
 * Obsidian vault, a public research source, the feeds), as its Manage panel's head and Status row
 * both say it: what it waits on, off, or not switched on for this Atlas; null when nothing does. */
function heldBack(c: Connector): string | null {
  if (c.local?.kind === "feeds" && !c.local.read.available) return WAITS_FOR_THE_CLOUD_COMPUTER;
  if (c.status === "off") return "Off";
  if (c.status === "unavailable") return NOT_ON;
  return null;
}

/** The Manage panel's head for what Atlas reaches without a sign-in: what holds it back
 * (`heldBack`), else its card's status. */
export function localStatus(c: Connector, offline: boolean): { words: string; lost: boolean } {
  const held = heldBack(c);
  return held ? { words: held, lost: false } : cardStatus(c, { offline, held: false });
}

/** Its Status row: what holds it back, else as every connector's panel says it (`statusOf`). */
export const localRowStatus = (c: Connector, offline: boolean, now: Date): string =>
  heldBack(c) ?? statusOf(c, offline, now);

/** What the feeds wait on before Atlas reads them. */
export const WAITS_FOR_THE_CLOUD_COMPUTER = "Waits for the cloud computer";

const MAC_STATUS: Record<MacAppState, { words: string; lost: boolean }> = {
  off: { words: "Off", lost: false },
  on: { words: "Reading", lost: false },
  kept: { words: "Needs you", lost: true },
};

/** An app on this Mac's status on its card and its Manage panel. It never waits for Atlas: it is
 * switched and fixed on this computer. */
export const macStatus = (app: MacConnectorState) => MAC_STATUS[macAppState(app)];

/** A lost card's status: one on this computer needs the user, the rest reconnecting. */
const lostWords = (c: Connector) => (c.local ? "Needs you" : "Needs reconnecting");

/** A lost app's banner after its name: what stopped, and what Atlas can't read until the user
 * fixes it (for a Mac app whose System Settings page they opened from it, the step that makes the
 * grant take). */
export function lostLine(c: Connector, settingsOpen: boolean): string {
  const after = settingsOpen ? AFTER_SETTINGS[c.id] : undefined;
  if (after) return `needs you. ${after}`;
  const what = c.local ? (c.note ?? "stopped reading") : "stopped working";
  return `${what}. Atlas can't read ${c.reads} until ${untilYou(c)}.`;
}

/** Connected: what needs the user first, then what reads, each in the engine's order. */
export const connectedRows = (list: readonly Connector[]) => [
  ...list.filter(needsYou),
  ...list.filter((c) => c.status === "on"),
];

/** Where a shelf's work lands, the link its connected tiles carry: only where there is such a
 * page (old Atlas `GROUP_GO`): the Rolodex, the Calendar, and the Finance cards on Approvals. */
export const OPENS: Readonly<Record<string, { label: string; section: Section }>> = {
  crm: { label: "Open the Rolodex", section: "rolodex" },
  mail_and_calendar: { label: "Open the Calendar", section: "calendar" },
  finance: { label: "See what it found", section: "approvals" },
};

/** How long a disconnect waits, in words: "30 seconds". */
export const HELD_FOR = `${UNDO_MS / 1000} seconds`;

/** "read 9:10 am" today, as old Atlas said it; an older read names its day too ("read yesterday
 * 4:10 pm", "read Sep 18"), so it is never taken for today's. */
export function readWhen(at: string, now: Date): string {
  const t = new Date(at);
  return `read ${daysFrom(t.getTime(), now.getTime()) === 0 ? clockOf(t) : whenOf(t, now)}`;
}

/** A phrase as a sentence: capitalised, with its full stop. */
const sentence = (text: string) => (/[.!?]$/.test(text) ? cap(text) : `${cap(text)}.`);

/** What stopped, as a sentence's start. */
const stopped = (c: Connector) => cap(c.note ?? "it stopped reading");

/** One on this computer (an app on this Mac, the Obsidian vault, browsing through this Mac) is
 * switched and fixed here, so it never waits for Atlas to answer. */
export const worksOffline = (c: Connector) =>
  c.local?.kind === "mac" || c.local?.kind === "vault" || c.local?.kind === "route";

/** The key that fixes one that needs the rep: macOS's or the vault's is fixed on this computer;
 * the rest reconnect. */
export const fixLabel = (c: Connector) => (worksOffline(c) ? "Fix" : "Reconnect");

/** What the rep does before Atlas reads it again. */
export const untilYou = (c: Connector) =>
  c.local?.kind === "mac"
    ? "you allow it"
    : c.local?.kind === "vault"
      ? "you choose it again"
      : "you reconnect it";

/** What a Mac app's tile says once its System Settings page is open: what makes the grant take
 * (old Atlas `AFTER_SETTINGS`). */
const AFTER_SETTINGS: Readonly<Record<string, string>> = {
  imessage: "Switch Atlas on under Full Disk Access, then reopen Atlas so the access takes.",
  apple_notes: "Switch Atlas on for Notes under Automation, then check again.",
  mac_files: "Switch the folders on for Atlas under Files and Folders, then check again.",
};

/** A connected tile's one line: a disconnect held, what stopped and what fixes it (for a Mac app
 * whose System Settings page the rep opened from it, the step that makes the grant take), what the
 * rep should know of it (a Clay function Clay couldn't find), or what it found. */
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
    // The card's status says it already; an engine's lost connection notes only that.
    const what = stopped(c);
    return what.toLowerCase() === lostWords(c).toLowerCase() ? cant : `${what}; ${cant}`;
  }
  if (offline && !worksOffline(c)) return "Atlas reads it again once it's back.";
  const by = c.connectedBy ? `Connected by ${c.connectedBy}.` : null;
  return c.note ?? by ?? c.found ?? allowed(c) ?? sentence(c.what);
}

/** The products the rep allowed on a connection's sign-in, "Gmail · Calendar", or that they
 * allowed none; null for a connector whose sign-in has none to tick. */
export function allowed(c: Connector): string | null {
  if (!c.products) return null;
  return c.products.join(" · ") || "No products allowed.";
}

/** Manage's status: held while Atlas hasn't answered, what stopped, when it last read, else
 * that it is working. */
export function statusOf(c: Connector, offline: boolean, now: Date): string {
  if (offline && !worksOffline(c)) return "Held until Atlas is back online";
  if (needsYou(c)) return stopped(c);
  return c.readAt ? cap(readWhen(c.readAt, now)) : "Working";
}
