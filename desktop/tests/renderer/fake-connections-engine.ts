// The fake engine's side of the rep's connections (fake-engine.ts builds on it, through
// fake-stackless-engine.ts): the connectors it offers, the connections it lists, the sign-ins it
// starts and the keys it takes, the public research sources and feeds beside them on the
// Connectors page, and the methods that answer for them.
import {
  RPC_ERROR_CODES,
  type ConnectionInviteResult,
  type ConnectionView,
  type ConnectorView,
  type CrmAccount,
  type KeyProvider,
  type MessagingSetupView,
  type Provider,
  type ResearchSourceView,
  type SettingGuess,
  type SignInProblem,
  type Workspace,
} from "../../src/contract/generated";
import { type ConnectionFields, SIGN_IN_PAGES, connectionView } from "./fake-connections";
import { CONNECTORS, type ConnectorEntry } from "./fake-catalogue";
import type { FakeEngine } from "./fake-engine";

export class FakeConnectionsEngine {
  /** The rep's connections as the engine lists them, in the order they were made. */
  readonly connections: ConnectionView[] = [];
  /** The providers the server has an OAuth client for. */
  providers: Provider[] = ["google", "microsoft", "slack"];
  /** Every connector the engine knows; a sign-in one is offered while its provider is in
   * `providers`. */
  connectorEntries: ConnectorEntry[] = [...CONNECTORS];
  /** Returned once after a messaging key connects; never part of the connection list. */
  messagingSetup: MessagingSetupView | null = null;
  /** The last sign-in that didn't connect, as the engine lists it. */
  signInProblem: SignInProblem | null = null;
  /** Set to refuse `connection.start` with these words, as the engine refuses an address an app
   * at the rep's own address can't be signed in at. */
  startRefusal: string | null = null;
  /** The account each sign-in asked the provider to sign in as (`login_hint`), in order. */
  loginHints: string[] = [];
  /** The admin link connection.invite answers. */
  adminLink: ConnectionInviteResult = {
    url: `https://atlas.example.com/connect/priya.${"ab".repeat(32)}`,
    expires_at: Date.now() / 1000 + 7 * 86_400,
  };
  /** The keys the engine's test read accepts: the connector and workspace each is for (or, for an
   * app of the apps table, the address it is shown as), Atlas's guesses at its settings, and what
   * the tile should say of it. */
  private readonly keys = new Map<
    string,
    {
      provider: KeyProvider;
      workspace: string;
      address?: string;
      guesses: Record<string, SettingGuess>;
      notice: string | null;
    }
  >();
  /** How many sign-ins the desktop started. */
  private signIns = 0;
  /** Whether it serves public research (its sources and feeds): off unless a test switches it on,
   * so a test of the engine's own connectors sees only theirs (`servePublicResearch`). */
  private publicResearch = false;
  /** The public feeds the rep added, as `research.feed_list` answers them. */
  publicFeeds: { id: string; name: string; url: string; observed_at: string | null }[] = [];
  /** Whether a cloud computer is there to read the feeds (`research.feed_list`'s `available`). */
  feedsAvailable = true;
  /** The public research sources, as `research.sources` answers them. */
  researchSources: ResearchSourceView[] = [];

  /** Serves public research: Hacker News, off, and the feeds the rep adds. */
  servePublicResearch(): void {
    this.publicResearch = true;
    this.researchSources = [
      {
        id: "hacker_news",
        name: "Hacker News",
        enabled: false,
        available: true,
        description: "Public stories and comments. No account or API key required.",
        problem: null,
      },
    ];
  }

  /** What an engine that doesn't serve public research answers. */
  private noPublicResearch(method: string) {
    return { code: RPC_ERROR_CODES.METHOD_NOT_FOUND, message: `Unknown method '${method}'.` };
  }

  /** The rep finished signing in to `address` in their browser: the engine lists it now, or
   * updates it when it is already connected. */
  connect(address: string, products = ["Gmail", "Calendar", "Drive"]): ConnectionView {
    const existing = this.connections.find((connection) => connection.address === address);
    const fields: ConnectionFields = { provider: "google", address, products };
    if (!existing) return this.connected(fields);
    Object.assign(existing, connectionView(existing.id, fields));
    return existing;
  }

  /** The rep finished signing in to the Microsoft account `address` in their browser. */
  connectMicrosoft(address: string, products = ["Outlook", "Calendar"]): ConnectionView {
    return this.connected({ provider: "microsoft", address, products });
  }

  /** The rep finished signing in to Apollo or an apps-table app as `address`, known as `name`. */
  connectApp(provider: Provider, address: string, name: string): ConnectionView {
    return this.connected({ provider, address, name });
  }

  /** The user finished connecting a Slack workspace as `address`, who goes by `name` there; the
   * workspace's id is made up unless given. */
  connectSlack(
    address: string,
    name: string,
    workspace: Omit<Workspace, "id"> & Partial<Workspace>,
  ): ConnectionView {
    const id = workspace.id ?? `T0TEAM${this.connections.length + 1}`;
    return this.connected({ provider: "slack", address, name, workspace: { id, ...workspace } });
  }

  /** The rep's admin opened their admin link and connected `provider` as `address`. */
  connectedByAdmin(provider: Provider, address: string, name: string): ConnectionView {
    return this.connected({ provider, address, name, connected_by: address });
  }

  /** The user finished connecting a CRM as `address`, who goes by `name` in its `account`; the
   * account's id is made up unless given. */
  connectCrm(
    provider: Provider,
    address: string,
    name: string,
    account: Omit<CrmAccount, "id"> & Partial<CrmAccount>,
  ) {
    const id = account.id ?? `${this.connections.length + 1}0000`;
    return this.connected({ provider, address, name, crm_account: { id, ...account } });
  }

  private connected(fields: ConnectionFields): ConnectionView {
    const connection = connectionView(`connection-${this.connections.length + 1}`, fields);
    this.connections.push(connection);
    return connection;
  }

  /** A key Instantly accepts, for the workspace named `workspace`, with Atlas's guesses. */
  instantlyKey(key: string, workspace: string, guesses: Record<string, SettingGuess> = {}): void {
    this.keys.set(key, { provider: "instantly", workspace, guesses, notice: null });
  }

  /** A key Clay accepts, for the workspace named `workspace`, and what the tile says of the
   * research function given with it (null: Clay found it). */
  clayKey(key: string, workspace: string, notice: string | null = null): void {
    this.keys.set(key, { provider: "clay", workspace, guesses: {}, notice });
  }

  /** A restricted key Stripe accepts, for the account named `account`. */
  stripeKey(key: string, account: string): void {
    this.keys.set(key, { provider: "stripe", workspace: account, guesses: {}, notice: null });
  }

  /** A key an app of the apps table accepts, its connection shown as `address` (Nutshell's login
   * email; empty for an app whose key says nothing of whose it is). */
  appKey(provider: KeyProvider, key: string, address = ""): void {
    this.keys.set(key, { provider, workspace: "", address, guesses: {}, notice: null });
  }

  /** The rep connected the Instantly workspace `workspace`, with these answers. */
  connectInstantly(workspace: string, settings: Record<string, string> = {}): ConnectionView {
    return this.connectWithKey("instantly", workspace, settings);
  }

  private connectWithKey(
    provider: KeyProvider,
    workspace: string,
    settings: Record<string, string> = {},
    address = "",
  ): ConnectionView {
    return this.connected({ provider, address, name: workspace, settings: { ...settings } });
  }

  /** The connection stopped working, as the engine found out using it. */
  lose(id: string, problem: string): void {
    const connection = this.connections.find((each) => each.id === id);
    if (!connection) throw new Error(`no connection ${id}`);
    Object.assign(connection, { state: "needs_reconnect", problem });
  }

  /** The provider stopped accepting the connection's sign-in, as the engine found out using it. */
  signedOut(address: string, problem: string): void {
    const connection = this.connections.find((each) => each.address === address);
    if (!connection) throw new Error(`no connection ${address}`);
    Object.assign(connection, { state: "needs_reconnect", problem });
  }

  /** The methods about connections, answered as the engine answers them. */
  protected readonly connectionHandlers: Pick<
    FakeEngine["handlers"],
    | "connection.start"
    | "connection.invite"
    | "connection.list"
    | "connector.list"
    | "connection.add_key"
    | "connection.update"
    | "connection.remove"
    | "research.feed_list"
    | "research.feed_add"
    | "research.feed_remove"
    | "research.sources"
    | "research.enable"
  > = {
    "connection.start": ({ provider, settings, login_hint }, { answer, refuse }) => {
      if (login_hint) this.loginHints.push(login_hint);
      if (!this.providers.includes(provider))
        return refuse({
          code: RPC_ERROR_CODES.INVALID_PARAMS,
          message: "Google isn't set up on this Atlas server yet.",
        });
      if (this.startRefusal)
        return refuse({ code: RPC_ERROR_CODES.INVALID_PARAMS, message: this.startRefusal });
      // A sign-in starting clears the last one's problem, as the engine's does.
      this.signInProblem = null;
      // An app at the rep's own address signs in there, and the engine names that page's host.
      const own = settings?.address ? new URL(settings.address) : null;
      const page = `${own ? own.origin : ""}${SIGN_IN_PAGES[provider]}`;
      answer({ url: `${page}?state=${++this.signIns}`, sign_in_host: own?.hostname ?? null });
    },
    "connection.invite": (_params, { answer }) => answer(structuredClone(this.adminLink)),
    "connection.list": (_params, { answer }) =>
      answer({
        connections: structuredClone(this.connections),
        providers: [...this.providers],
        sign_in_problem: this.signInProblem,
      }),
    "connector.list": (_params, { answer }) =>
      answer({
        connectors: this.connectorEntries.map((entry): ConnectorView => {
          const signsIn = (this.providers as string[]).includes(entry.id);
          const tile = {
            offered: entry.connects_by !== "sign_in" || signsIn,
            // As the engine's: only where the server can sign in to it.
            admin_invite: !!entry.admin_invite && signsIn,
            connections: structuredClone(
              this.connections.filter((connection) => connection.provider === entry.id),
            ),
          };
          // One taking either takes only its key where the engine can't sign in to it.
          if (entry.connects_by === "sign_in_or_key" && !signsIn)
            return { ...entry, ...tile, connects_by: "key" };
          return { ...entry, ...tile };
        }),
      }),
    "connection.add_key": ({ connector, key, settings }, { answer }) => {
      const accepted = this.keys.get(key);
      const name = this.connectorEntries.find((entry) => entry.id === connector)?.name ?? connector;
      if (!accepted || accepted.provider !== connector)
        return answer({
          connection: null,
          refused: `${name} didn't accept that key. Check you copied all of it, then try again.`,
          guesses: {},
        });
      const address = accepted.address ?? "";
      const existing = this.connections.find(
        (each) =>
          each.provider === connector &&
          each.name === accepted.workspace &&
          each.address === address,
      );
      const connection =
        existing ?? this.connectWithKey(connector, accepted.workspace, {}, address);
      Object.assign(connection, { state: "connected", problem: null, notice: accepted.notice });
      Object.assign(connection.settings, settings);
      const setup = this.messagingSetup;
      this.messagingSetup = null;
      answer({
        connection: structuredClone(connection),
        refused: null,
        guesses: accepted.guesses,
        setup,
      });
    },
    "connection.update": ({ connection_id, settings }, { answer, refuse }) => {
      const connection = this.connections.find((each) => each.id === connection_id);
      if (!connection)
        return refuse({
          code: RPC_ERROR_CODES.INVALID_PARAMS,
          message: `No connection '${connection_id}'.`,
        });
      Object.assign(connection.settings, settings);
      answer({ connection: structuredClone(connection) });
    },
    "connection.remove": ({ connection_id }, { answer, refuse }) => {
      const index = this.connections.findIndex((connection) => connection.id === connection_id);
      if (index < 0)
        return refuse({
          code: RPC_ERROR_CODES.INVALID_PARAMS,
          message: `No connection '${connection_id}'.`,
        });
      this.connections.splice(index, 1);
      answer({});
    },
    "research.feed_list": (_, exchange) => {
      if (!this.publicResearch) return exchange.refuse(this.noPublicResearch("research.feed_list"));
      exchange.answer({
        feeds: this.publicFeeds,
        available: this.feedsAvailable,
        notice: "Public feeds use the isolated cloud computer; its runtime allowance applies.",
      });
    },
    "research.feed_add": (params, exchange) => {
      const feed = {
        id: `feed-${this.publicFeeds.length + 1}`,
        name: params.name,
        url: params.url,
        observed_at: null,
      };
      this.publicFeeds.push(feed);
      exchange.answer({ feed });
    },
    "research.feed_remove": (params, exchange) => {
      this.publicFeeds = this.publicFeeds.filter((feed) => feed.id !== params.feed_id);
      exchange.answer({
        feeds: this.publicFeeds,
        available: this.feedsAvailable,
        notice: "Its runtime allowance applies.",
      });
    },
    "research.sources": (_, exchange) => {
      if (!this.publicResearch) return exchange.refuse(this.noPublicResearch("research.sources"));
      exchange.answer({ sources: this.researchSources });
    },
    "research.enable": (params, exchange) => {
      const source = this.researchSources.find((source) => source.id === params.source);
      if (source) source.enabled = params.enabled;
      exchange.answer({ sources: this.researchSources });
    },
  };
}
