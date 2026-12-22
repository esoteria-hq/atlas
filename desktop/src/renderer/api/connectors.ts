// What Atlas can reach: every tool it can connect, as the Connectors page shows it (ported from old
// Atlas apps/desktop/src/renderer/views/atlas/ConnectorsData.ts).
import { queryOptions, useQuery } from "@tanstack/react-query";
import type {
  ConnectionView,
  FeedListResult,
  MessagingSetupView,
  ObsidianConnectionState,
  ResearchSourceView,
} from "../../contract/generated";

export type SignOutReason = NonNullable<ConnectionView["sign_out_reason"]>;
import type { MacConnectorState } from "../../preload/bridge";
import type { OnePasswordDeviceDetection } from "../../shared/onepassword";
import type { IconName } from "../components/icon";
import type { OnePasswordStatusView } from "./onepassword";
import {
  SignInNotConnected,
  signsInBuiltIn,
  signsInNow,
  useConnectorsApi,
} from "./engine-connectors";
import { followed } from "./followed-pages";
import type { HealthAlert } from "./health";
import type { ConnectedMailAccount } from "./mail";
import { kept } from "./page-copy";

export { SignInNotConnected, signsInBuiltIn, signsInNow };

export const ADD_ACCOUNT = "add-account";

/** On: reading. Need: it stopped and needs the user. Off: not connected. Unavailable: this Atlas
 * hasn't switched it on. */
export type ConnectorStatus = "on" | "need" | "off" | "unavailable";

interface FieldWords {
  id: string;
  label: string;
  /** Where to find it, beside its label: "pat-…". */
  placeholder?: string | null;
  /** What it holds before the user types (Clay's credits per company, "1"). */
  value?: string | null;
  /** What it is for or how to make it, said under it (how to build Clay's research function). */
  help?: string | null;
}

export type KeyField = FieldWords &
  (
    | { kind?: "text"; secret?: boolean }
    | { kind: "choice"; choices: readonly { value: string; label: string }[]; secret?: never }
  );

/** A question a connector asks once its key is good, kept as the connection's answer under its
 * id: Instantly's "Does something already record your Instantly emails in your CRM?". */
export interface ConnectorAsk {
  id: string;
  label: string;
  /** What it is for, said under it. */
  help?: string | null;
  choices: { value: string; label: string }[];
}

/** An answer Atlas guessed for one of the questions, and why, in the user's words. */
export interface AskGuess {
  value: string;
  because: string;
}

/**
 * What Atlas made of a pasted key: refused in the connector's own words, or connected, with as whom
 * it reads, Atlas's guesses at the questions it asks next, and what the user should know. */
export type KeyAnswer =
  | { refused: string }
  | {
      connected: string;
      account?: string | null;
      guesses?: Record<string, AskGuess>;
      notice?: string | null;
      setup?: MessagingSetupView | null;
    };

/** Keys the user pastes, which Atlas checks before keeping. */
export interface PastedKeys {
  fields: KeyField[];
  /** Where to find the key, said under its fields. */
  help?: string | null;
  /** The page in the connector where the key is. */
  link?: string | null;
  /** What it asks once the key is good; asked again under Manage. */
  asks?: ConnectorAsk[];
}

/** The key a connector that signs in takes instead (Linear's API key, Stripe's restricted key):
 * in view beside Connect where only an admin may sign in, so anyone else connects by it; else
 * folded under Connect. */
export interface KeyInstead {
  keys: PastedKeys;
  shown: "beside" | "folded";
}

/** How a connector connects: a sign-in in the user's browser (or a key pasted instead), or keys
 * Atlas checks before keeping (or the user's own app to set up instead). */
export type HowItConnects =
  | {
      kind: "signIn";
      /** Who the user signs in with: "Google", "Slack". */
      provider: string;
      /** What the sign-in lets Atlas read, and what it can never do, in the sign-in's own words. */
      reads?: string | null;
      never?: string | null;
      /** What to know before the sign-in page opens: Slack's note that a company may make the user
       * ask their admin first. */
      beforehand?: string | null;
      /** What to do on the provider's page, said while the user signs in there. */
      hint?: string | null;
      /**
       * What it asks before the sign-in, kept as the connection's answers (an app at the user's own
       * address asks that address). */
      fields?: KeyField[];
      /** The key the user may paste instead of signing in; absent where only the sign-in works. */
      orKey?: KeyInstead | null;
      /**
       * Only an admin may sign in: the user can send their admin a link to sign in with instead.
       */
      adminInvite?: boolean;
      /** This Atlas connects through an app the user registers with the provider themselves: its
       * client saved before the first Connect, or its token pasted. */
      ownApp?: OwnApp | null;
    }
  | ({
      kind: "key";
      /**
       * The user's own app to sign in through instead, folded under the key, before it is saved.
       */
      ownApp?: OwnApp | null;
    } & PastedKeys);

/** The app a user registers with a provider in their own account, for an Atlas with no app of
 * Esoteria's there: one whose client Atlas signs in through, or one whose token the user pastes. */
export type OwnApp = OwnClientApp | OwnTokenApp;

/** An own app Atlas signs in through: how to make it, and the one they saved. Its secret never
 * comes back. */
export interface OwnClientApp {
  kind: "client";
  /** The provider's page where the app is made. */
  console: string;
  steps: string[];
  /** The address to register as the app's return address, exactly as written. */
  returnAddress: string;
  /** The scopes to add by name where the provider asks; empty where it doesn't. */
  scopes: string[];
  optionalScopes: string[];
  /** The saved app's client ID; null until one is saved. */
  clientId: string | null;
  /** This Atlas signs in through Esoteria's desktop app while no own app is saved (the Mac
   * download), so Connect works at once and the own app is an alternative. */
  builtIn: boolean;
}

/** An own app made from Atlas's manifest, for a provider whose sign-in can't come back to this
 * Atlas (Slack's returns only to https): the token it shows once installed connects the account,
 * each token a connection of its own. */
export interface OwnTokenApp {
  kind: "token";
  console: string;
  steps: string[];
  /** The manifest to paste into the provider's page as it is (JSON). */
  manifest: string;
  /** The token as the provider's page names it ("User OAuth Token"), and what it starts with. */
  tokenName: string;
  tokenPrefix: string;
  /** This Atlas signs in through Esoteria's desktop app (the Mac download), so Connect works at
   * once and the own app, whose token reads faster, is an alternative. */
  builtIn: boolean;
}

/** Tile and window copy plus icon glyph overrides for a connector. */
export interface ConnectorCopy {
  /** The set's glyph for what it is, worn where its vendor has no logo of its own: an app on
   * this Mac (Mail, Contacts), the browsing through this Mac. */
  glyph?: IconName;
  /** Why it is worth connecting, for an app not connected whose site the user had in front on
   * their Mac on enough days lately, counted by the engine: "Open on 6 days in the past month.",
   * under its name. An area page's connect tile says it in place of `what`. */
  why?: string | null;
  /** What it is for, in full, as its window says it before connecting; its line when absent. */
  purpose?: string | null;
  /** What Atlas may draft through it, each draft waiting for the user's yes; none for one it only
   * reads. */
  mayDraft?: string | null;
}

/** Connected account, workspace, member, and connector-family identity for a connection tile. */
export interface ConnectorIdentity {
  /** Which connector a connection's tile is for ("google"); absent where the id says it. */
  connector?: string | null;
  /** Who it reads as, once connected: an address, a workspace. */
  account?: string | null;
  /** Who connected it through the user's admin link, as the app says them: "finance@acme.com". */
  connectedBy?: string | null;
  /** The Slack workspace a connection is in, "Acme, acme.slack.com", and the user as it knows
   * them, "Priya · priya@acme.com". */
  workspace?: string | null;
  member?: string | null;
}

/** Last read timestamp and summary of what Atlas found on a connected source. */
interface ConnectorReadSummary {
  /** When it last read (ISO), for one Atlas reads on a schedule. */
  at?: string | null;
  /** What it found, said on its tile once connected: "3 calendars, 41 meetings this week". */
  found?: string | null;
}

/** Provider-specific scope summary kept on a connected tile so it can report incomplete setup. */
type ConnectorScope = { kind: "github"; selectedRepositories: number };

/** Connected products, saved settings answers, last read summary, scope, and mailbox spine flag. */
export interface ConnectorAccess {
  /** The products the user allowed on this connection's sign-in ("Gmail", "Calendar"); absent for
   * a provider with none to tick. */
  products?: string[] | null;
  /** The user's answers to what it asks once connected, by question id. */
  answers?: Record<string, string> | null;
  /** Last read timestamp and summary of what Atlas found there. */
  read?: ConnectorReadSummary;
  /** Provider-specific scope summary (for example selected GitHub repositories). */
  scope?: ConnectorScope | null;
  /** The user's one connected mailbox, which most of Atlas's work hangs on: switched to another
   * account, or disconnected with a confirm that says what stops. */
  spine?: boolean;
}

/** Structured reason a provider signed Atlas out, with an optional help link. */
interface ConnectorSignOut {
  reason: SignOutReason;
  helpUrl: string | null;
}

/** Tile status note, connection problem, and last sign-in problem. */
export interface ConnectorIssue {
  /** Needs the user: what stopped. Unavailable: why it can't be connected here. On: what the user
   * should know of it, said on its tile. */
  note?: string | null;
  /** Needs the user: why it stopped, in the engine's words. */
  problem?: string | null;
  /** Structured OAuth sign-out reason and recurring-issue help page, when lost. */
  signOut?: ConnectorSignOut | null;
  /** Products requested on the last sign-in that were not granted or were blocked. */
  blockedProducts?: string[] | null;
  /** The last sign-in to this connector that didn't connect, until the next one starts: why, in
   * the provider's words, and the link to pass to the company's IT admin when they must approve
   * Atlas first (Microsoft's admin consent). */
  signInProblem?: ConnectorSignInProblem | null;
}

export interface Connector {
  /** The connector's own id, or for one of the user's connections to it, that connection's. */
  id: string;
  name: string;
  /** Two capitals, the mark a connector wears where its logo isn't in hand. */
  monogram: string;
  /** The shelf it sits on (a `ConnectorShelf` id). */
  shelf: string;
  /** What it is for, in a line on its tile: "Only the channels you pick". */
  what: string;
  /** What Atlas reads there, as a phrase: "Gmail, Calendar, Drive", "the channels you pick". */
  reads: string;
  status: ConnectorStatus;
  /** How it connects; null when there is nothing to press here (found on this computer). */
  connect: HowItConnects | null;
  copy?: ConnectorCopy;
  identity?: ConnectorIdentity;
  access?: ConnectorAccess;
  issue?: ConnectorIssue;
  /** One Atlas reaches without a sign-in or key (`local-connectors.ts`), with what its window
   * switches; absent for the engine's. */
  local?: LocalConnector | null;
}

/** What a connector with no sign-in or key is switched by: an app on this Mac, the Obsidian vault
 * on this computer, routing the cloud computer's browsing through this Mac, a public research
 * source, or the public feeds the user adds. */
export type LocalConnector =
  | { kind: "mac"; app: MacConnectorState }
  | { kind: "route"; on: boolean }
  | { kind: "vault"; state: ObsidianConnectionState }
  | { kind: "onepassword"; status: OnePasswordStatusView; device: OnePasswordDeviceDetection }
  | { kind: "public"; source: ResearchSourceView }
  | { kind: "feeds"; read: FeedListResult };

/** Why a sign-in didn't connect, and the link for the company's IT admin when there is one. */
export interface ConnectorSignInProblem {
  text: string;
  adminLink: string | null;
}

/** A link the user sends their admin, who opens it to sign in for them: it works once, until
 * `expiresAt` (milliseconds). */
export interface AdminLink {
  url: string;
  expiresAt: number;
}

/** The code a sign-in asks the user to type on the provider's page instead of a page that signs
 * them in (GitHub's, through Esoteria's desktop app): that page, and until when the code works
 * (milliseconds). */
export interface SignInCode {
  userCode: string;
  url: string;
  expiresAt: number;
}

/** What Disconnect does with what Atlas already read from the account: keeps it, or deletes it
 * (Google's alone: `forgetsWhatItRead`). */
export type WhatItRead = "keep" | "delete";

export const connectorId = (c: Pick<Connector, "id" | "identity">): string =>
  c.identity?.connector ?? c.id;

export const forgetsWhatItRead = (c: Pick<Connector, "id" | "identity">): boolean =>
  connectorId(c) === "google";

/** A kind of connector, shelved together on Add an app. */
export interface ShelfMeta {
  id: string;
  /** Its word: "Mail", "CRM". */
  name: string;
  icon: IconName;
}

export interface ConnectorsRead {
  shelves: ShelfMeta[];
  connectors: Connector[];
}

/** A CSV export the user dropped in, handed to Atlas (rolodex.upload_csv's answer): how many rows
 * it holds. A Rolodex reading writes them onto pages. */
export interface CsvRead {
  rows: number;
}

/** LinkedIn's connections file, handed to Atlas (rolodex.upload_linkedin's answers, its parts
 * added up): about how many connections it holds. A Rolodex reading writes them onto pages. */
export interface LinkedInRead {
  connections: number;
}

/** The LinkedIn file last handed in: when (ISO; null before the first), how many, and whether it
 * is over three months old. */
export interface LinkedInFile {
  at: string | null;
  connections: number;
  stale: boolean;
}

/** The files Atlas takes directly: a CSV of people, and LinkedIn's connections file with the last
 * one it read (null when it doesn't take one). */
export interface WaysIn {
  csv: boolean;
  linkedIn: LinkedInFile | null;
}

/** A file Atlas wouldn't take, in its words. */
export interface Refused {
  refused: string;
}

export interface ConnectorsApi {
  health(): Promise<HealthAlert | null>;
  /** The mailbox Atlas is signed in to; null before the user connects one. */
  mailAccount(): Promise<ConnectedMailAccount | null>;
  /** Every tool Atlas can connect, by kind, and where each stands. */
  connectors(): Promise<ConnectorsRead>;
  /** Opens a connector's sign-in in the user's browser and resolves once the connection lands, with
   * the account it reads as; `signal` gives up waiting. `answers`: what its window asks first, by
   * id; `as`: the email to sign in as. Where the sign-in is a code to type on the provider's page,
   * `shown` is handed the code before the wait, and without `shown` it rejects. */
  signInTo(
    id: string,
    signal: AbortSignal,
    answers?: Record<string, string>,
    as?: string,
    shown?: (code: SignInCode) => void,
    onUrl?: (url: string) => void,
  ): Promise<string | null>;
  /** Connects one with the key the user pasted (`values.key`, beside what else its window asks),
   * once Atlas has checked it: the connection, or the connector's own words for why not. */
  connectWithKey(id: string, values: Record<string, string>): Promise<KeyAnswer>;
  /** A link the user sends their admin to sign in to a connector only an admin may connect. */
  inviteAdmin(id: string): Promise<AdminLink>;
  /** Keeps the client ID and secret of the user's own app with a connector's provider, which its
   * sign-in then goes through; rejects with Atlas's words for why not. */
  saveOwnApp(id: string, clientId: string, clientSecret: string): Promise<void>;
  /** Forgets the user's own app with a connector's provider, while nothing is connected. */
  removeOwnApp(id: string): Promise<void>;
  /** Connects the account whose token the user's own app with a connector's provider showed,
   * once Atlas has checked it: the account it reads as; rejects with Atlas's words for why not. */
  connectOwnApp(id: string, token: string): Promise<string | null>;
  /** Keeps the user's answers to what a connection asks, by question id. */
  saveAnswers(id: string, answers: Record<string, string>): Promise<void>;
  /** Points the user's mail at another account and resolves with it once the switch lands, then
   * lets the old account go, with `delete` what Atlas read from it; nothing changes until it
   * does. */
  switchAccount(id: string, signal: AbortSignal, read: WhatItRead): Promise<string | null>;
  /** Stops reading a connector and deletes its sign-in or key, and with `delete` what Atlas read
   * from the account. */
  disconnect(id: string, read: WhatItRead): Promise<void>;
  /** The files Atlas takes directly, and the LinkedIn file it last read. */
  waysIn(): Promise<WaysIn>;
  /** Reads a CSV export from any CRM into the Rolodex: what landed, or why Atlas won't read it. */
  addFromCsv(file: File): Promise<CsvRead | Refused>;
  /** Reads the user's LinkedIn connections file (LinkedIn's zip, or the CSV inside it). */
  addLinkedInConnections(file: File): Promise<LinkedInRead | Refused>;
}

/** The connectors' read, for what changes them to read again. */
export const CONNECTORS_KEY = ["connectors"] as const;

export function useConnectors() {
  return useQuery(connectorsQuery(useConnectorsApi()));
}

export const connectorsQuery = (sources: Pick<ConnectorsApi, "connectors">) =>
  queryOptions({
    queryKey: CONNECTORS_KEY,
    queryFn: () => sources.connectors(),
    ...followed("connections"),
  });

/** A connector whose sign-in stopped, waiting on the user to reconnect it. */
export const needsYou = (c: Connector) => c.status === "need";

/** The files Atlas takes, read again once it has read one. */
export const WAYS_IN_KEY = ["ways-in"] as const;

export function useWaysIn() {
  return useQuery(waysInQuery(useConnectorsApi()));
}

export const waysInQuery = (sources: Pick<ConnectorsApi, "waysIn">) =>
  queryOptions({ queryKey: WAYS_IN_KEY, queryFn: () => sources.waysIn(), ...kept });
