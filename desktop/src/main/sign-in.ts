// Signing in, both ways main sees it. Whether the rep's server takes this computer's sign-in (old
// Atlas apps/desktop/src/renderer/lib/daemon-fault.ts): the chat socket can't tell a refused token
// from a network that's down (a refused WebSocket is just a failed one), so main asks the server's
// health check with the token, whose answer `verdictOf` reads: signed out, signed in, or signed in
// with a Plan that stops Atlas. And a provider's sign-in page, opened in
// the rep's own browser, and nothing else: one of each provider's known hosts, or, for an app at
// the rep's own address (n8n, ActiveCampaign), the one public host the engine named for that
// sign-in (docs/adr/2026-10-12-the-sign-in-page-of-an-app-at-the-reps-address-opens-at-its-host.md).
import { lookup } from "node:dns/promises";
import { isIP } from "node:net";
import { clientHeaders } from "../shared/client-version";
import type { ConnectionState } from "../shared/chat-socket";
import { AtlasReach, type Reach } from "../shared/reach";
import { verdictOf } from "../shared/sign-in-verdict";
import { shell } from "electron";
import type { Provider } from "../contract/generated";
import type { OwnSignIn, SignInVerdict } from "../preload/bridge";
import type { Connection } from "./connection";
import { isPublicAddress } from "./mac-route/public-address";
import { app } from "electron";
import type { SignInProvider } from "../preload/bridge";
import { openSignInEdge, signInEdge, signInRelayEdge } from "../preload/edges/sign-in";
import { signOutHere } from "./account";
import { answer } from "./answer";
import { reopenAppImage } from "./appimage";
import { signInThroughBrowser } from "./browser-sign-in";
import { type SignInRelay, signInRelay } from "./sign-in-relay";
import { forgetToken, readConnection, saveConnection, signInServer } from "./connection";
import { computerName } from "./device/this-device";

const CHECK_TIMEOUT_MS = 5_000;

export async function checkSignIn(server: Connection | null): Promise<SignInVerdict> {
  if (!server) return "not-set-up";
  try {
    const response = await fetch(`${server.serverUrl}/health`, {
      headers: clientHeaders(server.token),
      signal: AbortSignal.timeout(CHECK_TIMEOUT_MS),
    });
    return await verdictOf(response);
  } catch {
    return "unreachable";
  }
}

/** Main's own socket to the engine (Compose's), as much of it as the sign-in state follows. */
interface FollowedSocket {
  readonly state: ConnectionState;
  onState(listener: (state: ConnectionState) => void): () => void;
  /** Atlas answers: a dial waiting its turn goes now. */
  reachable(): void;
}

/** How far Atlas is out of reach, kept once for the tray and the window (`shared/reach.ts`),
 * from Compose's socket, the window's chat socket as the window reports it, and every check main
 * makes (the window's and Compose's own); `verdict` is the last word on this computer's sign-in,
 * null until one comes. */
export class SignInState {
  private readonly atlasReach = new AtlasReach();

  get verdict(): SignInVerdict | null {
    return this.atlasReach.verdict;
  }

  get reach(): Reach {
    return this.atlasReach.reach;
  }

  onReach(listener: (reach: Reach) => void): () => void {
    return this.atlasReach.onChange(listener);
  }

  /** Follow Compose's socket: its opening is the server answering, and its dialling again after
   * it was open asks the sign-in check, so the next press can say why. Once Atlas answers on the
   * window's socket, Compose's dials at once rather than at the end of its wait. */
  follow(socket: FollowedSocket, server: () => Connection | null): void {
    this.atlasReach.socket("compose", socket.state);
    socket.onState((state) => {
      this.atlasReach.socket("compose", state);
      if (state === "reconnecting") void this.check(server());
    });
    this.atlasReach.onChange((reach) => {
      if (reach === "open" && socket.state !== "open") socket.reachable();
    });
  }

  /** The window's chat socket moved, as the window reports it; `closed` when the window went. */
  windowSocket(state: ConnectionState): void {
    this.atlasReach.socket("window", state);
  }

  heard(verdict: SignInVerdict): void {
    this.atlasReach.hear(verdict);
  }

  check(server: Connection | null): Promise<SignInVerdict> {
    return this.atlasReach.check(() => checkSignIn(server));
  }
}

/** The only hosts Atlas sends the rep to: where each provider asks for consent. Apollo's authorize
 * address comes from its MCP server's metadata: the MCP server's own, which sends the browser on to
 * Apollo's app, or the app's page itself. An app that signs in through its MCP server is at the
 * host its sign-in server's metadata names as its authorize address (Hunter's, hunter.io,
 * 2026-10-11; Attio's, Close's, folk's, Streak's, Affinity's, Prospeo's, RocketReach's, Anymail
 * Finder's, Findymail's, TheirStack's, Store Leads', Day.ai's, Lusha's, LeadMagic's, Dropcontact's,
 * Bouncer's and Explorium's, 2026-10-12; Explorium's MCP server names no sign-in server, so its
 * own host is one). An app that signs in through its API is at its consent page's host: Copper's,
 * the app Esoteria registers with it, and Tomba's, the authorize address its sign-in server's
 * metadata names (2026-10-12). An app at the rep's own address signs in wherever the rep's
 * instance or account is ("own_address"). Brex's metadata names its accounts server's; Mercury's
 * and Expensify's, their own hosts; Navan's, its Auth0 sign-in; Ramp's, its MCP server's; Stripe's,
 * the Stripe App Marketplace's install page; Link's, its own sign-in; QuickBooks', Intuit's app
 * center; Xero's, Xero Identity's sign-in. The 13 apps reached through their own MCP servers sign
 * in at the authorize address each one's metadata names (2026-10-15): Asana's, at its own host for
 * the app Esoteria registers there; Atlassian's, monday.com's and Airtable's, beside an issuer with
 * a path; the others at their own sign-in hosts. */
const SIGN_IN_HOSTS: Record<Provider, readonly string[] | "own_address"> = {
  dataverse: ["login.microsoftonline.com"],
  zoho_books: [
    "accounts.zoho.com",
    "accounts.zoho.eu",
    "accounts.zoho.in",
    "accounts.zoho.com.au",
    "accounts.zoho.jp",
    "accounts.zohocloud.ca",
    "accounts.zoho.com.cn",
    "accounts.zoho.sa",
    "accounts.zoho.ae",
  ],
  zoho_crm: [
    "accounts.zoho.com",
    "accounts.zoho.eu",
    "accounts.zoho.in",
    "accounts.zoho.com.au",
    "accounts.zoho.jp",
    "accounts.zohocloud.ca",
    "accounts.zoho.com.cn",
  ],
  zoho_desk: [
    "accounts.zoho.com",
    "accounts.zoho.eu",
    "accounts.zoho.in",
    "accounts.zoho.com.au",
    "accounts.zoho.jp",
    "accounts.zohocloud.ca",
    "accounts.zoho.com.cn",
    "accounts.zoho.sa",
    "accounts.zoho.sg",
    "accounts.zoho.ae",
  ],
  custom_mcp: "own_address",
  google: ["accounts.google.com"],
  microsoft: ["login.microsoftonline.com"],
  slack: ["slack.com"],
  hubspot: ["app.hubspot.com"],
  salesforce: ["login.salesforce.com"],
  pipedrive: ["oauth.pipedrive.com"],
  notion: ["api.notion.com"],
  linear: ["linear.app"],
  figma: ["www.figma.com"],
  github: ["github.com"],
  apollo: ["mcp.apollo.io", "app.apollo.io"],
  reddit: ["www.reddit.com", "reddit.com"],
  attio: ["app.attio.com"],
  close: ["app.close.com"],
  folk: ["app.folk.app"],
  streak: ["api.streak.com"],
  dayai: ["day.ai"],
  affinity: ["login.affinity.co"],
  hunter: ["hunter.io"],
  prospeo: ["prod.prospeo.io"],
  rocketreach: ["rocketreach.co"],
  anymailfinder: ["api.anymailfinder.com"],
  findymail: ["app.findymail.com"],
  lusha: ["auth.lusha.com"],
  leadmagic: ["clerk.leadmagic.io"],
  dropcontact: ["mcp.dropcontact.com"],
  bouncer: ["api.usebouncer.com"],
  theirstack: ["api.theirstack.com"],
  storeleads: ["storeleads.app"],
  explorium: ["mcp-v2.explorium.ai"],
  activecampaign: "own_address",
  copper: ["app.copper.com"],
  tomba: ["app.tomba.io"],
  n8n: "own_address",
  brex: ["accounts-api.brex.com"],
  mercury: ["mcp.mercury.com"],
  expensify: ["www.expensify.com"],
  navan: ["login.navan.com"],
  ramp: ["mcp.ramp.com"],
  stripe: ["marketplace.stripe.com"],
  link: ["login.link.com"],
  quickbooks: ["appcenter.intuit.com"],
  xero: ["login.xero.com"],
  intercom: ["mcp.intercom.com"],
  calendly: ["calendly.com"],
  fireflies: ["api.fireflies.ai"],
  dropbox: ["www.dropbox.com"],
  gamma: ["auth.gamma.app"],
  canva: ["www.canva.com"],
  miro: ["mcp.miro.com"],
  atlassian: ["auth.atlassian.com"],
  asana: ["app.asana.com"],
  monday: ["auth.monday.com"],
  clickup: ["mcp.clickup.com"],
  todoist: ["todoist.com"],
  airtable: ["airtable.com"],
};
const HOSTS = new Set(
  Object.values(SIGN_IN_HOSTS).flatMap((hosts) => (hosts === "own_address" ? [] : hosts)),
);

/** A host without the brackets a URL puts round an IPv6 address. */
const bare = (host: string) => host.replace(/^\[|\]$/g, "");

/** Whether `host`, as a URL names it, may be a public one: an address that is, or a name of two
 * labels or more that isn't `localhost`; looking the name up says whether it is. */
function mayBePublic(host: string): boolean {
  const named = bare(host).replace(/\.$/, "").toLowerCase();
  if (isIP(named)) return isPublicAddress(named);
  return named.includes(".") && named !== "localhost" && !named.endsWith(".localhost");
}

/** How main looks a name up: every address it answers. */
async function lookUpHost(host: string): Promise<string[]> {
  return (await lookup(host, { all: true })).map((found) => found.address);
}

/** Whether `url` is an https page with no name or password in it, on one of the providers' sign-in
 * hosts, or, given `own`, on the host the engine named for the sign-in of an app at the rep's own
 * address, a host that may be public. */
export function isSignInPage(url: string, own?: OwnSignIn): boolean {
  let parsed: URL;
  try {
    parsed = new URL(url);
  } catch {
    return false;
  }
  if (parsed.protocol !== "https:" || parsed.username || parsed.password) return false;
  if (!own) return HOSTS.has(parsed.hostname);
  return (
    Object.hasOwn(SIGN_IN_HOSTS, own.provider) &&
    SIGN_IN_HOSTS[own.provider] === "own_address" &&
    typeof own.host === "string" &&
    bare(parsed.hostname) === bare(own.host.toLowerCase()) &&
    mayBePublic(parsed.hostname)
  );
}

/** Whether Atlas opens `url` as a sign-in page (`isSignInPage`), the host of an app at the rep's
 * own address looked up by `lookUp` first: every address it answers must be public, so a name
 * can't point inside the rep's network. A name that can't be found isn't opened. */
export async function opensAsSignIn(
  url: string,
  own?: OwnSignIn,
  lookUp: (host: string) => Promise<string[]> = lookUpHost,
): Promise<boolean> {
  if (!isSignInPage(url, own)) return false;
  if (!own) return true;
  const host = bare(new URL(url).hostname);
  if (isIP(host)) return true;
  try {
    const addresses = await lookUp(host);
    return addresses.length > 0 && addresses.every(isPublicAddress);
  } catch {
    return false;
  }
}

/** Open `url` in the default browser; refuses any page but a provider's sign-in (`own`: the app at
 * the user's own address it is for, and the host the engine named). `relay` hears of a page it
 * opens before the browser does, so its return can come back through the sign-in relay. */
export async function openSignIn(
  url: string,
  own?: OwnSignIn,
  relay?: Pick<SignInRelay, "expect">,
): Promise<void> {
  if (!(await opensAsSignIn(url, own)))
    throw new Error("Atlas only opens a provider's sign-in page.");
  relay?.expect(url);
  await shell.openExternal(url);
}

/** window.atlas.signIn and .openSignIn (preload/edges/sign-in.ts), but signing out: `signIn`
 * holds what the server said of this computer's key. Main answers them first thing, so the user
 * can sign in whatever fails to start after. */
export function answerSignIn(signIn: SignInState): void {
  // One browser sign-in at a time; a second start cancels the first's wait.
  let browserSignIn: AbortController | null = null;
  answer(signInEdge, {
    check: () => signIn.check(readConnection()),
    start: async (_event, provider?: SignInProvider) => {
      browserSignIn?.abort();
      const mine = new AbortController();
      browserSignIn = mine;
      try {
        return await signInThroughBrowser(signInServer(), {
          open: (url) => shell.openExternal(url),
          save: (serverUrl, key) => saveConnection(serverUrl, key),
          name: computerName,
          signal: mine.signal,
          provider: provider === "google" || provider === "microsoft" ? provider : undefined,
        });
      } finally {
        if (browserSignIn === mine) browserSignIn = null;
      }
    },
    cancel: () => browserSignIn?.abort(),
  });
  // While Atlas runs on another computer, a built-in app's sign-in comes back here.
  const relay = signInRelay({
    connection: () => readConnection(),
    fetch: (url, init) => fetch(url, init),
    now: Date.now,
  });
  answer(openSignInEdge, {
    openSignIn: (_event, url: string, own?: OwnSignIn) => openSignIn(url, own, relay),
  });
  answer(signInRelayEdge, { signInRelay: () => relay.port() });
}

/** window.atlas.signIn's signing out and reopening, once what they stop is running: `deviceLine`
 * stops on a sign-out; `updates` installs a ready update on a reopen. */
export function answerSignOut({
  deviceLine,
  updates,
  forget,
}: {
  deviceLine: Promise<{ stop(): void } | null>;
  updates: { state(): { phase: string }; installOnItsOwn(): Promise<string | null> };
  /** Deletes what this computer kept of the user signing out that could reach the next user's
   * server: the desktop's log and crash reports not yet sent. */
  forget: () => Promise<void>;
}): void {
  answer(signInEdge, {
    // Signed out, nothing of this computer's keeps talking to the engine: its Device ends at the
    // gateway (or nothing changes), the device line stops and the key goes, and with it what was
    // kept of this user; then the window has the engine forget this computer and reopens Atlas.
    signOut: async () => {
      await signOutHere(readConnection());
      (await deviceLine)?.stop();
      forgetToken();
      await forget();
    },
    // An ordinary quit installs a ready update and stays closed, so a ready one installs and
    // reopens Atlas itself; if it can't, Atlas reopens as it is.
    reopen: async () => {
      if (updates.state().phase === "ready" && (await updates.installOnItsOwn()) === null) return;
      if (!reopenAppImage(process.env, process.execPath, process.argv.slice(1), process.pid))
        app.relaunch();
      app.quit();
    },
  });
}
