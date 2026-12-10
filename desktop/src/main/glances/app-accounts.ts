// Which app a window's page is on, or whether it is a mail app's, and whether it is of an account
// the user didn't connect there (docs/adr/2026-11-05-glances-are-kept-on-the-users-server.md), so a
// mailbox the user never connected never leaves the Mac.
import {
  APP_SITES,
  type ConnectionListParams,
  type ConnectionListResult,
  type ConnectionView,
} from "../../contract/generated";
import type { SocketConnectionState } from "../../shared/engine-client";
import { hostOf } from "./never-read";

type App = keyof typeof APP_SITES;

/** What names the user's accounts on each app they connected, lowercase, by provider id: each
 * account's address and, where it has them, its workspace's id and address and its CRM account's
 * id, which a page's address may carry (`PAGE_SIGNS`). */
export type ConnectedAccounts = ReadonlyMap<App, ReadonlySet<string>>;

/** The accounts before the engine has said which are connected, and after a read of them failed:
 * none is known, so a page of an app that isn't mail goes only when its address names no
 * workspace or account at all, any of which may be one the user never connected. */
export const UNREAD: ConnectedAccounts = new Map();

export interface AccountsLine {
  readonly state: SocketConnectionState;
  onState(listener: (state: SocketConnectionState) => void): () => void;
  onProfileEvent(type: "connections.changed", listener: () => void): () => void;
  request(method: "connection.list", params: ConnectionListParams): Promise<ConnectionListResult>;
}

/** An email address as a window's title or page address shows one, in any script. */
const ADDRESS = /[\p{L}\p{N}._%+'’-]+@[\p{L}\p{N}-]+(?:\.[\p{L}\p{N}-]+)+/giu;

interface WindowRead {
  app?: string;
  bundleId?: string;
  title?: string;
  url?: string;
}

/** The Mac mail apps that may show a Google or Microsoft account's mailbox and have no page
 * address: each by the name the Mac gives it and its bundle id. */
const MAIL_APPS: readonly (readonly [name: string, bundleId: string])[] = [
  ["Mail", "com.apple.mail"],
  ["Microsoft Outlook", "com.microsoft.Outlook"],
  ["Superhuman", "com.superhuman.electron"],
  ["Mimestream", "com.mimestream.Mimestream"],
  ["Spark Desktop", "com.readdle.SparkDesktop"],
  ["Spark", "com.readdle.smartemail-Mac"],
  ["Airmail", "it.bloop.airmail2"],
  ["Airmail 5", "it.bloop.airmail2"],
  ["HEY", "com.hey.app.desktop"],
  ["Canary Mail", "io.canarymail.mac"],
  ["Thunderbird", "org.mozilla.thunderbird"],
];
const WINDOWS_MAIL_APP_NAMES: readonly string[] = [
  "Outlook",
  "Outlook (new)",
  "Outlook (classic)",
  "Mozilla Thunderbird",
];
const MAIL_BUNDLE_IDS: ReadonlySet<string> = new Set(MAIL_APPS.map(([, id]) => id.toLowerCase()));
const MAIL_APP_NAMES: ReadonlySet<string> = new Set([
  ...MAIL_APPS.map(([name]) => name.toLowerCase()),
  ...WINDOWS_MAIL_APP_NAMES.map((name) => name.toLowerCase()),
]);
/** Mail sites off `APP_SITES`: Superhuman's and HEY's are no app Atlas connects. */
const MAIL_SITES: readonly string[] = ["mail.superhuman.com", "app.hey.com"];
const MAIL_ACCOUNT_APPS: readonly App[] = ["google", "microsoft"];
// How Apple Mail and Outlook for Mac title a mailbox window (the mailbox, the app's separator, the
// account, Apple Mail's counts); a window showing one message is titled by its subject instead.
const APPLE_MAILBOX = /^[^@:–—]+ [–—] [^\s@]+@[^\s@]+(?: \([^()@]*\))?$/u;
const OUTLOOK_MAILBOX = /^[^@:•]+ • [^\s@]+@[^\s@]+$/u;
const MAILBOX_TITLES: ReadonlyMap<string, RegExp> = new Map([
  ["com.apple.mail", APPLE_MAILBOX],
  ["mail", APPLE_MAILBOX],
  ["com.microsoft.outlook", OUTLOOK_MAILBOX],
  ["microsoft outlook", OUTLOOK_MAILBOX],
]);

/** The pages of an app's site that are mail, by app: Gmail's, and Outlook's on the web but for its
 * calendar. A mailbox shows other people's addresses beside its own, so only its title or address
 * naming a connected account and no other address lets it go. */
const MAIL_PAGES: Partial<Record<App, (host: string, path: string) => boolean>> = {
  google: (host) => host === "mail.google.com",
  microsoft: (host, path) => host.startsWith("outlook.") && !/^\/calendar(?:\/|$)/i.test(path),
};

/** The workspace or account an app's page address names: a Slack workspace by its team or Grid
 * org id (app.slack.com/client/T0ACME/…) or its own address (acme.slack.com), a HubSpot account by
 * its portal id, a Linear workspace by its key. A GitHub page's owner is whose repository it is,
 * not whose account, so GitHub has no sign. */
const PAGE_SIGNS: Partial<Record<App, (host: string, path: string) => string | undefined>> = {
  slack: (host, path) =>
    host === "app.slack.com"
      ? /^\/[^/]+\/([TE][A-Z0-9]+)(?:\/|$)/.exec(path)?.[1]
      : host.endsWith(".slack.com")
        ? host
        : undefined,
  hubspot: (_host, path) => /^\/[^/]+\/(\d+)(?:\/|$)/.exec(path)?.[1],
  linear: (host, path) => (host === "linear.app" ? /^\/([^/]+)/.exec(path)?.[1] : undefined),
};

/** The query parameter an app's page address carries its signed-in account's address in:
 * Google's `authuser=dana@acme.com` (its number, `authuser=1`, names no address; its path's
 * `/u/dana@acme.com/` is the same, `GOOGLE_ACCOUNT_PATH`) and Microsoft's `login_hint=`. */
const ACCOUNT_PARAMS: Partial<Record<App, string>> = {
  google: "authuser",
  microsoft: "login_hint",
};
const GOOGLE_ACCOUNT_PATH = /\/u\/([^/]+)(?:\/|$)/g;

/** The query parameter an app's page address may carry its workspace or account's id in, beside
 * or instead of its path: HubSpot's `portalId=`. */
const SIGN_PARAMS: Partial<Record<App, string>> = {
  hubspot: "portalId",
};

/** Whether this window is on an app's signed-in site or a mail app's and is of an account the
 * user didn't connect there: a mail page or mail app that doesn't show it is a mailbox the user
 * connected, or any other page of an app whose address names another workspace or account. Any
 * other window is none of this. */
export function isUnconnectedAccount(read: WindowRead, connected: ConnectedAccounts): boolean {
  const host = hostOf(read.url);
  const app = host === null ? undefined : APPS.find((each) => isOn(host, APP_SITES[each]));
  if (app !== undefined && host !== null && read.url !== undefined) {
    const url = new URL(read.url);
    if (!MAIL_PAGES[app]?.(host, url.pathname)) {
      const signs = signsOf(app, host, url);
      if (connected === UNREAD) return signs.length > 0;
      const own = connected.get(app);
      return own !== undefined && signs.some((sign) => !own.has(sign));
    }
  }
  const apps = app === undefined ? mailAppsOf(read, host) : [app];
  if (apps.length === 0) return false;
  const words = namingWords(read);
  const shown = [...words.matchAll(ADDRESS)].map(([address]) => address.toLowerCase());
  const own = new Set(apps.flatMap((each) => [...(connected.get(each) ?? [])]));
  // An "@" that is part of no address read here may be one the pattern can't read.
  const unread = words.split("@").length - 1 !== shown.length;
  return shown.length === 0 || unread || shown.some((address) => !own.has(address));
}

function signsOf(app: App, host: string, url: URL): string[] {
  const sign = PAGE_SIGNS[app]?.(host, url.pathname);
  const signParam = SIGN_PARAMS[app];
  const ids = signParam === undefined ? [] : rawParams(url, signParam).map(decoded);
  const param = ACCOUNT_PARAMS[app];
  const accounts = [
    ...(param === undefined ? [] : rawParams(url, param)),
    ...(app === "google"
      ? [...url.pathname.matchAll(GOOGLE_ACCOUNT_PATH)].flatMap(([, at]) => at ?? [])
      : []),
  ].map(decoded);
  return [sign, ...ids, ...accounts.filter((account) => account.includes("@"))]
    .filter((name): name is string => !!name)
    .map((name) => name.toLowerCase());
}

/** `url`'s values of query parameter `name` as written, escapes still in: `URLSearchParams` would
 * read a plus address's `+` as a space. */
function rawParams(url: URL, name: string): string[] {
  return url.search
    .slice(1)
    .split("&")
    .map((pair) => pair.split("="))
    .filter(([key]) => decoded(key ?? "") === name)
    .map(([, value]) => value ?? "");
}

/** Follows the user's connected accounts on `line`: read when it opens and on each
 * `connections.changed`, only the latest read's answer kept. */
export function followConnectedAccounts(line: AccountsLine): {
  current(): ConnectedAccounts;
  stop(): void;
} {
  let current: ConnectedAccounts = UNREAD;
  let reads = 0;
  const read = () => {
    const mine = ++reads;
    void line.request("connection.list", {}).then(
      ({ connections }) => {
        if (mine === reads) current = accountsOf(connections);
      },
      () => {
        if (mine === reads) current = UNREAD;
      },
    );
  };
  const stopState = line.onState((state) => {
    if (state === "open") read();
  });
  const stopChanges = line.onProfileEvent("connections.changed", read);
  if (line.state === "open") read();
  return {
    current: () => current,
    stop: () => {
      stopState();
      stopChanges();
    },
  };
}

/** Every account the engine lists, whatever its state: one that needs reconnecting is still the
 * user's own. */
function accountsOf(connections: readonly ConnectionView[]): ConnectedAccounts {
  const accounts = new Map<App, Set<string>>();
  for (const { provider, address, workspace, crm_account: crm } of connections) {
    const names = [address, workspace?.id, workspace?.address, crm?.id].filter(
      (name): name is string => !!name,
    );
    if (names.length === 0 || !isApp(provider)) continue;
    const own = accounts.get(provider) ?? new Set<string>();
    for (const name of names) own.add(name.toLowerCase());
    accounts.set(provider, own);
  }
  return accounts;
}

function isApp(provider: string): provider is App {
  return Object.hasOwn(APP_SITES, provider);
}

const APPS: readonly App[] = Object.keys(APP_SITES).filter(isApp);

function mailAppsOf({ app, bundleId }: WindowRead, host: string | null): readonly App[] {
  const mail = bundleId
    ? MAIL_BUNDLE_IDS.has(bundleId.toLowerCase())
    : MAIL_APP_NAMES.has((app ?? "").toLowerCase());
  return mail || (host !== null && isOn(host, MAIL_SITES)) ? MAIL_ACCOUNT_APPS : [];
}

function namingWords({ app, bundleId, title = "", url = "" }: WindowRead): string {
  const mailbox = MAILBOX_TITLES.get((bundleId || app || "").toLowerCase());
  if (mailbox) return mailbox.test(title) ? title : "";
  return `${title} ${decoded(url)}`;
}

function isOn(host: string, sites: readonly string[]): boolean {
  return sites.some((site) => host === site || host.endsWith(`.${site}`));
}

/** `url` with its escapes decoded, again while it changes (an address escaped twice too), so
 * `authuser=dana%40acme.com` shows its address; as far as it decodes when it holds an escape
 * that isn't one. */
function decoded(url: string): string {
  let text = url;
  for (let times = 0; times < 4; times += 1) {
    const next = decodedOnce(text);
    if (next === text) return text;
    text = next;
  }
  return text;
}

function decodedOnce(text: string): string {
  try {
    return decodeURIComponent(text);
  } catch {
    return text;
  }
}
