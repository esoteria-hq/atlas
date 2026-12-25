// A fake window.atlas for the main window, shared by the renderer tests and the browser preview.
import type {
  AtlasBridge,
  HeardOutcome,
  WindowReply,
  OwnSignIn,
  ServerConnection,
  SignInVerdict,
  UpdateState,
} from "../../src/preload/bridge";
import { AtlasReach } from "../../src/shared/reach";
import type {
  AccountDevice,
  AccountView,
  BillingCancelReason,
  BillingStep,
  BillingView,
  InviteView,
  PlanView,
} from "../../src/contract/generated";
import type { FakeComputer } from "./fake-grants";
import { FakeKeys } from "./fake-keys";

export const DEV_SERVER: ServerConnection = {
  serverUrl: "http://127.0.0.1:8700",
  token: "dev-token",
};

/** An app that is up to date and doesn't check. */
export const CURRENT: UpdateState = {
  current: "0.4.2",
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

type Hears = Parameters<AtlasBridge["compose"]["onHeard"]>[0];

/** Whether the main window is shown (not hidden or minimised), as main says it; a test moves it
 * with `show`. */
export class FakeWindowShown {
  shown = true;
  private readonly listeners = new Set<(shown: boolean) => void>();

  show(shown: boolean): void {
    this.shown = shown;
    for (const listener of this.listeners) listener(shown);
  }

  onShown(listener: (shown: boolean) => void): () => void {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }
}

/** Compose over the main window as main plays it: `say` hands the window words the user said with
 * the key over it and resolves with what the window answers they did; `takesKey` is what the
 * window last said of its screen (null before it said). */
export class FakeCompose {
  takesKey: boolean | null = null;
  private listeners = new Set<Hears>();
  readonly replies: Promise<WindowReply>[] = [];
  cancelReply: (() => void) | undefined;
  private pressings = new Set<(down: boolean) => void>();

  readonly bridge: AtlasBridge["compose"] = {
    takesKey: (takes) => {
      this.takesKey = takes;
    },
    onHeard: (listener) => {
      this.listeners.add(listener);
      return () => this.listeners.delete(listener);
    },
    onPressing: (listener) => {
      this.pressings.add(listener);
      return () => this.pressings.delete(listener);
    },
  };

  /** The Compose key goes down (true) or up (false) over the window, as main says it. */
  press(down: boolean): void {
    for (const listener of this.pressings) listener(down);
  }

  /** `dropped`: the user stopped the press once the window had the words. */
  async say(
    words: string,
    { dropped = () => false }: { dropped?: () => boolean } = {},
  ): Promise<HeardOutcome> {
    const [listener] = this.listeners;
    if (!listener) throw new Error("The main window isn't listening for Compose's words.");
    return listener({
      words,
      dropped,
      follow: (reply, cancel) => {
        this.replies.push(reply);
        this.cancelReply = () => cancel?.(true);
      },
    });
  }
}

export interface FakeBridgeOptions {
  computer: FakeComputer;
  /** What main knows of the user's server; null when Atlas isn't set up. */
  server: ServerConnection | null;
  /** What main's sign-in check answers, read at each check. */
  checked: () => SignInVerdict;
  /** Main's one connection state, which the window's reports and checks feed; a fresh one when
   * not given. */
  main?: AtlasReach;
  /** What main says of Atlas's reach, over `main`'s: a preview's scene that is offline from the
   * start. */
  reach?: AtlasBridge["reach"];
  platform?: string;
  keys?: FakeKeys;
  fullScreen?: boolean;
  /** Whether the main window is shown; always, when not given. */
  shown?: FakeWindowShown;
  openSignIn?: (url: string, own?: OwnSignIn) => Promise<void>;
  /** Where this app stands against the server's builds. */
  update?: UpdateState;
  /** Compose over the window; a quiet one when not given. */
  compose?: FakeCompose;
  /** The user's Account as the gateway answers it; none (as in development) when not given. */
  account?: FakeAccount;
  /** Signing in through the browser; the user closes the tab (cancelled) when not given. */
  signInStart?: AtlasBridge["signIn"]["start"];
  /** Why Atlas on this computer stopped as it started and when, read at each ask; nothing when
   * not given. */
  cantStart?: () => { said: string; at: number } | null;
}

/** The user's Account at the gateway: `view` is what it answers (null: no gateway), and each
 * Device signed out comes off it, recorded in `signedOut`; `plan` its Plan, `plansOpened` how
 * often the Plan's page was opened and `plansStarted` how often paying began; `billing` what
 * Stripe holds, and `billingOpened` each step of Stripe's page opened. */
export class FakeAccount {
  signedOut: string[] = [];
  refusing = false;
  plansOpened = 0;
  /** What each opening of the Plan's page asked for ("delete": its delete form). */
  plansAsked: (string | undefined)[] = [];
  plansStarted = 0;
  billingOpened: BillingStep[] = [];
  cancelled: (BillingCancelReason | null)[] = [];
  kept = 0;
  /** What the gateway says when it refuses a cancel or keep; null: it goes through. */
  refusal: string | null = null;
  /** The user's invite link as the gateway answers it; null: no gateway, or no invites there. */
  invite: InviteView | null = null;
  /** The invite read fails, as with the gateway out of reach or erring. */
  inviteFails = false;
  /** The Plan's read fails, likewise. */
  planFails = false;
  accountFails = false;
  /** How many times the user asked for their invite's phone page by email. */
  invitesEmailed = 0;
  /** Stripe's card box, as the website has it; absent, as in the Mac app, unless a test says. */
  box: { opened: number; saved: number; refusal: string | null } | null = null;
  constructor(
    public view: AccountView | null,
    public plan: PlanView | null = null,
    public billing: BillingView | null = null,
  ) {}

  readonly bridge: AtlasBridge["account"] = {
    get: async () => {
      if (this.accountFails) throw new Error("The server answered 502.");
      return this.view;
    },
    signOut: async (deviceId) => this.end((d) => d.id === deviceId),
    plan: async () => {
      if (this.planFails) throw new Error("The Plan read failed with 500.");
      return this.plan;
    },
    openPlan: async (asked) => {
      this.plansOpened += 1;
      this.plansAsked.push(asked);
    },
    startPlan: async () => {
      this.plansStarted += 1;
    },
    billing: async () => this.billing,
    openBilling: async (to) => {
      this.billingOpened.push(to);
      return null;
    },
    cancelPlan: async (reason) => {
      if (this.refusal) return this.refusal;
      this.cancelled.push(reason);
      if (this.plan) this.plan = { ...this.plan, renews: false };
      return null;
    },
    cardBox: async (host) => {
      if (!this.box) return "This computer has no card box.";
      const box = this.box;
      box.opened += 1;
      const field = document.createElement("input");
      field.setAttribute("aria-label", "Card number");
      (host as HTMLElement).append(field);
      return {
        save: async () => {
          if (box.refusal) return box.refusal;
          box.saved += 1;
          if (this.billing)
            this.billing = { ...this.billing, card: { brand: "mastercard", last4: "4444" } };
          return null;
        },
        close: () => field.remove(),
      };
    },
    invite: async () => {
      if (this.inviteFails) throw new Error("The invite read failed with 500.");
      return this.invite;
    },
    emailInvite: async () => {
      if (this.refusal) return this.refusal;
      this.invitesEmailed += 1;
      return null;
    },
    keepPlan: async () => {
      if (this.refusal) return this.refusal;
      this.kept += 1;
      if (this.plan) this.plan = { ...this.plan, renews: true };
      return null;
    },
  };

  private end(which: (device: AccountDevice) => boolean): number {
    if (this.refusing) throw new Error("The server answered 401.");
    if (!this.view) return 0;
    const ended = this.view.devices.filter(which);
    this.signedOut.push(...ended.map((d) => d.id));
    this.view = { ...this.view, devices: this.view.devices.filter((d) => !which(d)) };
    return ended.length;
  }
}

export function fakeBridge(options: FakeBridgeOptions): AtlasBridge {
  const { computer } = options;
  const main = options.main ?? new AtlasReach();
  const shown = options.shown ?? new FakeWindowShown();
  return {
    // No Obsidian on this computer unless a test gives it one.
    obsidian: {
      read: async () => {
        throw new Error("This computer has no Obsidian.");
      },
      connect: async () => ({ connected: false, vault: null, problem: null }),
      disconnect: async () => ({ connected: false, vault: null, problem: null }),
    },
    meetings: {
      state: async () => ({ state: "idle" }),
      start: async () => undefined,
      stop: async () => undefined,
      onState: () => () => undefined,
    },
    alerts: {
      deviceId: async () => "test-device",
      show: async () => true,
      onOpen: () => () => undefined,
    },
    platform: options.platform ?? "darwin",
    keys: (options.keys ?? new FakeKeys()).bridge,
    drafts: {
      read: () => ({ drafts: {}, error: null }),
      setText: async () => null,
      setFiles: async () => null,
    },
    connection: async () => options.server,
    openSignIn: options.openSignIn ?? (async () => undefined),
    signInRelay: async () => null,
    reach: options.reach ?? {
      now: async () => main.reach,
      onChange: (listener) => main.onChange(listener),
      report: (state) => main.socket("window", state),
      cantStart: async () => options.cantStart?.() ?? null,
    },
    signIn: {
      check: () =>
        main.check(async () => {
          const verdict = options.checked();
          return { verdict, keyRefused: verdict === "signed-out" };
        }),
      start: options.signInStart ?? (async () => "cancelled"),
      cancel: async () => undefined,
      signOut: async () => undefined,
      forget: async () => [],
      reopen: async () => undefined,
    },
    thisDevice: async () => "this-mac",
    account: (options.account ?? new FakeAccount(null)).bridge,
    mainWindow: {
      takeNavigation: async () => null,
      onNavigate: () => () => undefined,
      isFullScreen: async () => options.fullScreen ?? false,
      onFullScreen: () => () => undefined,
      isShown: async () => shown.shown,
      onShown: (listener) => shown.onShown(listener),
    },
    menu: {
      onCommand: () => () => undefined,
      setUndo: () => undefined,
      setNav: () => undefined,
      setGo: () => undefined,
    },
    dock: { setBadge: () => undefined },
    grants: computer.bridge.grants,
    onboarding: computer.bridge.onboarding,
    updates: {
      check: async () => undefined,
      onPrepare: () => () => undefined,
      prepared: () => undefined,
      state: async () => options.update ?? CURRENT,
      onState: () => () => undefined,
      install: async () => null,
      stopAndInstall: async () => null,
      moveToApplications: async () => null,
      setChannel: async (channel) => ({ ...(options.update ?? CURRENT), channel }),
    },
    files: computer.bridge.files,
    pages: computer.bridge.pages,
    canvases: computer.bridge.canvases,
    mac: computer.bridge.mac,
    links: computer.bridge.links,
    capsule: {
      onView: () => () => undefined,
      onMic: () => () => undefined,
      sendMic: () => undefined,
      onCue: () => () => undefined,
      act: () => undefined,
    },
    compose: (options.compose ?? new FakeCompose()).bridge,
  };
}
