// What Atlas can reach (old Atlas apps/desktop/src/renderer/views/atlas/ConnectorsData.ts `Conn`,
// ConnectorsModel.ts `CONNECT_GROUPS`, ConnectorsPanelsDrops.tsx, lib/linkedin-file.ts): every tool
// it can connect, by kind, each with one status, what Atlas reads there and may draft, how it
// connects (a sign-in in the rep's browser, or a key the rep pastes that Atlas checks live, with
// what it asks once the key is good), and once connected, as whom, when it last read and the rep's
// answers; and what Atlas made of a file the rep handed it.
// Which tools exist is the engine's to say. A view model shaped like what the Connectors page shows.
import { queryOptions, useQuery } from "@tanstack/react-query";
import type {
  FeedListResult,
  MessagingSetupView,
  ObsidianConnectionState,
  ResearchSourceView,
} from "../../contract/generated";
import type { MacConnectorState } from "../../preload/bridge";
import type { IconName } from "../components/icon";
import { followed } from "./followed-pages";
import { kept } from "./page-copy";
import { type AtlasSources, useSources } from "./sources";

/** On: reading. Need: it stopped and needs the rep. Off: not connected. Unavailable: this Atlas
 * hasn't switched it on. */
export type ConnectorStatus = "on" | "need" | "off" | "unavailable";

/** One thing the rep pastes from a connector to connect it ("Private app token"). */
interface FieldWords {
  id: string;
  label: string;
  /** Where to find it, beside its label: "pat-…". */
  placeholder?: string | null;
  /** What it holds before the rep types (Clay's credits per company, "1"). */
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

/** An answer Atlas guessed for one of the questions, and why, in the rep's words. */
export interface AskGuess {
  value: string;
  because: string;
}

/** What Atlas made of a pasted key: refused in the connector's own words, or connected (the
 * connection's id, as whom it reads, Atlas's guesses at the questions it asks next, and what the
 * rep should know of what they gave with the key, such as a Clay function Clay couldn't find). */
export type KeyAnswer =
  | { refused: string }
  | {
      connected: string;
      account?: string | null;
      guesses?: Record<string, AskGuess>;
      notice?: string | null;
      setup?: MessagingSetupView | null;
    };

/** Keys the rep pastes, which Atlas checks before keeping. */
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

/** How a connector connects: a sign-in in the rep's browser (or, for one that takes either, a key
 * pasted instead), or keys Atlas checks before keeping (with, for one Atlas could sign in to only
 * through the user's own app, that app to set up instead). */
export type HowItConnects =
  | {
      kind: "signIn";
      /** Who the rep signs in with: "Google", "Slack". */
      provider: string;
      /** What the sign-in lets Atlas read, and what it can never do, in the sign-in's own words. */
      reads?: string | null;
      never?: string | null;
      /** What to know before the sign-in page opens: Slack's note that a company may make the rep
       * ask their admin first, after which they connect again. */
      beforehand?: string | null;
      /** What to do on the provider's page, said while the rep signs in there: Google's warning
       * that it hasn't verified Atlas yet. */
      hint?: string | null;
      /** What it asks before the sign-in, kept as the connection's answers: an app at the rep's
       * own address (n8n) asks that address. */
      fields?: KeyField[];
      /** The key the rep may paste instead of signing in; absent where only the sign-in works. */
      orKey?: KeyInstead | null;
      /** Only an admin may sign in (Stripe's app): the rep can send their admin a link to sign
       * in with instead (`inviteAdmin`). */
      adminInvite?: boolean;
      /** This Atlas connects through an app the user registers with the provider themselves (a
       * Self-hosted Atlas): its client saved before the first Connect (`saveOwnApp`), or, where
       * the provider's sign-in can't come back to this Atlas, its token pasted
       * (`connectOwnApp`). */
      ownApp?: OwnApp | null;
    }
  | ({
      kind: "key";
      /** The user's own app to sign in through instead, folded under the key: on an Atlas that
       * can sign in to the connector only through one, before it is saved (a Self-hosted
       * Atlas's Linear). */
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

/** Whether the sign-in goes through Esoteria's desktop app: it is there, and no own app's client
 * is saved in its place (a pasted token is a connection of its own, so it never is). */
export function signsInBuiltIn(app: OwnApp): boolean {
  return app.builtIn && (app.kind === "token" || app.clientId === null);
}

/** Whether Connect signs in at once: no own app is asked for, Esoteria's desktop app signs in, or
 * the user's own app's client is saved. */
export function signsInNow(app: OwnApp | null): boolean {
  return !app || signsInBuiltIn(app) || (app.kind === "client" && app.clientId !== null);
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

export interface Connector {
  /** The connector's own id, or for one of the rep's connections to it, that connection's. */
  id: string;
  /** Which connector a connection's tile is for ("google"); absent where the id says it. */
  connector?: string | null;
  name: string;
  /** Two capitals, the mark a connector wears where its logo isn't in hand. */
  monogram: string;
  /** The set's glyph for what it is, worn where its vendor has no logo of its own: an app on
   * this Mac (Mail, Contacts), the browsing through this Mac. */
  glyph?: IconName;
  /** The shelf it sits on (a `ConnectorShelf` id). */
  shelf: string;
  /** What it is for, in a line on its tile: "Only the channels you pick". */
  what: string;
  /** Why it is worth connecting, for an app not connected whose site the user had in front on
   * their Mac on enough days lately, counted by the engine: "Open on 6 days in the past month.",
   * under its name. An area page's connect tile says it in place of `what`. */
  why?: string | null;
  /** What it is for, in full, as its drawer says it before connecting; its line when absent. */
  purpose?: string | null;
  /** What Atlas reads there, as a phrase: "Gmail, Calendar, Drive", "the channels you pick". */
  reads: string;
  /** What Atlas may draft through it, each draft waiting for the rep's yes; none for one it only
   * reads. */
  mayDraft?: string | null;
  status: ConnectorStatus;
  /** How it connects; null when there is nothing to press here (found on this computer). */
  connect: HowItConnects | null;
  /** Needs the rep: what stopped ("stopped accepting Atlas's sign-in on Sep 22"). Unavailable: why
   * it can't be connected here. On: what the rep should know of it, said on its tile ("Clay can't
   * find that research function"). */
  note?: string | null;
  /** Who it reads as, once connected: an address, a workspace. */
  account?: string | null;
  /** Who connected it through the rep's admin link, as the app says them: "finance@acme.com". */
  connectedBy?: string | null;
  /** Needs the rep: why it stopped, in the engine's words ("Google no longer accepts Atlas's
   * sign-in."). */
  problem?: string | null;
  /** The Slack workspace a connection is in, "Acme, acme.slack.com", and the rep as it knows
   * them, "Priya · priya@acme.com". */
  workspace?: string | null;
  member?: string | null;
  /** The products the rep allowed on this connection's sign-in ("Gmail", "Calendar"), for a
   * provider whose sign-in page has products to tick; absent for one that has none. */
  products?: string[] | null;
  /** The last sign-in to this connector that didn't connect, until the next one starts: why, in
   * the provider's words, and the link to pass to the company's IT admin when they must approve
   * Atlas first (Microsoft's admin consent). */
  signInProblem?: SignInProblem | null;
  /** The rep's answers to what it asks once connected, by question id. */
  answers?: Record<string, string> | null;
  /** When it last read (ISO), for one Atlas reads on a schedule. */
  readAt?: string | null;
  /** What it found, said on its tile once connected: "3 calendars, 41 meetings this week". */
  found?: string | null;
  /** The user's one connected mailbox, which most of Atlas's work hangs on: switched to another
   * account, or disconnected with a confirm that says what stops. */
  spine?: boolean;
  /** One Atlas reaches without a sign-in or key (`local-connectors.ts`), with what its drawer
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
  | { kind: "public"; source: ResearchSourceView }
  | { kind: "feeds"; read: FeedListResult };

/** Why a sign-in didn't connect, and the link for the company's IT admin when there is one. */
export interface SignInProblem {
  text: string;
  adminLink: string | null;
}

/** A link the rep sends their admin, who opens it to sign in for them: it works once, until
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

/** A sign-in the provider sent back without connecting: the connector's tiles carry why. */
export class SignInNotConnected extends Error {}

/** A kind of connector, shelved together on Add an app. */
export interface ConnectorShelf {
  id: string;
  /** Its word: "Mail", "CRM". */
  name: string;
  icon: IconName;
}

export interface ConnectorsRead {
  shelves: ConnectorShelf[];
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

/** The connectors' read, for what changes them to read again. */
export const CONNECTORS_KEY = ["connectors"] as const;

export function useConnectors() {
  return useQuery(connectorsQuery(useSources()));
}

export const connectorsQuery = (sources: Pick<AtlasSources, "connectors">) =>
  queryOptions({
    queryKey: CONNECTORS_KEY,
    queryFn: () => sources.connectors(),
    ...followed("connections"),
  });

/** A connector whose sign-in stopped, waiting on the rep to reconnect it. */
export const needsYou = (c: Connector) => c.status === "need";

/** The files Atlas takes, read again once it has read one. */
export const WAYS_IN_KEY = ["ways-in"] as const;

export function useWaysIn() {
  return useQuery(waysInQuery(useSources()));
}

export const waysInQuery = (sources: Pick<AtlasSources, "waysIn">) =>
  queryOptions({ queryKey: WAYS_IN_KEY, queryFn: () => sources.waysIn(), ...kept });
