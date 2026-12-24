// Signing in, both ways main sees it. The chat socket can't tell a refused token from a network
// that's down, so main asks the server's health check with the token (`checkAnswerOf`); and a
// provider's
// sign-in page opens in the user's own browser, on a known host or the one the engine named
// (docs/adr/2026-10-12-the-sign-in-page-of-an-app-at-the-reps-address-opens-at-its-host.md;
// allow-word: rep).
import { lookup } from "node:dns/promises";
import { isIP } from "node:net";
import { clientHeaders } from "../shared/client-version";
import type { SocketConnectionState } from "../shared/chat-socket";
import { AtlasReach, type Reach } from "../shared/reach";
import { checkAnswerOf, type CheckAnswer } from "../shared/sign-in-verdict";
import { shell } from "electron";
import type { Provider } from "../contract/generated";
import {
  NOT_FORGOTTEN,
  type NotForgotten,
  type OwnSignIn,
  type SignInVerdict,
} from "../preload/bridge";
import type { Connection } from "./connection";
import { isPublicAddress } from "./mac-route/public-address";
import { app } from "electron";
import type { SignInProvider } from "../preload/bridge";
import { openSignInEdge, signInEdge, signInRelayEdge } from "../preload/edges/sign-in";
import { signOutHere } from "./account";
import { answer } from "./answer";
import { reopenAppImage } from "./appimage";
import { signInThroughBrowser } from "./browser-sign-in";
import { OPENED_AT_LOGIN } from "./open-at-login";
import { type SignInRelay, signInRelay } from "./sign-in-relay";
import { onThisComputer } from "../shared/where-atlas-runs";
import {
  CLIENT_HERE_FILE,
  forgetToken,
  readConnection,
  removeSavedClient,
  saveConnection,
  signInServer,
} from "./connection";
import type { StartedDeviceLine } from "./device";
import { computerName } from "./device/this-device";
import { mainFetch } from "./network";

const CHECK_TIMEOUT_MS = 5_000;

export async function checkSignIn(server: Connection | null): Promise<CheckAnswer> {
  if (!server) return { verdict: "not-set-up", keyRefused: false };
  try {
    const response = await mainFetch(`${server.serverUrl}/health`, {
      headers: clientHeaders(server.token),
      signal: AbortSignal.timeout(CHECK_TIMEOUT_MS),
    });
    return await checkAnswerOf(response);
  } catch {
    return { verdict: "unreachable", keyRefused: false };
  }
}

interface FollowedSocket {
  readonly state: SocketConnectionState;
  onState(listener: (state: SocketConnectionState) => void): () => void;
  /** Atlas answers: a dial waiting its turn goes now. */
  reachable(): void;
}

/** How far Atlas is out of reach, kept once for the tray and the window (`shared/reach.ts`),
 * from Compose's socket, the window's chat socket as the window reports it, and every check main
 * makes (the window's and Compose's own); `verdict` is the last word on this computer's sign-in,
 * null until one comes. */
export class SignInState {
  private readonly atlasReach = new AtlasReach();
  private inFlight: { key: string; promise: Promise<SignInVerdict> } | null = null;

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
      if (state === "open") this.inFlight = null;
      this.atlasReach.socket("compose", state);
      if (state === "reconnecting") void this.check(server());
    });
    this.atlasReach.onChange((reach) => {
      if (reach === "open" && socket.state !== "open") socket.reachable();
    });
  }

  /** The window's chat socket moved, as the window reports it; `closed` when the window went. */
  windowSocket(state: SocketConnectionState): void {
    if (state === "open") this.inFlight = null;
    this.atlasReach.socket("window", state);
  }

  heard(verdict: SignInVerdict): void {
    this.inFlight = null;
    this.atlasReach.hear({ verdict, keyRefused: false });
  }

  check(server: Connection | null): Promise<SignInVerdict> {
    const key = server ? `${server.serverUrl}\0${server.token}` : "";
    if (this.inFlight?.key === key) return this.inFlight.promise;
    const promise = this.atlasReach.check(() => checkSignIn(server));
    const entry = { key, promise };
    this.inFlight = entry;
    void promise.finally(() => {
      if (this.inFlight === entry) this.inFlight = null;
    });
    return promise;
  }
}

// The only hosts Atlas sends the user to: where each provider asks for consent, as its sign-in
// server's metadata names it; "own_address": wherever the user's own instance is.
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
  monid: ["clerk.app.monid.ai"],
  treg: ["treg.to"],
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
  gusto: ["mcp.api.gusto.com"],
  docusign: ["account.docusign.com"],
  x: ["x.com"],
  linkedin_publish: ["www.linkedin.com"],
};
/** Where the user approves a key for Atlas instead of an account's connection (`image.sign_in`). */
const KEY_HOSTS = ["openrouter.ai"];
const HOSTS = new Set([
  ...KEY_HOSTS,
  ...Object.values(SIGN_IN_HOSTS).flatMap((hosts) => (hosts === "own_address" ? [] : hosts)),
]);

const bare = (host: string) => host.replace(/^\[|\]$/g, "");

function mayBePublic(host: string): boolean {
  const named = bare(host).replace(/\.$/, "").toLowerCase();
  if (isIP(named)) return isPublicAddress(named);
  return named.includes(".") && named !== "localhost" && !named.endsWith(".localhost");
}

async function lookUpHost(host: string): Promise<string[]> {
  return (await lookup(host, { all: true })).map((found) => found.address);
}

/** Whether `url` is an https page with no name or password in it, on one of the providers' sign-in
 * hosts, or, given `own`, on the host the engine named for an app at the user's own address. */
export function isSignInPage(
  url: string,
  own?: OwnSignIn,
  { selfHosted = false }: { selfHosted?: boolean } = {},
): boolean {
  let parsed: URL;
  try {
    parsed = new URL(url);
  } catch {
    return false;
  }
  const allowHttp = selfHosted && own !== undefined;
  const schemeOk = parsed.protocol === "https:" || (allowHttp && parsed.protocol === "http:");
  if (!schemeOk || parsed.username || parsed.password) return false;
  if (!own) return HOSTS.has(parsed.hostname);
  return (
    Object.hasOwn(SIGN_IN_HOSTS, own.provider) &&
    SIGN_IN_HOSTS[own.provider] === "own_address" &&
    typeof own.host === "string" &&
    bare(parsed.hostname) === bare(own.host.toLowerCase()) &&
    (selfHosted || mayBePublic(parsed.hostname))
  );
}

/** Whether Atlas opens `url` as a sign-in page, the host of an app at the user's own address looked
 * up first: every address it answers must be public on hosted profiles, while self-hosted profiles
 * may also reach apps on localhost, LAN, or Tailscale. */
export async function opensAsSignIn(
  url: string,
  own?: OwnSignIn,
  lookUp: (host: string) => Promise<string[]> = lookUpHost,
  { selfHosted = false }: { selfHosted?: boolean } = {},
): Promise<boolean> {
  if (!isSignInPage(url, own, { selfHosted })) return false;
  if (!own || selfHosted) return true;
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
  {
    own,
    relay,
    selfHosted = false,
  }: { own?: OwnSignIn; relay?: Pick<SignInRelay, "expect">; selfHosted?: boolean } = {},
): Promise<void> {
  if (!(await opensAsSignIn(url, own, lookUpHost, { selfHosted })))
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
          ...(provider === "google" || provider === "microsoft" ? { provider } : {}),
        });
      } finally {
        if (browserSignIn === mine) browserSignIn = null;
      }
    },
    cancel: () => browserSignIn?.abort(),
  });
  const relay = signInRelay({
    connection: () => readConnection(),
    fetch: (url, init) => mainFetch(url, init),
    now: Date.now,
    log: (line) => console.warn(line),
  });
  answer(openSignInEdge, {
    openSignIn: (_event, url: string, own?: OwnSignIn) =>
      openSignIn(url, {
        ...(own !== undefined && { own }),
        relay,
        selfHosted: readConnection()?.selfHosted === true,
      }),
  });
  answer(signInRelayEdge, { signInRelay: () => relay.port() });
}

/** window.atlas.signIn's signing out and reopening, once what they stop is running: `deviceLine`
 * stops on a sign-out; `updates` installs a ready update on a reopen. */
export function answerSignOut({
  deviceLine,
  updates,
  sendMeetings,
  forget,
  onSignedOut,
  onReopen,
}: {
  deviceLine: Promise<Pick<StartedDeviceLine, "stop">>;
  updates: { state(): { phase: string }; installOnItsOwn(): Promise<string | null> };
  /** Stops a meeting still recording and sends it and the recordings waiting, while the key still
   * works. */
  sendMeetings: () => Promise<void>;
  /** Deletes each part of what this computer kept of the user signing out. */
  forget: Readonly<Record<NotForgotten, () => Promise<void>>>;
  /** Called after local sign-out clears client.json's token. */
  onSignedOut?: () => void;
  /** Called right before the app relaunches itself. */
  onReopen?: () => void;
}): void {
  answer(signInEdge, {
    signOut: async () => {
      await sendMeetings().catch((error: unknown) =>
        console.warn(`[sign-out] the meetings didn't all reach Atlas first: ${String(error)}`),
      );
      const active = readConnection();
      await signOutHere(active);
      (await deviceLine).stop();
      if (active && !onThisComputer(active.serverUrl)) {
        removeSavedClient(active.serverUrl);
      }
      forgetToken();
      // This computer's own key belongs to its own Atlas and every computer `atlas connect` set up
      // with it, so only this app's copy goes, and those computers stay signed in.
      forgetToken(CLIENT_HERE_FILE);
      onSignedOut?.();
    },
    forget: async () => {
      const failed: [NotForgotten, unknown][] = [];
      for (const part of NOT_FORGOTTEN)
        await forget[part]().catch((error: unknown) => failed.push([part, error]));
      // Written once the log is emptied, so the log keeps why.
      for (const [part, error] of failed)
        console.warn(`[sign-out] couldn't delete this computer's ${part}: ${String(error)}`);
      return failed.map(([part]) => part);
    },
    reopen: async () => {
      onReopen?.();
      if (updates.state().phase === "ready" && (await updates.installOnItsOwn()) === null) return;
      const args = process.argv.slice(1).filter((arg) => arg !== OPENED_AT_LOGIN);
      if (!reopenAppImage(process.env, process.execPath, args, process.pid)) app.relaunch({ args });
      app.quit();
    },
  });
}
