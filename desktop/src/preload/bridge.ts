// window.atlas's shape: AtlasBridge, which each file under preload/edges/ adds its member to.
import type { CanvasTheme } from "../shared/canvas-theme";
import type {
  DeviceConnector,
  MacFileKind,
  PasskeyAlgorithm,
  Provider,
} from "../contract/generated";
import type { HeardOutcome } from "./capsule";
export type {
  OfferedMeeting,
  PointedTarget,
  CapsuleView,
  NoticeAct,
  SheetRoom,
  CapsuleCard,
  CapsuleDecision,
  CapsuleQuestion,
  HeardOutcome,
  WindowReply,
  WindowOutcome,
  PressOutcome,
  Hearing,
  WordsHeard,
  CueKind,
  CapsuleAction,
  CapsuleState,
  MicCommand,
  MicEvent,
  SolidBox,
  SeenRow,
} from "./capsule";

export type BrowserSignIn = "signed-in" | "cancelled" | "failed";
/** A provider the app's Welcome offers, which the browser then goes straight to. */
export type SignInProvider = "google" | "microsoft";
/** The parts of what a Sign out pressed here deletes from this computer, in the order main deletes
 * them; window.atlas.signIn.forget names those it couldn't. */
export const NOT_FORGOTTEN = [
  "glances",
  "meetings",
  "browser storage",
  "dictation settings",
  "log",
  "crash reports",
] as const;
export type NotForgotten = (typeof NOT_FORGOTTEN)[number];

/** One take of the website's own microphone (web/voice.ts): `stop` ends it and gives what it
 * came to, `cancel` drops it. */
export interface VoiceTake<T> {
  stop(): Promise<T>;
  cancel(): void;
}

/** Startup readiness state emitted on `/voice/dictate` when local speech warms up. */
export type VoiceStatusKind = "warming" | "listening";

/** The website's own voice; the desktop's is main's (the keys and the capsule). */
export interface VoiceBridge {
  /** Listens until `stop`: the words said, to type into the box. */
  dictate(
    onLevel?: (level: number) => void,
    onPartial?: (text: string) => void,
    onStatus?: (status: VoiceStatusKind) => void,
  ): Promise<VoiceTake<string>>;
  /** Listens until `stop`, then the window works the page with the words (compose.onHeard):
   * what they did. */
  compose(onLevel?: (level: number) => void): Promise<VoiceTake<HeardOutcome>>;
}

/** The browser's own notifications at the website: what it allows now, and asking it (from the
 * user's click alone, as browsers require). */
export interface BrowserAlertsBridge {
  state(): "granted" | "denied" | "prompt" | "unsupported";
  ask(): Promise<"granted" | "denied" | "prompt" | "unsupported">;
}

/** The user's server from ~/.atlas/client.json; the renderer dials the engine with it. */
export interface ServerConnection {
  /** http(s)://host[:port], no trailing slash. */
  serverUrl: string;
  /** The bearer token; WebSockets carry it as a subprotocol, after the contract's `BEARER_SUBPROTOCOL`. */
  token: string;
  /** The user's own engine with no Esoteria gateway in front (`atlas setup` marks client.json so);
   * absent for Esoteria's server. The window then leaves out what only the gateway backs. */
  selfHosted?: true;
}

import type { ReleaseChannel } from "../shared/client-version";
import type { ReleaseNotes } from "../shared/release-notes";
import type { UpdatePhase } from "../shared/update-phase";

export type { SocketConnectionState } from "../shared/chat-socket";
export type { Reach } from "../shared/reach";
export type { PlanVerdict, SignInVerdict } from "../shared/sign-in-verdict";

/** The sign-in of an app at the user's own address (n8n): the app, and the host its page is on, as
 * `connection.start` named it. Main opens that host for that sign-in alone. */
export interface OwnSignIn {
  provider: Provider;
  host: string;
}

/** A permission Atlas asks for: the microphone, and on a Mac the switches the keys, Compose,
 * meetings, Files, iMessage and Commands need, each with macOS's own prompt. */
export const GRANT_KEYS = [
  "mic",
  "accessibility",
  "input_monitoring",
  "screen_recording",
  "meeting_audio",
  "browser_calls",
  "folders",
  "full_disk_access",
] as const;
export type GrantKey = (typeof GRANT_KEYS)[number];
/** Allowed, refused, not asked yet, or unknown (this computer can't tell). */
export type GrantState = "granted" | "denied" | "prompt" | "unknown";
export type GrantStates = Record<GrantKey, GrantState>;

/** Where this app stands against the builds the user's server names. */
export interface UpdateState {
  current: string;
  /** The newest build the server names; null when unknown, never taken for "up to date". */
  latest: string | null;
  available: boolean;
  /** The app must update to keep going (`tooOldBecause` says why). */
  tooOld: boolean;
  /** Why it must: older than the oldest build the server talks to ("minimum"), or at least
   * MAX_BUILD_AGE_DAYS old with a newer build out ("age"); null while it needn't. */
  tooOldBecause: "minimum" | "age" | null;
  checks: boolean;
  canUpdate: boolean;
  /** Where the update stands (`shared/update-phase.ts`); "idle" for a build that can't update. */
  phase: UpdatePhase;
  /** Release channel this computer checks ("stable" or "nightly"). */
  channel: ReleaseChannel;
  progress: number | null;
  error: string | null;
  minVersion: string | null;
  currentBuild: string | null;
  targetBuild: string | null;
  /** What is new in `latest`, as the feed says it (`shared/release-notes.ts`); null when the
   * feed says nothing, or nothing main could read. */
  latestNotes: ReleaseNotes | null;
  /** What is new in this build, as its package carries it; null when it has none. */
  currentNotes: ReleaseNotes | null;
  /** This launch is the first of a build the updater installed. */
  justUpdated: boolean;
  /** Packaged macOS Atlas must move to /Applications before installing updates. */
  moveRequired: boolean;
}

const NOT_MAC_APPS = ["obsidian", "mac_glances"] as const;

/** An app Atlas reaches on this Mac once the user switches it on (Apple Notes, iMessage, Files). */
export type MacConnector = Exclude<DeviceConnector, (typeof NOT_MAC_APPS)[number]>;

export function isMacConnector(connector: DeviceConnector): connector is MacConnector {
  return !(NOT_MAC_APPS as readonly DeviceConnector[]).includes(connector);
}

export interface MacFileHere {
  /** As the user sees it: `~/Work/Acme deck.pptx`. */
  path: string;
  name: string;
  /** The folder it is in, as the user sees it. */
  folder: string;
  kind: MacFileKind;
  size: number;
}

export interface MacFileBytes {
  name: string;
  size: number;
  data: Uint8Array;
}

/**
 * The folders Files reads on this Mac, each switched on or off by the user, in the page's order.
 */
export const MAC_FOLDERS = ["desktop", "documents", "downloads", "icloud_drive"] as const;
export type MacFolder = (typeof MAC_FOLDERS)[number];

export interface MacConnectorState {
  connector: MacConnector;
  /** The user switched it on here. */
  on: boolean;
  /** Switched on, but macOS doesn't let Atlas in yet (for Files, into a folder switched on). */
  needsPermission: boolean;
  /** Files' folders; only Files has them. */
  folders?: MacFolderState[];
}

export interface MacFolderState {
  folder: MacFolder;
  /** The user left it on for Atlas here. */
  on: boolean;
  /** Files and this folder are on, but macOS doesn't let Atlas into it yet. */
  needsPermission: boolean;
}

/** The page element Stripe's card box goes in (this file builds without the DOM's types). */
export type CardHost = object;

export interface CardBox {
  /** The card typed in made the Plan's: null once saved, else why not (Stripe's words). */
  save(): Promise<string | null>;
  close(): void;
}

/** A page the View menu's Go keys open (renderer/app/shell/nav.ts `GO_KEYS`): the day, the work
 * areas, the records. */
export const GO_PAGES = [
  "home",
  "approvals",
  "make",
  "sales",
  "marketing",
  "finance",
  "operations",
  "calendar",
  "rolodex",
  "routines",
] as const;
export type GoPage = (typeof GO_PAGES)[number];

/** The Go items that don't depend on the areas, on their fixed keys: the View menu holds them from
 * launch, so ⌘1 opens Home with no window loaded. They equal the window's `GO_MENU` less its areas.
 * */
export const FIXED_GO: readonly GoItem[] = [
  { page: "home", label: "Home", key: "1" },
  { page: "approvals", label: "Needs you", key: "2" },
  { page: "calendar", label: "Calendar", key: "8" },
  { page: "rolodex", label: "People", key: "9" },
  { page: "routines", label: "Routines", key: "0" },
];

export function isGoPage(page: unknown): page is GoPage {
  return GO_PAGES.some((each) => each === page);
}

export interface GoItem {
  page: GoPage;
  label: string;
  /** "1" to "9", or "0". */
  key: string;
}

export type MainWindowPage =
  /** The rail's pages, from the View menu's Go keys. */
  | GoPage
  | "connectors"
  | "settings"
  /** What Atlas did, from the View menu's ⌥⌘I. */
  | "trail"
  /** Documents, from the View menu. */
  | "documents"
  /** Needs you, from the menu bar's "more in Needs you". */
  | "approvals"
  /** Approvals with this card lit, from the capsule's Open in Approvals. */
  | { section: "approvals"; card: string }
  /** A meeting's page on its brief, from a meeting offer's Open brief. */
  | { section: "meeting"; id: string; tab: "brief" }
  /** Settings' Billing, at the website back from Stripe's page (`/#billing`); Settings › Language,
   * from a Compose press held on the user's own AI; Settings › Speech, from a press whose chosen
   * cloud service refused the user's key. */
  | { section: "settings"; tab: "billing" | "model" | "speech" };

/** What a menu bar command asks of the main window (main/app-menu.ts): go Back or Forward, open
 * search (⌘K), fold or open the rail, open Send Feedback, or the app's own Undo and Redo. */
export type MenuCommand = "back" | "forward" | "search" | "fold" | "undo" | "redo" | "feedback";

export interface FeedbackSubmitParams {
  words: string;
  includeDiagnostics: boolean;
}

export type FeedbackSubmitResult =
  { ok: true; diagnosticsIncluded: boolean } | { ok: false; error: string };

/** Why this computer's passkey made or signed nothing: the user cancelled, this computer can't
 * hold one, it has none yet, or it failed. */
export type PasskeyFailure = "cancelled" | "unavailable" | "no_passkey" | "failed";

/** A passkey made on this computer: its public key (base64 DER SubjectPublicKeyInfo) for
 * `passkey.register`, or why not. */
export type PasskeyMade =
  { ok: true; publicKey: string; algorithm: PasskeyAlgorithm } | { ok: false; why: PasskeyFailure };

/** This computer's passkey's signature over an engine challenge (base64), or why not. */
export type PasskeySigned = { ok: true; signature: string } | { ok: false; why: PasskeyFailure };

export interface SecurityKeyAccount {
  credentialId: string;
  rpId: string;
  userName: string;
  displayName?: string;
  authenticatorLabel?: string;
}

export type SecurityKeySelection =
  | { ok: true; status: "selected"; credentialId: string; accounts: SecurityKeyAccount[] }
  | { ok: false; status: "no_key_timeout" | "cancelled" | "unavailable" | "failed" };

/** A version of a Canvas as the pane shows it: its file, its compiled module (`canvas.get`'s)
 * and the theme it is drawn in. */
export interface ShownCanvas {
  fileId: string;
  module: string;
  theme: CanvasTheme;
  /** Its live sources' values to draw as it loads, by source id (a PDF's); the side pane sends
   * them in messages instead, and the runtime checks their shape either way. */
  sources?: Record<string, unknown>;
  /** Its pictures as `data:` addresses by name, likewise (a PDF's). */
  pictures?: Record<string, string>;
}

/**
 * The shape of window.atlas: each member added by its file under preload/edges/ (preload/edge.ts).
 */
// eslint-disable-next-line @typescript-eslint/no-empty-object-type -- each edge file adds its member by declaration merging
export interface AtlasBridge {}
