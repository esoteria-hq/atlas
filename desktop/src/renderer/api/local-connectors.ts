// The connectors Atlas reaches without a sign-in or key, each a tile on the engine's shelves
// (ported
// from old Atlas apps/desktop/src/renderer/views/atlas/ConnectorsData.ts).
import { queryOptions, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import type {
  FeedListResult,
  ObsidianConnectionState,
  ResearchSourceView,
} from "../../contract/generated";
import type { MacConnector, MacConnectorState } from "../../preload/bridge";
import type { IconName } from "../components/icon";
import { folderNames } from "../../shared/mac-folders";
import { onLinux, onWindows, thisMacOrComputer } from "../lib/platform";
import { type Connector, needsYou, useConnectors } from "./connectors";
import { useEngine } from "./engine-context";
import { followed } from "./followed-pages";
import { kept } from "./page-copy";
import { useSelfHosted } from "./self-hosted";
import type { EngineClient } from "../../shared/engine-client";
import { NO_ONEPASSWORD_DETECTED, type OnePasswordDeviceDetection } from "../../shared/onepassword";
import {
  DISCONNECTED_ONEPASSWORD_STATUS,
  ONEPASSWORD_DEVICE_KEY,
  type OnePasswordStatusView,
  useLocalOnePasswordDetection,
  useOnePasswordStatus,
} from "./onepassword";

export const MAC_APPS_KEY = ["mac-apps"] as const;
export const VAULT_KEY = ["obsidian-vault"] as const;
export const MAC_ROUTE_KEY = ["mac-route"] as const;
export const BROWSER_PLACE_KEY = ["browser-place"] as const;
export const PUBLIC_SOURCES_KEY = ["public-research"] as const;
export const PUBLIC_FEEDS_KEY = ["public-feeds"] as const;

const commandsWords = (computer: string) => ({
  what: `Commands on ${computer}, and any app's data, WhatsApp included`,
  reads: `what commands find on ${computer} when you ask`,
  does: `When you ask, Atlas runs commands on ${computer}. To read what no other connector reaches, like your WhatsApp chats or another app's settings, it runs them sealed off by macOS: those can read, but can't change, delete or send anything, reach the internet or open where your passwords are kept. To install a tool, run a script or change files you asked about, it runs them as you, under Execution on ${computer} below. Atlas never runs one that deletes files for good or changes permissions.`,
});

export const MAC_APP_WORDS: Record<
  MacConnector,
  {
    name: string;
    glyph: IconName;
    shelf: string;
    what: string;
    reads: string;
    does: string;
    needs: string;
    refused: string;
    /** What macOS allows takes hold only once Atlas reopens (Full Disk Access). */
    reopens: boolean;
  }
> = {
  imessage: {
    glyph: "chat",
    name: "iMessage",
    shelf: "chat",
    what: "Your texts, on this Mac",
    reads: "the messages on this Mac",
    does: "Atlas reads your texts on this Mac when it needs them, and sends the replies you ask for.",
    needs:
      "Your Mac doesn't let Atlas into Messages yet. In System Settings, turn on Atlas under Full Disk Access, then reopen Atlas.",
    refused: "needs Full Disk Access in System Settings",
    reopens: true,
  },
  apple_notes: {
    glyph: "doc",
    name: "Apple Notes",
    shelf: "docs",
    what: "Your notes, on this Mac",
    reads: "your notes on this Mac",
    does: "Atlas reads your notes on this Mac when it needs them, and saves new ones you ask for. Nothing is copied off your Mac.",
    needs:
      "Your Mac doesn't let Atlas into Notes yet. In System Settings, under Automation, turn on Notes for Atlas.",
    refused: "needs Automation for Notes in System Settings",
    reopens: false,
  },
  mac_files: {
    glyph: "folder",
    name: "Files",
    shelf: "docs",
    what: "Any file on this Mac, when you ask",
    reads: "any file on this Mac when you ask, and on its own the folders you leave on",
    does: "When you ask, Atlas finds, reads, opens and changes files anywhere on this Mac, never where your passwords are kept. Anything it deletes or replaces goes to the Trash, and a file leaves your Mac only when you ask Atlas to take it somewhere.",
    needs:
      "Allow Atlas into these folders in System Settings, under Files and Folders, or leave those folders out here.",
    refused: "needs your folders allowed in System Settings",
    reopens: false,
  },
  mac_commands: {
    glyph: "term",
    name: "Commands",
    shelf: "code",
    ...commandsWords("this Mac"),
    needs:
      "To read other apps' data, like WhatsApp's, turn on Atlas under Full Disk Access in System Settings, then reopen Atlas.",
    refused: "needs Full Disk Access in System Settings",
    reopens: true,
  },
  mac_apps: {
    glyph: "computer",
    name: "Apps",
    shelf: "chat",
    what: "Any app on this Mac, in the background",
    reads: "the window of the app Atlas works in, while you're in a chat with it",
    does: "When you ask in a chat, Atlas works in an app on this Mac for you, such as Notes, Finder or Keynote, in the background: it doesn't take your screen or move your cursor. It stops and asks you before it deletes anything, messages anyone, pays, installs software or changes a setting, and it never types a password.",
    needs:
      "In System Settings, under Privacy & Security, turn on Atlas under Accessibility and under Screen Recording, then reopen Atlas.",
    refused: "needs Accessibility and Screen Recording in System Settings",
    reopens: true,
  },
  mac_screen_control: {
    glyph: "computer",
    name: "Full-screen control",
    shelf: "chat",
    what: "Your whole screen, when you approve a task in chat",
    reads: "your active display, only while you approve a full-screen session in chat",
    does: "Off by default. When you approve a session card in chat, Atlas takes over your cursor and focus on your active display to reach system menus, dialogs or drag across apps. An active border stays visible and you can stop immediately at any time with Cmd+Shift+Escape, by moving your mouse or pressing a key, or clicking Stop.",
    needs:
      "In System Settings, under Privacy & Security, turn on Atlas under Accessibility and under Screen Recording, then reopen Atlas.",
    refused: "needs Accessibility and Screen Recording in System Settings",
    reopens: true,
  },
  mac_contacts: {
    glyph: "people",
    name: "Contacts",
    shelf: "chat",
    what: "Your contacts, on this Mac",
    reads: "the people in Contacts on this Mac",
    does: "Atlas finds people in your Mac's Contacts by name, number or email when it needs them, and names the people in your texts. It never changes a contact, and nothing is copied off your Mac.",
    needs:
      "Your Mac doesn't let Atlas into Contacts yet. In System Settings, under Privacy & Security, turn on Contacts for Atlas.",
    refused: "needs Contacts access in System Settings",
    reopens: false,
  },
  apple_mail: {
    glyph: "mail",
    name: "Mail",
    shelf: "mail_and_calendar",
    what: "Your mail in Mail.app, on this Mac",
    reads: "the mail in Mail.app on this Mac",
    does: "Atlas reads the mail in every account in Mail.app when it needs it, without marking anything read, and saves the drafts you ask for in Drafts. It never sends from Mail.app.",
    needs:
      "Your Mac doesn't let Atlas into Mail yet. In System Settings, under Automation, turn on Mail for Atlas.",
    refused: "needs Automation for Mail in System Settings",
    reopens: false,
  },
};

/** Commands' tile line and what it does off a Mac, where no sealed box reads: commands run as the
 * user on `computer`. */
const commandsAsYou = (computer: string) => ({
  what: `Commands on ${computer}, run as you`,
  does: `When you ask, Atlas runs commands on ${computer} as you: to install a tool, run a script or change files you asked about, under Execution on this computer below. Atlas never runs one that deletes files for good or changes permissions.`,
});

/** What a tile says on a Windows PC where the Mac's words name a Mac or its apps. */
const ON_WINDOWS: Partial<Record<MacConnector, { what: string; does: string }>> = {
  mac_commands: commandsAsYou("this PC"),
  mac_apps: {
    what: "Any app on this PC, in the background",
    does: "When you ask in a chat, Atlas works in an app on this PC for you, such as Notepad, File Explorer or Excel, in the background: it doesn't take your screen or move your cursor. It stops and asks you before it deletes anything, messages anyone, pays, installs software or changes a setting, and it never types a password. It can't work in an app running as administrator.",
  },
  mac_screen_control: {
    what: "Your whole screen on this PC, when you approve a task in chat",
    does: "Off by default. When you approve a session card in chat, Atlas takes over your cursor and focus on your active display to reach system menus, dialogs or drag across apps. An active border stays visible and you can stop immediately at any time with Ctrl+Alt+Escape, by moving your mouse or pressing a key, or clicking Stop.",
  },
};

/** What a tile says on Linux, where Commands and Apps run on this computer. */
const ON_LINUX: Partial<
  Record<
    MacConnector,
    { what: string; does: string; needs?: string; refused?: string; reopens?: boolean }
  >
> = {
  mac_commands: commandsAsYou("this computer"),
  mac_apps: {
    what: "Any app on this computer, in the background",
    does: "When you ask in a chat, Atlas works in an app on this computer for you, such as LibreOffice, Files or a browser, in the background: it doesn't take your screen or move your cursor. It stops and asks you before it deletes anything, messages anyone, pays, installs software or changes a setting, and it never types a password.",
    needs:
      "Atlas needs an X11 session with desktop accessibility (AT-SPI2) running to drive apps on this computer.",
    refused: "needs X11 and desktop accessibility (AT-SPI2)",
    reopens: false,
  },
  mac_screen_control: {
    what: "Your whole screen on this computer, when you approve a task in chat",
    does: "Off by default. When you approve a session card in chat, Atlas takes over your cursor and focus on your active display to reach system menus, dialogs or drag across apps. An active border stays visible and you can stop immediately at any time with Ctrl+Shift+Escape or by clicking Stop.",
    needs:
      "Atlas needs an X11 session with desktop accessibility (AT-SPI2) running for full-screen control on this computer.",
    refused: "needs X11 and desktop accessibility (AT-SPI2)",
    reopens: false,
  },
};

/** What a public research source reads, where Atlas has words for it. */
const PUBLIC_READS: Readonly<Record<string, string>> = {
  hacker_news: "public Hacker News stories and comments",
  polymarket: "public Polymarket markets and prices",
};

/**
 * The research sources the user can switch here; the rest wait for this Atlas to switch them on.
 */
export const SWITCHABLE = ["hacker_news", "polymarket"] as const;
export type SwitchableSource = (typeof SWITCHABLE)[number];
export const switchable = (id: string): SwitchableSource | null =>
  SWITCHABLE.find((one) => one === id) ?? null;

/** Every tile Atlas reaches without a sign-in or key, in the page's order. */
export function useLocalConnectors(): Connector[] {
  return [...useThisComputerConnectors(useOnCloudComputer()), ...usePublicResearchConnectors()];
}

/** The connectors that need the user, for the rail: the engine's, and this computer's. */
export function useLostConnectors(): Connector[] {
  const engine = useConnectors().data?.connectors ?? [];
  return [...engine, ...useThisComputerConnectors(false)].filter(needsYou);
}

function useOnCloudComputer(): boolean {
  const engine = useEngine();
  const place = useQuery({
    queryKey: BROWSER_PLACE_KEY,
    queryFn: () => engine.request("browser.health", {}),
    select: ({ browser }) => (browser ?? "cloud_computer") === "cloud_computer",
    ...followed("browser"),
  });
  return place.data === true;
}

/** Whether Atlas's Chrome can't start on this computer, as the health line says. */
export function useChromeCantStart(): boolean {
  const engine = useEngine();
  const said = useQuery({
    queryKey: BROWSER_PLACE_KEY,
    queryFn: () => engine.request("browser.health", {}),
    select: ({ why }) => why !== null,
    ...followed("browser"),
  });
  return said.data === true;
}

function useThisComputerConnectors(withRoute: boolean): Connector[] {
  const queries = useQueryClient();
  const selfHosted = useSelfHosted();
  const mac = useQuery({ queryKey: MAC_APPS_KEY, queryFn: () => window.atlas.mac.read() });
  const route = useQuery({
    queryKey: MAC_ROUTE_KEY,
    enabled: !selfHosted,
    queryFn: () => window.atlas.mac.route(),
  });
  const vault = useQuery({ queryKey: VAULT_KEY, queryFn: () => window.atlas.obsidian.read() });
  const onepassword = useOnePasswordStatus();
  const onepasswordDevice = useLocalOnePasswordDetection();
  useEffect(() => {
    const again = () => {
      void queries.invalidateQueries({ queryKey: MAC_APPS_KEY });
      void queries.invalidateQueries({ queryKey: VAULT_KEY });
      void queries.invalidateQueries({ queryKey: ONEPASSWORD_DEVICE_KEY });
    };
    window.addEventListener("focus", again);
    return () => window.removeEventListener("focus", again);
  }, [queries]);
  const showOnePassword =
    Boolean(onepassword.data?.connected) ||
    Boolean(onepassword.data?.pairing_error) ||
    Boolean(onepassword.data?.detected_on_device) ||
    onepasswordDevice.data?.detected === true;
  return [
    ...(mac.data ?? []).map(macTile),
    ...(!selfHosted && withRoute && typeof route.data === "boolean" ? [routeTile(route.data)] : []),
    ...(vault.data ? [vaultTile(vault.data)] : []),
    ...(showOnePassword
      ? [
          onepasswordTile(
            onepassword.data ?? DISCONNECTED_ONEPASSWORD_STATUS,
            onepasswordDevice.data ?? NO_ONEPASSWORD_DETECTED,
          ),
        ]
      : []),
  ];
}

/** Public research's sources, kept (the page copy) and read ahead with Connectors. */
export const publicSourcesQuery = (engine: EngineClient) =>
  queryOptions({
    queryKey: PUBLIC_SOURCES_KEY,
    queryFn: () => engine.request("research.sources", {}),
    ...kept,
  });

/** The public feeds the user added, kept and read ahead with Connectors. */
export const publicFeedsQuery = (engine: EngineClient) =>
  queryOptions({
    queryKey: PUBLIC_FEEDS_KEY,
    queryFn: () => engine.request("research.feed_list", {}),
    ...kept,
  });

/** Public research's tiles: its sources, and the feeds the user adds. */
function usePublicResearchConnectors(): Connector[] {
  const engine = useEngine();
  const selfHosted = useSelfHosted();
  const sources = useQuery(publicSourcesQuery(engine));
  const feeds = useQuery(publicFeedsQuery(engine));
  const showFeeds =
    feeds.data != null && (!selfHosted || feeds.data.available || feeds.data.feeds.length > 0);
  const visibleSources = (sources.data?.sources ?? []).filter(
    (source) => !selfHosted || source.available || source.enabled,
  );
  return [
    ...visibleSources.map(publicTile),
    ...(showFeeds && feeds.data ? [feedsTile(feeds.data)] : []),
  ];
}

/** An app on this Mac: off, on, or switched on but still kept out by macOS. Its tile, card and
 * Manage panel each say it from this one state. */
export type MacAppState = "off" | "on" | "kept";

export const macAppState = (app: MacConnectorState): MacAppState =>
  !app.on ? "off" : app.needsPermission ? "kept" : "on";

const TILE_STATUS = { off: "off", on: "on", kept: "need" } as const satisfies Record<
  MacAppState,
  Connector["status"]
>;

/** An app's words as this computer shows them: Commands names it by `thisMacOrComputer`, and on
 * Windows and Linux their own words (`ON_WINDOWS`, `ON_LINUX`) replace a Mac's. */
export function macAppWords(connector: MacConnector): (typeof MAC_APP_WORDS)[MacConnector] {
  const words = MAC_APP_WORDS[connector];
  const here =
    connector === "mac_commands" ? { ...words, ...commandsWords(thisMacOrComputer()) } : words;
  const offAMac = onWindows() ? ON_WINDOWS : onLinux() ? ON_LINUX : {};
  return { ...here, ...offAMac[connector] };
}

function macTile(app: MacConnectorState): Connector {
  const words = macAppWords(app.connector);
  const state = macAppState(app);
  const refused = (app.folders ?? []).filter((f) => f.needsPermission).map((f) => f.folder);
  return {
    id: app.connector,
    name: words.name,
    monogram: monogramOf(words.name),
    shelf: words.shelf,
    what: words.what,
    reads: words.reads,
    status: TILE_STATUS[state],
    connect: null,
    copy: { glyph: words.glyph, purpose: words.does },
    issue: {
      note:
        state === "kept"
          ? refused.length
            ? `needs access to ${folderNames(refused)} in System Settings`
            : words.refused
          : null,
    },
    local: { kind: "mac", app },
  };
}

/** The cloud computer's browsing through this Mac's internet connection: on or off. */
function routeTile(on: boolean): Connector {
  return {
    id: "mac_route",
    name: "Browsing through this Mac",
    monogram: "BR",
    shelf: "research",
    what: "Sites see your Mac's address when Atlas browses",
    reads: "nothing on this Mac: it only carries the cloud computer's web pages",
    status: on ? "on" : "off",
    connect: null,
    copy: {
      glyph: "globe",
      purpose:
        "The cloud computer reaches websites through this Mac's internet connection while this Mac is awake with Atlas open, so sites see the address your own sign-ins come from. When this Mac sleeps or Atlas quits, browsing goes back to the cloud.",
    },
    local: { kind: "route", on },
  };
}

/** The Obsidian vault on this computer: chosen, chosen but out of reach, or not yet. */
function vaultTile(state: ObsidianConnectionState): Connector {
  return {
    id: "obsidian",
    name: "Obsidian",
    monogram: "OB",
    shelf: "docs",
    what: "Notes in the vault you choose",
    reads: "the notes in your vault",
    status: state.connected ? (state.problem ? "need" : "on") : "off",
    connect: null,
    copy: {
      purpose:
        "Atlas looks up and edits notes in your vault when you ask. It does no background reading. Keep Atlas running on this computer to reach the vault.",
    },
    identity: { account: state.connected ? state.vault : null },
    issue: { note: state.connected && state.problem ? "can't reach its vault" : null },
    local: { kind: "vault", state },
  };
}

/** 1Password on this computer or browser relay: connects per-login without a shared vault. */
function onepasswordTile(
  status: OnePasswordStatusView,
  device: OnePasswordDeviceDetection,
): Connector {
  const version = status.app_version ?? device.app_version;
  const detected = status.detected_on_device || device.detected;
  const platform = status.detected_platform ?? device.platform;
  return {
    id: "onepassword",
    name: "1Password",
    monogram: "1P",
    shelf: "operations",
    what: "Fill website logins through 1Password without a shared vault",
    reads: "nothing permanently: you approve 1 to 5 logins per 10-minute session",
    status: status.connected ? (status.pairing_error ? "need" : "on") : "off",
    connect: null,
    copy: {
      purpose:
        "No shared vault required. Atlas asks you to approve 1 to 5 logins at a time with a 10-minute lease and fills them directly into the browser without saving passwords.",
    },
    identity: { account: status.connected ? (status.account_label ?? "1Password") : null },
    access: {
      read: {
        found: status.connected
          ? (status.active_leases ?? 0) > 0
            ? `${status.active_leases ?? 0} active 10-min ${(status.active_leases ?? 0) === 1 ? "lease" : "leases"}`
            : "Brokered per-login"
          : detected
            ? `${platform ?? "Detected"}${version ? ` · v${version}` : ""}`
            : null,
      },
    },
    issue: { note: status.pairing_error ?? null },
    local: { kind: "onepassword", status, device },
  };
}

/** A public research source: on, off, or not switched on for this Atlas yet. */
function publicTile(source: ResearchSourceView): Connector {
  return {
    id: source.id,
    name: source.name,
    monogram: monogramOf(source.name),
    shelf: "research",
    what: source.description,
    reads: PUBLIC_READS[source.id] ?? `what ${source.name} makes public`,
    status: source.enabled
      ? "on"
      : source.available && switchable(source.id)
        ? "off"
        : "unavailable",
    connect: null,
    local: { kind: "public", source },
  };
}

/** The public RSS and Atom feeds: on once the user adds one. */
function feedsTile(read: FeedListResult): Connector {
  const n = read.feeds.length;
  return {
    id: "public_feeds",
    name: "RSS and Atom feeds",
    monogram: "RS",
    shelf: "research",
    what: "Public news and blog feeds you add",
    reads: "the public feeds you add",
    status: n ? "on" : "off",
    connect: null,
    copy: { purpose: read.notice },
    access: { read: { found: n ? `${n} ${n === 1 ? "feed" : "feeds"}` : null } },
    local: { kind: "feeds", read },
  };
}

function monogramOf(name: string): string {
  const words = name.split(/\s+/).filter(Boolean);
  const two = words.length > 1 ? `${words[0]?.[0]}${words[1]?.[0]}` : name.slice(0, 2);
  return two.toUpperCase();
}
