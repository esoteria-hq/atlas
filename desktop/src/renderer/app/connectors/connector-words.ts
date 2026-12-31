// Connectors in words and counts: what there is to add, the page's counts line, and each one's
// status.
// Ported from old Atlas apps/desktop/src/renderer/views/atlas/ConnectorsData.ts.
import type { McpConnectionView } from "../../../contract/generated";
import type { MacConnector, MacConnectorState } from "../../../preload/bridge";
import {
  type Connector,
  connectorId,
  type ShelfMeta,
  type SignOutReason,
  needsYou,
} from "../../api/connectors";
import { customLost } from "../../api/custom-mcp";
import { macAppState, type MacAppState } from "../../api/local-connectors";
import { categoryName, connectorCategory } from "./connector-categories";
import { clockIn, type Zone } from "../../lib/day-clock";
import { daysFrom, whenOf } from "../../lib/time";
import { cap } from "../../lib/words";
import type { Section } from "../shell/nav";

/** What every connector's windows promise Atlas always brings to the user first: the floor,
 * which no rule, permission level or Auto Review lifts. */
export const ALWAYS_ASKS =
  "Before it pays or buys, deletes for good, changes who has access, launches a campaign, or sends to more than 10 people or with an attachment or a link to a private file";

export const NOT_SWITCHED_ON = "Not switched on for this Atlas yet.";

const NOT_ON = "Not switched on";

export const toAdd = (c: Connector) => c.status === "off" || c.status === "unavailable";

export const canConnect = (c: Connector) => c.status === "off";

export const shelfName = (c: Connector) => categoryName(connectorCategory(c));

export function matches(c: Connector, shelves: readonly ShelfMeta[], words: string): boolean {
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

/** What works now: an app that waits on the user is counted there, not here. */
export const connectedCount = (
  list: readonly Connector[],
  customs: readonly McpConnectionView[],
): number =>
  connectedRows(list).length +
  customs.length -
  lostIds(list, customs).length -
  setupIds(list, customs).length;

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

export type ConnectionStatus = {
  words: string;
  health: "ok" | "setup" | "off" | "lost";
  title?: string;
};

export type SetupFocus = "repositories" | "answers";

interface CardSetup {
  words: string;
  action: string;
  focus?: SetupFocus;
}

interface CardAction {
  label: string;
  ariaLabel: string;
  focus?: SetupFocus;
}

/** Concrete setup gap on an otherwise-connected built-in connector, or null when ready. */
function connectorSetup(c: Connector): CardSetup | null {
  if (c.status !== "on") return null;
  if (c.access?.scope?.kind === "github" && c.access.scope.selectedRepositories === 0) {
    return { words: "No repos selected", action: "Add repos", focus: "repositories" };
  }
  const blocked = c.issue?.blockedProducts;
  if (blocked?.length) {
    return { words: `Needs ${blocked.join(", ")}`, action: "Grant access" };
  }
  const asks = c.connect?.kind === "key" ? (c.connect.asks ?? []) : [];
  const left = asks.filter((ask) => !c.access?.answers?.[ask.id]).length;
  if (left > 0) {
    return {
      words: `${left} ${left === 1 ? "question" : "questions"} left`,
      action: "Finish setup",
      focus: "answers",
    };
  }
  return null;
}

export const needsSetup = (c: Connector): boolean => connectorSetup(c) !== null;

/** What is left to do before a connected app is ready, as its card, its window and Work say it. */
export const setupWords = (c: Connector): string | null => connectorSetup(c)?.words ?? null;

/**
 * A connected custom MCP whose tools are all switched off still needs setup before Atlas can use
 * it.
 */
export function customNeedsSetup(c: McpConnectionView): boolean {
  return (
    !customLost(c) &&
    c.state === "connected" &&
    c.tools.length > 0 &&
    c.tools.every((tool) => !tool.enabled)
  );
}

export const setupIds = (list: readonly Connector[], customs: readonly McpConnectionView[]) => [
  ...list.filter(needsSetup).map((c) => c.id),
  ...customs.filter(customNeedsSetup).map((c) => c.id),
];

export function cardAction(c: Connector, label: string): CardAction {
  const setup = connectorSetup(c);
  if (setup) {
    return {
      label: setup.action,
      ariaLabel: `${setup.action} for ${label}`,
      ...(setup.focus ? { focus: setup.focus } : {}),
    };
  }
  return { label: "Manage", ariaLabel: `Manage ${label}` };
}

export function customCardAction(c: McpConnectionView): CardAction {
  if (customNeedsSetup(c)) {
    return { label: "Enable tools", ariaLabel: `Enable tools for ${c.name}` };
  }
  return { label: "Manage", ariaLabel: `Manage ${c.name}` };
}

export const CONNECTED = "Connected";

export function vaultName(vault: string): string {
  const trimmed = vault.replace(/[\\/]+$/, "");
  if (!trimmed || /^[A-Za-z]:$/.test(trimmed)) return vault;
  const parts = trimmed.split(/[\\/]/);
  return parts[parts.length - 1] || vault;
}

export function cardStatus(c: Connector, { offline }: { offline: boolean }): ConnectionStatus {
  if (c.local?.kind === "mac") return macStatus(c.local.app);
  if (needsYou(c)) return { words: lostWords(c), health: "lost" };
  if (offline && !worksOffline(c)) return { words: "Waits for Atlas", health: "off" };
  const setup = connectorSetup(c);
  if (setup) return { words: setup.words, health: "setup" };
  if (c.local?.kind === "route") return { words: "On", health: "ok" };
  if (c.local?.kind === "vault") {
    const vault = c.local.state.vault;
    return vault
      ? { words: vaultName(vault), health: "ok", title: vault }
      : { words: CONNECTED, health: "ok" };
  }
  if (c.access?.scope?.kind === "github" && c.access.scope.selectedRepositories > 0) {
    const n = c.access.scope.selectedRepositories;
    const repos = `${n} ${n === 1 ? "repo" : "repos"}`;
    const account = c.identity?.account;
    return { words: account ? `${account} · ${repos}` : repos, health: "ok" };
  }
  return { words: c.identity?.account || CONNECTED, health: "ok" };
}

export function customStatus(c: McpConnectionView): ConnectionStatus {
  const lost = customLost(c);
  const on = c.state === "connected";
  const tools = c.tools.filter((t) => t.enabled).length;
  if (customNeedsSetup(c)) {
    return { words: "No tools enabled", health: "setup" };
  }
  const words = lost ? "Needs reconnecting" : on ? CONNECTED : NOT_ON;
  return {
    words: `${words} · ${tools} ${tools === 1 ? "tool" : "tools"} on`,
    health: lost ? "lost" : on ? "ok" : "off",
  };
}

function heldBack(c: Connector): string | null {
  if (c.local?.kind === "feeds" && !c.local.read.available) return WAITS_FOR_THE_CLOUD_COMPUTER;
  if (c.status === "off") return "Off";
  if (c.status === "unavailable") return NOT_ON;
  return null;
}

export function localStatus(c: Connector, offline: boolean): ConnectionStatus {
  const held = heldBack(c);
  if (held) return { words: held, health: "off" };
  const status = cardStatus(c, { offline });
  if (c.local?.kind === "vault" && status.health === "ok" && c.local.state.vault) {
    return { words: `${CONNECTED} · ${status.words}`, health: "ok", title: c.local.state.vault };
  }
  return status;
}

export const localRowStatus = (c: Connector, offline: boolean, now: Date, zone?: Zone): string =>
  heldBack(c) ?? statusOf(c, offline, now, zone);

export const WAITS_FOR_THE_CLOUD_COMPUTER = "Waits for the cloud computer";

const MAC_NEED_WORDS: Record<MacConnector, string> = {
  imessage: "Needs Full Disk Access",
  apple_notes: "Needs Notes access",
  mac_files: "Needs folder access",
  mac_commands: "Needs Full Disk Access",
  mac_apps: "Needs Mac permissions",
  mac_screen_control: "Needs Mac permissions",
  mac_contacts: "Needs Contacts access",
  apple_mail: "Needs Mail access",
};

const MAC_STATUS: Record<Exclude<MacAppState, "kept">, ConnectionStatus> = {
  off: { words: "Off", health: "off" },
  on: { words: CONNECTED, health: "ok" },
};

export const macStatus = (app: MacConnectorState): ConnectionStatus => {
  const state = macAppState(app);
  if (state === "kept") {
    return { words: MAC_NEED_WORDS[app.connector], health: "lost" };
  }
  return MAC_STATUS[state];
};

function signOutCardWords(c: Connector): string {
  const reason: SignOutReason | undefined = c.issue?.signOut?.reason;
  if (!reason) return "Needs reconnecting";
  switch (reason) {
    case "expired":
      return "Sign-in expired";
    case "revoked":
      return "Sign-in revoked";
    case "mfa_required":
      return "Needs verification";
    case "admin_blocked":
      return "Blocked by admin";
    case "account_disabled":
      return "Account disabled";
    case "organization_policy":
      return "Sign-in required";
    case "account_restricted":
      return "Account restricted";
    case "client_invalid":
    case "provider_unavailable":
    case "provider_error":
      return "Needs reconnecting";
  }
}

const lostWords = (c: Connector) => {
  if (c.local?.kind === "vault") return "Can't reach vault";
  if (c.local) return "Needs you";
  return signOutCardWords(c);
};

export function signOutLine(c: Connector): string | null {
  const reason: SignOutReason | null | undefined = c.issue?.signOut?.reason;
  if (!reason) return null;
  const id = connectorId(c);
  switch (reason) {
    case "revoked":
      return "revoked Atlas's sign-in. Reconnect to restore access.";
    case "expired":
      return id === "stripe"
        ? "sign-in expired because Stripe refresh tokens have a fixed lifetime. Reconnect to restore access."
        : "sign-in expired. Reconnect to restore access.";
    case "organization_policy":
      return "organization security policy requires a fresh sign-in. Reconnect to restore access.";
    case "mfa_required":
      return "requires multi-factor verification again. Reconnect and complete verification.";
    case "admin_blocked":
      return "access was blocked by an administrator. Ask your admin to allow Atlas, then reconnect.";
    case "account_disabled":
      return "account is disabled or suspended. Restore the account, then reconnect.";
    case "client_invalid":
      return "needs a fresh sign-in because Atlas's app connection changed. Reconnect to restore access.";
    case "account_restricted":
      return "restricted this account from using Atlas. Check your account status before trying again.";
    case "provider_unavailable":
      return "is temporarily unavailable. Wait a moment and try again or reconnect.";
    case "provider_error":
      return "no longer accepts Atlas's sign-in. Reconnect to restore access.";
  }
}

export function blockedProductsLine(c: Connector): string | null {
  const blocked = c.issue?.blockedProducts;
  if (!blocked?.length) return null;
  return `Not granted on last sign-in: ${blocked.join(", ")}. An admin policy or consent screen may be blocking them. Reconnect to ask again.`;
}

export function lostLine(c: Connector, settingsOpen: boolean): string {
  const after = settingsOpen ? AFTER_SETTINGS[c.id] : undefined;
  if (after) return `needs you. ${after}`;
  const reasonLine = !c.local ? signOutLine(c) : null;
  if (reasonLine) return reasonLine;
  const what = c.local ? (c.issue?.note ?? "stopped reading") : "stopped working";
  return `${what}. Atlas can't read ${c.reads} until ${untilYou(c)}.`;
}

export const connectedRows = (list: readonly Connector[]) => [
  ...list.filter(needsYou),
  ...list.filter((c) => c.status === "on"),
];

export const OPENS: Readonly<Record<string, { label: string; section: Section }>> = {
  crm: { label: "Open People", section: "rolodex" },
  mail_and_calendar: { label: "Open the Calendar", section: "calendar" },
  finance: { label: "See what it found", section: "approvals" },
};

/** On the clock of `zone` when given, else this computer's. */
export function readWhen(at: string, now: Date, zone?: Zone): string {
  const t = Date.parse(at);
  return `read ${daysFrom(t, now.getTime(), zone) === 0 ? clockIn(t, zone) : whenOf(t, now, zone)}`;
}

const sentence = (text: string) => (/[.!?]$/.test(text) ? cap(text) : `${cap(text)}.`);

const stopped = (c: Connector) => cap(c.issue?.note ?? "it stopped reading");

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
  { offline, settingsOpen = false }: { offline: boolean; settingsOpen?: boolean },
): string {
  if (needsYou(c)) {
    const after = settingsOpen ? AFTER_SETTINGS[c.id] : undefined;
    if (after) return after;
    const cant = `Atlas can't read ${c.reads} until ${untilYou(c)}.`;
    const what = stopped(c);
    return what.toLowerCase() === lostWords(c).toLowerCase() ? cant : `${what}; ${cant}`;
  }
  if (offline && !worksOffline(c)) return "Atlas reads it again once it's back.";
  const by = c.identity?.connectedBy ? `Connected by ${c.identity.connectedBy}.` : null;
  return c.issue?.note ?? by ?? c.access?.read?.found ?? allowed(c) ?? sentence(c.what);
}

export function allowed(c: Connector): string | null {
  if (!c.access?.products) return null;
  return c.access.products.join(" · ") || "No products allowed.";
}

export function statusOf(c: Connector, offline: boolean, now: Date, zone?: Zone): string {
  if (offline && !worksOffline(c)) return "Held until Atlas is back online";
  if (needsYou(c)) return stopped(c);
  const setup = setupWords(c);
  if (setup) return setup;
  return c.access?.read?.at ? cap(readWhen(c.access.read.at, now, zone)) : "Working";
}
