// window.atlas in the website: what a browser does itself at the server's own address, with the
// website's key in its cookie (the page never holds it). Everything that needs the rep's own
// computer (the keys, Dictate and Compose over other apps, meetings, the capsule, this Mac's apps
// and files, Obsidian, updates) answers that it isn't here; the engine still reaches the rep's Mac
// over its device line while the Atlas app runs there.
import {
  answerOf,
  contractAnswer,
  COULDNT_EMAIL_INVITE,
  inviteOf,
  refusalOf,
} from "../src/shared/gateway-answer";
import {
  type AccountView,
  type BillingCancelReason,
  type BillingStep,
  isAccountSignOutResult,
  isAccountView,
  isBillingView,
  isPlanView,
} from "../src/contract/generated";
import type {
  AtlasBridge,
  GrantState,
  GrantStates,
  MainWindowPage,
  UpdateState,
} from "../src/preload/bridge";
import { AtlasReach } from "../src/shared/reach";
import type { DraftFile, DraftSnapshot } from "../src/preload/drafts";
import { HEALTHY, type KeysHealth } from "../src/shared/key-health";
import { isDriveFileLink } from "../src/shared/drive-file-links";
import { openCardBox } from "./card-box";
import { DEFAULT_KEYS } from "../src/shared/keys";
import { isRecord, readJson } from "../src/shared/narrow";
import { checkAnswerOf, type CheckAnswer } from "../src/shared/sign-in-verdict";
import {
  COULDNT_CHANGE_PLAN,
  COULDNT_OPEN_STRIPE,
  isStripePortal,
} from "../src/shared/stripe-portal";
import { version } from "../package.json";
import { CLIPBOARD_TEXT_LIMIT } from "../src/shared/clipboard";
import { browserAlerts, webAlerts } from "./alerts";
import { webVoice } from "./voice";
import type { Hearing, HeardOutcome } from "../src/preload/bridge";

/** What a browser can't do, in the rep's words. */
export const NEEDS_THE_APP = "That needs the Atlas app on your computer.";

const ONBOARDED = "atlas.onboarded";
const DRAFTS = "atlas.drafts";
const ALERT_DEVICE = "atlas.alert-device";

const notHere = async (): Promise<never> => {
  throw new Error(NEEDS_THE_APP);
};
const nothing = () => () => undefined;

/** The keys belong to the Atlas app: in a browser they are as they'd start, and never heard. */
const KEYS: KeysHealth = { ...HEALTHY, app: "Atlas" };

const UPDATED: UpdateState = {
  current: version,
  latest: null,
  available: false,
  tooOld: false,
  tooOldBecause: null,
  checks: false,
  canUpdate: false,
  phase: "idle",
  channel: "stable",
  progress: null,
  error: null,
  minVersion: null,
  currentBuild: null,
  targetBuild: null,
  latestNotes: null,
  currentNotes: null,
  justUpdated: false,
  moveRequired: false,
};

/** What needs the rep's own computer: it isn't here, or does nothing. */
const ONLY_ON_A_COMPUTER: Pick<
  AtlasBridge,
  | "obsidian"
  | "meetings"
  | "keys"
  | "mainWindow"
  | "updates"
  | "mac"
  | "capsule"
  | "developer"
  | "dock"
> = {
  developer: false,
  dock: { setBadge: () => undefined },
  obsidian: {
    read: notHere,
    connect: notHere,
    disconnect: notHere,
  },
  meetings: {
    state: async () => ({ state: "idle" }),
    start: notHere,
    stop: async () => undefined,
    onState: nothing,
  },
  keys: {
    now: () => DEFAULT_KEYS,
    choose: async () => NEEDS_THE_APP,
    capture: () => undefined,
    onChange: nothing,
    health: async () => KEYS,
    onHealth: nothing,
    retry: async () => KEYS,
    fixGlobeKey: async () => KEYS,
  },
  mainWindow: {
    takeNavigation: async () => backFromStripe(),
    // Back from Stripe in the same tab may only change the address's #, without a reload.
    onNavigate: (listener) => {
      window.addEventListener("hashchange", listener);
      return () => window.removeEventListener("hashchange", listener);
    },
    isFullScreen: async () => false,
    onFullScreen: nothing,
    // A browser tab's own visibility is honest: hidden behind another tab or a minimised window.
    isShown: async () => document.visibilityState === "visible",
    onShown: (listener) => {
      const told = () => listener(document.visibilityState === "visible");
      document.addEventListener("visibilitychange", told);
      return () => document.removeEventListener("visibilitychange", told);
    },
  },
  updates: {
    state: async () => UPDATED,
    check: async () => undefined,
    onPrepare: nothing,
    prepared: () => undefined,
    onState: nothing,
    install: async () => "The website is always the newest Atlas.",
    stopAndInstall: async () => "The website is always the newest Atlas.",
    moveToApplications: async () => NEEDS_THE_APP,
    setChannel: async () => UPDATED,
  },
  mac: {
    read: async () => [],
    readQuietly: async () => [],
    switchOn: notHere,
    switchOff: notHere,
    switchFolder: notHere,
    openSettings: async () => undefined,
    reopen: async () => undefined,
    file: async () => null,
    openFile: async () => false,
    readFile: async () => null,
    route: async () => null,
    switchRoute: async () => null,
    glances: async () => null,
    switchGlances: async () => null,
    holdGlances: async () => undefined,
    releaseGlances: async () => undefined,
    glancePrivacy: async () => ({ apps: [], hosts: [], pausedUntil: null }),
    setGlanceBlocked: async (apps, hosts) => ({ apps, hosts, pausedUntil: null }),
    pauseGlances: async () => ({ apps: [], hosts: [], pausedUntil: null }),
  },
  capsule: {
    onView: nothing,
    onMic: nothing,
    sendMic: () => undefined,
    onCue: nothing,
    act: () => undefined,
  },
};

/** What a browser does itself. */
const THE_BROWSERS_OWN: Pick<AtlasBridge, "links" | "files" | "pages" | "canvases"> = {
  links: {
    open: (url) => {
      if (/^(https?|mailto):/i.test(url)) window.open(url, "_blank", "noopener,noreferrer");
    },
    openDriveFile: (link) => {
      if (isDriveFileLink(link)) window.open(link, "_blank", "noopener,noreferrer");
    },
  },
  files: {
    saveToDownloads: async (name, bytes) => {
      const link = document.createElement("a");
      link.href = URL.createObjectURL(new Blob([new Uint8Array(bytes)]));
      link.download = name;
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 60_000);
      return name;
    },
  },
  pages: {
    // A blob address of the page, which the side pane's sandboxed frame loads without this
    // site's origin, as the desktop's sealed atlas-page: does.
    serve: async (html) => URL.createObjectURL(new Blob([html], { type: "text/html" })),
    // Served sealed by the engine at `/mcp-apps/<cardId>` behind a strict sandbox CSP
    // (`atlas/api/mcp_app_web.py`), authenticated via the site's cookie or a signed view token.
    serveApp: async (html, origins) => webMcpAppUrl(html, origins),
  },
  canvases: {
    // The engine draws it under a policy that sandboxes it to scripts alone, behind this site's
    // sign-in (atlas/api/canvas_pages.py); a frame here can't be printed, so there's no PDF.
    serve: async ({ fileId, theme }) =>
      `/canvases/${encodeURIComponent(fileId)}?theme=${encodeURIComponent(theme)}`,
  },
};

export function webBridge(): AtlasBridge {
  // The window's Compose listener: the website's own voice hands it the words of each press.
  let heard: ((hearing: Hearing) => Promise<HeardOutcome>) | null = null;
  const thisWebsiteDevice = websiteDevice();
  const atlasReach = new AtlasReach();
  return {
    ...ONLY_ON_A_COMPUTER,
    ...THE_BROWSERS_OWN,
    // Leased under this browser's Device at the gateway, as a computer leases under its own.
    alerts: webAlerts(
      async () =>
        (await thisWebsiteDevice()) ?? kept(ALERT_DEVICE, () => `website-${crypto.randomUUID()}`),
    ),
    browserAlerts: browserAlerts(),
    platform: "web",
    clipboard: {
      readText: notHere,
      writeText: async (text) => {
        if (text.length > CLIPBOARD_TEXT_LIMIT) return false;
        await navigator.clipboard.writeText(text);
        return true;
      },
    },
    drafts: drafts(),
    connection: async () => ({
      serverUrl: location.origin,
      token: "",
      ...(isSelfHostedWeb() ? { selfHosted: true } : {}),
    }),
    openSignIn: async (url) => {
      window.open(url, "_blank", "noopener");
    },
    // The website reaches Esoteria's server, whose sign-ins come back to it.
    signInRelay: async () => null,
    reach: reach(atlasReach),
    signIn: signIn(atlasReach),
    thisDevice: async () => (await thisWebsiteDevice()) ?? "website",
    grants: {
      read: async () => grants(),
      ask: async (key) => (key === "mic" ? askMicrophone() : "unknown"),
      openSettings: async () => undefined,
      reopen: async () => undefined,
      lost: async () => [],
      letLostGo: async () => undefined,
      onLost: nothing,
    },
    onboarding: {
      isFinished: async () => read(ONBOARDED) === "yes",
      finish: async () => {
        write(ONBOARDED, "yes");
      },
    },

    account: {
      get: readAccount,
      signOut: async (deviceId) =>
        signOutAt(`/account/devices/${encodeURIComponent(deviceId)}/sign-out`),
      plan: async () => {
        const answer = await fetch("/account/plan", { credentials: "same-origin" });
        if (answer.status === 404) return null;
        if (!answer.ok) throw new Error(`The Plan read failed with ${answer.status}.`);
        return contractAnswer(answer, isPlanView);
      },
      openPlan: async (asked) => window.location.assign(asked ? "/plan?delete=1" : "/plan"),
      // The Plan's page, as the app opens it: it offers each Plan on offer (on a guest's free
      // week, each in its place), so the user chooses whose AI key Atlas runs on.
      startPlan: async () => window.location.assign("/plan"),
      billing: async () => {
        const answer = await fetch("/account/billing", { credentials: "same-origin" }).catch(
          () => null,
        );
        return answer?.ok ? await contractAnswer(answer, isBillingView) : null;
      },
      openBilling: async (to) => openBilling(to),
      cancelPlan: async (reason) => setRenewing(false, reason),
      keepPlan: async () => setRenewing(true, null),
      cardBox: openCardBox,
      // Null only for a server without invites; out of reach or failing, it rejects, so Settings
      // offers Try again.
      invite: async () => inviteOf(await fetch("/account/invite", { credentials: "same-origin" })),
      emailInvite: async () => {
        const answer = await fetch("/account/invite/email", {
          method: "POST",
          credentials: "same-origin",
        }).catch(() => null);
        if (answer?.ok) return null;
        return refusalOf(await answerOf(answer)) ?? COULDNT_EMAIL_INVITE;
      },
    },
    compose: {
      takesKey: () => undefined,
      onHeard: (listener) => {
        heard = listener;
        return () => {
          if (heard === listener) heard = null;
        };
      },
    },
    voice: webVoice(() => heard),
  };
}

/** With no main, the page keeps the one connection state itself, its own socket the only one. */
function reach(atlasReach: AtlasReach): AtlasBridge["reach"] {
  return {
    now: async () => atlasReach.reach,
    onChange: (listener) => atlasReach.onChange(listener),
    report: (state) => atlasReach.socket("window", state),
    // The website's Atlas is never on the computer it's read on.
    cantStart: async () => null,
  };
}

/** Signing in and out are the website's own pages at the gateway; each check is heard into the
 * page's one connection state. */
function signIn(atlasReach: AtlasReach): AtlasBridge["signIn"] {
  const answer = async (): Promise<CheckAnswer> => {
    try {
      return await checkAnswerOf(await fetch("/health", { credentials: "same-origin" }));
    } catch {
      return { verdict: "unreachable", keyRefused: false };
    }
  };
  return {
    check: () => atlasReach.check(answer),
    start: async () => {
      signInPage();
      return new Promise(() => undefined);
    },
    cancel: async () => undefined,
    signOut: async () => {
      await signOutAt("/account/sign-out").catch(() => undefined);
    },
    // No main here to empty the browser storage: the window's owners forget what they keep.
    forget: async () => [],
    reopen: async () => signInPage(),
  };
}

async function readAccount(): Promise<AccountView | null> {
  const answer = await fetch("/account", { credentials: "same-origin" });
  if (answer.status === 404) return null;
  if (!answer.ok) throw new Error(`The Account read failed with ${answer.status}.`);
  return contractAnswer(answer, isAccountView);
}

/** This browser's Device at the gateway, asked once a bridge. */
function websiteDevice(): () => Promise<string | null> {
  let here: Promise<string | null> | null = null;
  return () => {
    here ??= readAccount().then(
      (account) => account?.devices.find((device) => device.here)?.id ?? null,
      () => null,
    );
    return here;
  };
}

/** To the sign-in page, coming back here after. */
function signInPage(): void {
  const here = location.pathname + location.search;
  location.assign(`/sign-in?${new URLSearchParams({ next: here })}`);
}

/** Signs a Device out at `path`; how many were. */
async function signOutAt(path: string): Promise<number> {
  const answer = await fetch(path, { method: "POST", credentials: "same-origin" });
  if (!answer.ok) throw new Error(`The server answered ${answer.status}.`);
  return (await contractAnswer(answer, isAccountSignOutResult)).signed_out;
}

/** The microphone as the browser says it; the rest are the app's. */
async function grants(): Promise<GrantStates> {
  return {
    mic: await microphone(),
    accessibility: "unknown",
    input_monitoring: "unknown",
    screen_recording: "unknown",
    meeting_audio: "unknown",
    browser_calls: "unknown",
    folders: "unknown",
    full_disk_access: "unknown",
  };
}

async function microphone(): Promise<GrantState> {
  try {
    const status = await navigator.permissions.query({ name: "microphone" });
    return status.state === "granted" ? "granted" : status.state === "denied" ? "denied" : "prompt";
  } catch {
    return "unknown";
  }
}

async function askMicrophone(): Promise<GrantState> {
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    for (const track of stream.getTracks()) track.stop();
    return "granted";
  } catch {
    return "denied";
  }
}

/** Draft text kept in this browser; a draft's files stay only while the page is open. */
function drafts(): AtlasBridge["drafts"] {
  const files = new Map<string, DraftFile[]>();
  const texts = (): Record<string, string> => {
    const kept = readJson(read(DRAFTS) ?? "{}");
    if (!isRecord(kept)) return {};
    return Object.fromEntries(
      Object.entries(kept).flatMap(([key, text]) =>
        typeof text === "string" ? [[key, text]] : [],
      ),
    );
  };
  return {
    read: () => {
      const snapshot: DraftSnapshot = {};
      for (const [key, text] of Object.entries(texts()))
        snapshot[key] = { text, files: files.get(key) ?? [] };
      return { drafts: snapshot, error: null };
    },
    setText: async (key, text) => {
      const kept = Object.entries(texts()).filter(([other]) => other !== key);
      const all = Object.fromEntries(text ? [...kept, [key, text]] : kept);
      return write(DRAFTS, JSON.stringify(all)) ? null : "This browser keeps no drafts.";
    },
    setFiles: async (key, kept) => {
      files.set(key, kept);
      return null;
    },
  };
}

function kept(key: string, make: () => string): string {
  const found = read(key);
  if (found) return found;
  const made = make();
  write(key, made);
  return made;
}

function read(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

function write(key: string, value: string): boolean {
  try {
    localStorage.setItem(key, value);
    return true;
  } catch {
    return false;
  }
}

/** Stripe's customer portal at one step, in this tab: null once it's on its way, else why not. */
async function openBilling(to: BillingStep): Promise<string | null> {
  const answer = await fetch("/account/billing/stripe", {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ to }),
  }).catch(() => null);
  const body = await answerOf(answer);
  if (!answer?.ok) return refusalOf(body) ?? COULDNT_OPEN_STRIPE;
  const url = body["url"];
  if (typeof url !== "string" || !isStripePortal(url)) return COULDNT_OPEN_STRIPE;
  window.location.assign(url);
  return null;
}

/** The Plan cancelled at the end of the month paid for, or that undone: null once done, else why
 * not. */
async function setRenewing(
  renews: boolean,
  reason: BillingCancelReason | null,
): Promise<string | null> {
  const answer = await fetch(`/account/billing/${renews ? "keep" : "cancel"}`, {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(renews || !reason ? {} : { reason }),
  }).catch(() => null);
  if (answer?.ok) return null;
  return refusalOf(await answerOf(answer)) ?? COULDNT_CHANGE_PLAN;
}

/** Back from Stripe's portal at `/#billing`: Settings' Billing, once. */
function backFromStripe(): MainWindowPage | null {
  if (location.hash !== "#billing") return null;
  history.replaceState(null, "", location.pathname + location.search);
  return { section: "settings", tab: "billing" };
}

function isSelfHostedWeb(): boolean {
  return (
    typeof document !== "undefined" &&
    document.querySelector('meta[name="atlas-self-hosted"]')?.getAttribute("content") === "1"
  );
}

function webMcpAppUrl(
  html: string,
  origins: { connect: string[]; resource: string[]; cardId?: string; token?: string },
): string {
  const cardId = origins.cardId?.trim() || deterministicAppKey(html, origins);
  const origin =
    typeof location !== "undefined" && location.origin && location.origin !== "null"
      ? location.origin
      : "http://localhost";
  const url = new URL(`/mcp-apps/${encodeURIComponent(cardId)}`, origin);
  if (origins.token) url.searchParams.set("token", origins.token);
  return `${url.pathname}${url.search}`;
}

function deterministicAppKey(
  html: string,
  origins: { connect: string[]; resource: string[] },
): string {
  const source = JSON.stringify([html, origins.connect, origins.resource]);
  let a = 0x811c9dc5;
  let b = 0x811c9dc5 ^ 0x9e3779b9;
  for (let i = 0; i < source.length; i += 1) {
    const code = source.charCodeAt(i);
    a = Math.imul(a ^ code, 0x01000193);
    b = Math.imul(b ^ ((code << 3) | i), 0x01000193);
  }
  return `app-${(a >>> 0).toString(16).padStart(8, "0")}${(b >>> 0).toString(16).padStart(8, "0")}`;
}
