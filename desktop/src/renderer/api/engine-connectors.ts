// The Connectors page's sources the engine serves: its connectors and the user's connections
// under each (connector.list) as the page's tiles, with the last sign-in that didn't connect
// (connection.list's sign_in_problem); a sign-in started by the engine (connection.start, given
// what its drawer asks first: an app at the user's own address, that address, and, while Atlas
// runs on another computer, the port of main's sign-in relay), opened in the user's browser
// through the bridge (at the one host the engine named, for an app at the user's own address),
// or for a sign-in by a code to type on the provider's page (GitHub's) that code handed to the
// drawer, and watched until it lands or comes back unconnected; a
// key the engine tests and keeps (connection.add_key) and the answers a connection asks for
// (connection.update); a link for the user's admin to sign in with instead (connection.invite);
// the user's own app with a provider, for an Atlas with no app of Esoteria's there, saved or
// removed (connector.own_app.save, connector.own_app.remove), or the token it showed pasted where
// the provider's sign-in can't come back to this Atlas (connector.own_app.connect);
// removing a connection (connection.remove); switching the user's one mailbox to another account
// (a sign-in beside it, then the old one removed); and the health line: Atlas's AI model when it
// can't be called (model.health), else the first connection that stopped working, else Atlas's
// Chrome that can't start (browser.health).
import { answerOf } from "../../shared/engine-client";
import { RPC_ERROR_CODES } from "../../contract/generated";
import type {
  ConnectionAddKeyResult,
  ConnectionView,
  ConnectorListResult,
  ConnectorSetting,
  KeyProvider,
  Provider,
  SignInProblem as EngineSignInProblem,
  ConnectorShelf as EngineShelf,
  ConnectorView,
  OwnAppTokenView,
  OwnAppView,
} from "../../contract/generated";
import type { OwnSignIn } from "../../preload/bridge";
import { EngineError } from "../../shared/engine-client";
import { heldOn, NO_AI } from "../../shared/no-ai";
import type { EngineClient } from "./index";
import {
  type Connector,
  type ConnectorShelf,
  type ConnectorsRead,
  type HowItConnects,
  type KeyAnswer,
  type KeyField,
  type KeyInstead,
  type OwnApp,
  type PastedKeys,
  type SignInCode,
  SignInNotConnected,
  signsInBuiltIn,
  signsInNow,
} from "./connectors";
import type { AtlasSources, HealthAlert } from "./sources";
import { every } from "../lib/timers";

/** The sources that come from the engine in every build, sample data or not. */
export type EngineServed =
  | "connectors"
  | "signInTo"
  | "connectWithKey"
  | "inviteAdmin"
  | "saveOwnApp"
  | "removeOwnApp"
  | "connectOwnApp"
  | "saveAnswers"
  | "switchAccount"
  | "disconnect"
  | "health";

/** Each shelf by its word and icon, in the order the page shows them: mail first, where the rep
 * starts (old Atlas's "Start here"). */
const SHELVES: Record<EngineShelf, Omit<ConnectorShelf, "id">> = {
  mail_and_calendar: { name: "Mail and calendar", icon: "mail" },
  crm: { name: "CRM", icon: "crm" },
  find_people: { name: "Find people", icon: "people" },
  research: { name: "Research", icon: "research" },
  outreach: { name: "Outreach", icon: "target" },
  finance: { name: "Finance", icon: "finance" },
  automation: { name: "Automation", icon: "bolt" },
  chat: { name: "Chat", icon: "chat" },
  docs: { name: "Documents", icon: "doc" },
  projects: { name: "Projects and tasks", icon: "list" },
  code: { name: "Code", icon: "eng" },
};

/** Each sign-in provider's words: what to do on its page while the rep signs in there, what to
 * know before it opens, and whether it has products for the rep to tick (only Google's and
 * Microsoft's have, so a connection elsewhere lists none). */
const SIGN_INS: Record<Provider, { hint: string; beforehand?: string; ticks: boolean }> = {
  dataverse: {
    hint: "Sign in to your company Dataverse environment and authorize Atlas.",
    ticks: false,
  },
  zoho_books: { hint: "Select the organization you entered, then authorize Atlas.", ticks: false },
  zoho_crm: { hint: "Sign in to your Zoho CRM account and authorize Atlas.", ticks: false },
  zoho_desk: {
    hint: "Select the same support portal as the organization ID you entered, then authorize Atlas.",
    ticks: false,
  },
  custom_mcp: { hint: "Sign in to your hosted MCP server.", ticks: false },
  google: {
    hint: "Google may warn that it hasn't verified Atlas yet: choose Advanced, then Go to Atlas (unsafe).",
    ticks: true,
  },
  microsoft: {
    hint: "If your company's IT must approve Atlas first, Microsoft will say so.",
    ticks: true,
  },
  slack: {
    hint: "Pick the workspace at the top of Slack's page, then press Allow.",
    // Slack never sends the rep back when they ask their admin instead, so Atlas says it first.
    beforehand:
      "If your company's Slack asks you to request approval, send the request; once your admin approves, connect Slack again here.",
    ticks: false,
  },
  figma: {
    hint: "Allow Figma REST access. Native editing needs separate approved access.",
    ticks: false,
  },
  linear: { hint: "Choose your Linear organization, then allow Atlas.", ticks: false },
  notion: { hint: "Choose your workspace and select the pages Atlas may access.", ticks: false },
  hubspot: { hint: "Pick your company's HubSpot account, then press Connect app.", ticks: false },
  salesforce: { hint: "Log in to your company's Salesforce, then press Allow.", ticks: false },
  pipedrive: {
    hint: "Pick your company's Pipedrive account, then press Allow and Install.",
    ticks: false,
  },
  github: {
    hint: "Authorize Atlas, then pick the repositories it may use in GitHub's Manage.",
    ticks: false,
  },
  apollo: { hint: "Sign in to Apollo if it asks, then press Allow.", ticks: false },
  reddit: {
    hint: "Allow identity and public read access for the approved application.",
    beforehand:
      "Your operator must record Reddit commercial access, rates and supported retention before connecting.",
    ticks: false,
  },
  attio: { hint: "Sign in to Attio if it asks, then allow Atlas.", ticks: false },
  // Close lets the rep pick how much Atlas may do; its updates need the most.
  close: {
    hint: "Sign in to Close if it asks, then allow Atlas with the access it asks for, so it can update your records.",
    ticks: false,
  },
  folk: { hint: "Sign in to folk if it asks, then allow Atlas.", ticks: false },
  streak: { hint: "Sign in to Streak if it asks, then allow Atlas.", ticks: false },
  // Each Day.ai sign-in acts as the workspace and assistant the rep picks there.
  dayai: {
    hint: "Sign in to Day.ai if it asks, pick the workspace and assistant Atlas works as, then allow Atlas.",
    ticks: false,
  },
  affinity: { hint: "Sign in to Affinity if it asks, then allow Atlas.", ticks: false },
  hunter: { hint: "Sign in to Hunter if it asks, then allow Atlas.", ticks: false },
  prospeo: { hint: "Sign in to Prospeo if it asks, then allow Atlas.", ticks: false },
  rocketreach: { hint: "Sign in to RocketReach if it asks, then allow Atlas.", ticks: false },
  // Each Anymail Finder sign-in is for the one workspace the rep picks there.
  anymailfinder: {
    hint: "Sign in to Anymail Finder if it asks, pick your workspace, then allow Atlas.",
    ticks: false,
  },
  findymail: { hint: "Sign in to Findymail if it asks, then allow Atlas.", ticks: false },
  lusha: { hint: "Sign in to Lusha if it asks, then allow Atlas.", ticks: false },
  leadmagic: { hint: "Sign in to LeadMagic if it asks, then allow Atlas.", ticks: false },
  dropcontact: { hint: "Sign in to Dropcontact if it asks, then allow Atlas.", ticks: false },
  // Each Bouncer sign-in is for the one organization the rep picks there.
  bouncer: {
    hint: "Sign in to Bouncer if it asks, pick your organization, then allow Atlas.",
    ticks: false,
  },
  theirstack: { hint: "Sign in to TheirStack if it asks, then allow Atlas.", ticks: false },
  storeleads: { hint: "Sign in to Store Leads if it asks, then allow Atlas.", ticks: false },
  explorium: { hint: "Sign in to Explorium if it asks, then allow Atlas.", ticks: false },
  activecampaign: {
    hint: "Log in to your ActiveCampaign account if it asks, then allow Atlas.",
    ticks: false,
  },
  copper: { hint: "Log in to Copper if it asks, then authorize Atlas.", ticks: false },
  tomba: { hint: "Sign in to Tomba if it asks, then allow Atlas.", ticks: false },
  // n8n shows Atlas nothing until its admin switches on MCP access and picks the workflows.
  n8n: {
    hint: "Sign in to your n8n if it asks, then allow Atlas.",
    beforehand:
      "Your n8n admin must first switch on MCP access, in Settings, Instance-level MCP, and make each workflow Atlas may use available in MCP.",
    ticks: false,
  },
  brex: {
    hint: "Sign in to Brex with your own login, then press Allow.",
    // Brex lets anyone connect only once an admin turns on "Brex in AI assistants".
    beforehand:
      "If Brex says AI assistants are off, ask a Brex admin to turn on Brex in AI assistants under Settings, then Beta features.",
    ticks: false,
  },
  mercury: {
    hint: "Sign in to Mercury with your own login, then press Allow. Atlas only reads Mercury.",
    ticks: false,
  },
  expensify: {
    hint: "Sign in to Expensify with your own login, then press Allow. Atlas only reads Expensify.",
    ticks: false,
  },
  navan: {
    hint: "Sign in to Navan with your company's single sign-on or your password, then press Allow.",
    // Navan lets a company on single sign-on connect only once its admin switches MCP on.
    beforehand:
      "If your company signs in to Navan through single sign-on, a Navan admin must first switch on MCP under Company, then Integrations.",
    ticks: false,
  },
  stripe: {
    hint: "Pick your Stripe account, then install Atlas's app. Atlas acts within what the app asks for.",
    // Only a Stripe admin can install an app; anyone else sends their admin a link to sign in
    // with, or connects with a key their admin made.
    beforehand:
      "Only a Stripe admin can install Atlas's Stripe App. If you aren't one, send your admin a link to sign in with, or ask them for a restricted key and paste it below instead.",
    ticks: false,
  },
  link: {
    hint: "Sign in to Link with your own wallet, then press Allow. Atlas asks you in Link before any purchase.",
    // Link's agent payments are for US and Canadian customers only.
    beforehand: "Link pays only for customers in the US and Canada.",
    ticks: false,
  },
  quickbooks: {
    hint: "Sign in to Intuit, pick your company, then press Connect.",
    // Only a QuickBooks company admin can connect an app; anyone else sends their admin a link.
    beforehand:
      "Only a QuickBooks admin can connect Atlas. If you aren't one, send your admin a link to sign in with.",
    ticks: false,
  },
  xero: {
    hint: "Sign in to Xero, pick one organisation, then press Allow access.",
    // One sign-in connects one organisation; each other one is connected again on its own.
    beforehand:
      "Atlas connects one Xero organisation at a time. To connect another, press Connect again and pick it.",
    ticks: false,
  },
  ramp: {
    hint: "Sign in to Ramp with your own login, then press Allow. Atlas acts with your own Ramp permissions.",
    // A Ramp admin can limit who may connect Ramp MCP.
    beforehand:
      "If Ramp says you can't connect, ask a Ramp admin to let you use Ramp MCP under Company, then Integrations.",
    ticks: false,
  },
  intercom: { hint: "Sign in to Intercom if it asks, then allow Atlas.", ticks: false },
  calendly: { hint: "Log in to Calendly if it asks, then allow Atlas.", ticks: false },
  fireflies: { hint: "Sign in to Fireflies if it asks, then allow Atlas.", ticks: false },
  dropbox: { hint: "Sign in to Dropbox if it asks, then allow Atlas.", ticks: false },
  // Each Gamma sign-in is for the one workspace the rep picks there.
  gamma: {
    hint: "Sign in to Gamma if it asks, pick your workspace, then allow Atlas.",
    ticks: false,
  },
  canva: { hint: "Sign in to Canva if it asks, then allow Atlas.", ticks: false },
  // One Miro team at a time, across every app the rep connects Miro to.
  miro: {
    hint: "Sign in to Miro if it asks, pick your team, then allow Atlas.",
    beforehand:
      "Miro connects one team at a time: picking another team here disconnects Miro's other apps from the first.",
    ticks: false,
  },
  // Atlassian takes sign-ins only from addresses the rep's organization allows.
  atlassian: {
    hint: "Log in to Atlassian if it asks, pick your site, then press Accept.",
    beforehand:
      "If Atlassian says your organization admin must authorize Atlas, ask them to add Atlas under Rovo MCP server, Domain settings, then connect again.",
    ticks: false,
  },
  // Each Asana sign-in is for the one workspace the rep picks there.
  asana: {
    hint: "Log in to Asana if it asks, pick your workspace, then press Allow.",
    ticks: false,
  },
  // Every monday.com account's admin approves Atlas once.
  monday: {
    hint: "Log in to monday.com if it asks, then allow Atlas.",
    beforehand:
      "If monday.com says admin approval is required, press Request approval; once your admin approves Atlas, connect again here.",
    ticks: false,
  },
  clickup: {
    hint: "Log in to ClickUp if it asks, pick the workspaces Atlas may use, then allow Atlas.",
    ticks: false,
  },
  todoist: { hint: "Log in to Todoist if it asks, then press Agree.", ticks: false },
  // The rep picks every base, or only some, on Airtable's page.
  airtable: {
    hint: "Log in to Airtable if it asks, choose the bases Atlas may use, then grant access.",
    ticks: false,
  },
};

const isShelf = (id: string): id is EngineShelf => Object.hasOwn(SHELVES, id);

/** The id a pasted key is sent under: the connector's own, for one the engine lists as taking a
 * key; throws for one that only signs in. Which ids take a key is the engine's to say (a newer
 * server's may be one this build doesn't name), so it isn't checked here. */
function keyProvider(c: ConnectorView): KeyProvider {
  if (c.connects_by === "sign_in") throw new Error(`${c.name} takes no key`);
  return c.id;
}

/** The provider a connector signs in with; throws for a connector that takes only a key. */
function signInProvider(c: ConnectorView): Provider {
  if (c.connects_by === "key") throw new Error(`${c.name} takes a key`);
  return c.id;
}

/** How often Atlas asks whether a sign-in landed while the rep is in their browser; it also asks
 * when they come back to the window. */
const SIGN_IN_POLL_MS = 3_000;

export function engineConnectors({
  engine,
  openSignIn,
  signInRelay = async () => null,
}: {
  engine: EngineClient;
  openSignIn: (url: string, own?: OwnSignIn) => Promise<void>;
  /** Where main's sign-in relay listens while Atlas runs on another computer; null otherwise. */
  signInRelay?: () => Promise<number | null>;
}): Pick<AtlasSources, EngineServed> {
  const list = async () => (await engine.request("connector.list", {})).connectors;
  /** A sign-in in the user's browser, or by a code handed to `shown` for the user to type on the
   * provider's page, watched until a connection to `provider` lands (new, or one that changed) or
   * the sign-in comes back unconnected. */
  const signIn = async (
    provider: Provider,
    signal: AbortSignal,
    answers?: Record<string, string>,
    as?: string,
    shown?: (code: SignInCode) => void,
  ): Promise<ConnectionView> => {
    // connection.list, unlike connector.list, says when a sign-in came back without connecting.
    const signIns = async () => {
      const { connections, sign_in_problem } = await engine.request("connection.list", {});
      return {
        connections: connections.filter((each) => each.provider === provider),
        problem: sign_in_problem?.provider === provider ? sign_in_problem : null,
      };
    };
    const before = (await signIns()).connections;
    const relay = await signInRelay();
    const {
      url,
      sign_in_host: host,
      device,
    } = await engine
      .once("connection.start", {
        provider,
        ...(answers ? { settings: answers } : {}),
        ...(as ? { login_hint: as } : {}),
        ...(relay !== null ? { relay_port: relay } : {}),
      })
      .then(answerOf);
    if (device) {
      if (!shown)
        throw new Error("Connect it on the Connectors page, which shows the code to type.");
      shown({ userCode: device.user_code, url, expiresAt: device.expires_at * 1000 });
    } else await (host ? openSignIn(url, { provider, host }) : openSignIn(url));
    return whenChanged(async () => {
      const now = await signIns();
      const found = now.connections.find((each) => !before.some((was) => same(was, each)));
      if (found) return found;
      if (now.problem) throw new SignInNotConnected(now.problem.text);
      return null;
    }, signal);
  };
  return {
    connectors: async () => {
      const [listed, { sign_in_problem }] = await Promise.all([
        engine.request("connector.list", {}),
        engine.request("connection.list", {}),
      ]);
      return connectorsRead(listed, sign_in_problem);
    },
    async signInTo(id, signal, answers, as, shown) {
      const connector = owning(await list(), id);
      return account(await signIn(signInProvider(connector), signal, answers, as, shown));
    },
    async connectWithKey(id, values) {
      const connector = owning(await list(), id);
      const { key = "", ...answers } = values;
      const privateNames = new Set(
        connector.settings.filter((setting) => setting.secret).map((setting) => setting.id),
      );
      const settings = Object.fromEntries(
        Object.entries(answers).filter(([name]) => !privateNames.has(name)),
      );
      const secrets = Object.fromEntries(
        Object.entries(answers).filter(([name]) => privateNames.has(name)),
      );
      const answer = await engine
        .once("connection.add_key", {
          connector: keyProvider(connector),
          key,
          settings,
          ...(privateNames.size ? { secrets } : {}),
        })
        .then(answerOf);
      return keyAnswer(answer);
    },
    async inviteAdmin(id) {
      const connector = owning(await list(), id);
      const { url, expires_at } = await engine
        .once("connection.invite", {
          provider: signInProvider(connector),
        })
        .then(answerOf);
      return { url, expiresAt: expires_at * 1000 };
    },
    async saveOwnApp(id, clientId, clientSecret) {
      const provider = signInProvider(owning(await list(), id));
      await engine.once("connector.own_app.save", {
        provider,
        client_id: clientId,
        client_secret: clientSecret,
      });
    },
    async removeOwnApp(id) {
      const provider = signInProvider(owning(await list(), id));
      await engine.once("connector.own_app.remove", { provider });
    },
    async connectOwnApp(id, token) {
      const provider = signInProvider(owning(await list(), id));
      const { connection } = await engine
        .once("connector.own_app.connect", { provider, token })
        .then(answerOf);
      return account(connection);
    },
    saveAnswers: async (id, answers) => {
      await engine.once("connection.update", { connection_id: id, settings: answers });
    },
    // The new account signs in beside the old, which keeps reading until it lands; then the old
    // one goes, unless the rep signed in as the same account again.
    async switchAccount(id, signal) {
      const connector = owning(await list(), id);
      const landed = await signIn(signInProvider(connector), signal);
      if (landed.id !== id) await engine.once("connection.remove", { connection_id: id });
      return account(landed);
    },
    disconnect: async (id) => {
      await engine.once("connection.remove", { connection_id: id });
    },
    health: async () =>
      (await modelHealth(engine)) ?? healthOf(await list()) ?? (await browserHealth(engine)),
  };
}

function keyAnswer({ connection, refused, guesses, setup }: ConnectionAddKeyResult): KeyAnswer {
  if (!connection) return { refused: refused ?? "Atlas couldn't connect it." };
  return {
    connected: connection.id,
    account: account(connection),
    guesses,
    notice: connection.notice,
    setup,
  };
}

/** Atlas's AI model when it can't be called for anyone: it comes before any connection, as no work
 * goes on until it is fixed, and the engine holds the work meanwhile. An invited guest whose free
 * week's AI allowance is used up reads that, and that starting a plan carries the work on. An
 * engine from before model.health has none to tell. */
async function modelHealth(engine: EngineClient): Promise<HealthAlert | null> {
  try {
    const { problem, allowance_used, fix } = await engine.request("model.health", {});
    if (!problem) return null;
    if (allowance_used)
      return {
        text: "Your free week's AI allowance is used up",
        detail: "Start a plan and Atlas carries on where it left off.",
        others: 0,
        kind: "model",
        startsPlan: true,
      };
    // The user's own AI is theirs to choose or fix, in Settings › Model; the rest is Esoteria's.
    if (fix === "yours")
      return { ...(await heldOnYours(engine, problem)), others: 0, kind: "model" };
    return {
      text: "Atlas can't reach its AI model",
      detail: `${problem} Atlas holds its work meanwhile and carries on by itself once it's fixed.`,
      others: 0,
      kind: "model",
    };
  } catch (error) {
    if (error instanceof EngineError && error.code === RPC_ERROR_CODES.METHOD_NOT_FOUND)
      return null;
    throw error;
  }
}

/** A Self-hosted Atlas whose own Chrome can't start: Atlas can't browse on this computer, why, what
 * fixes it and the command to run. It comes after the model and any lost connection, as Atlas's
 * other work goes on without it. An engine from before browser.health has none to tell. */
async function browserHealth(engine: EngineClient): Promise<HealthAlert | null> {
  try {
    const { why, fix, command } = await engine.request("browser.health", {});
    if (!why) return null;
    return {
      text: `Atlas can't browse here: ${why.replace(/\.$/, "")}`,
      detail: fix ?? "",
      others: 0,
      kind: "browser",
      command: command ?? undefined,
    };
  } catch (error) {
    if (error instanceof EngineError && error.code === RPC_ERROR_CODES.METHOD_NOT_FOUND)
      return null;
    throw error;
  }
}

/** The line for a model held on the user's own AI, in the words for what Settings › Model offers on
 * this Atlas (`heldOn`): with nothing chosen, its choices; on a subscription that can't run, the
 * engine's words naming it, split at their colon; else their key. Its key opens Settings › Model. */
async function heldOnYours(
  engine: EngineClient,
  problem: string,
): Promise<Pick<HealthAlert, "text" | "detail" | "opensModel">> {
  const view = await engine.request("model_key.get", {}).catch(() => null);
  const on = view ? heldOn(view) : "key";
  const carriesOn = "Atlas holds its work meanwhile and carries on by itself once it can.";
  if (on === "no-ai")
    return { text: NO_AI.title, detail: `${NO_AI.choices} ${carriesOn}`, opensModel: true };
  const [named, why] = problem.split(/: (.*)/s);
  if (on === "subscription" && why)
    return { text: named ?? problem, detail: `${why} ${carriesOn}`, opensModel: true };
  return {
    text: "Atlas needs your AI key",
    detail: `${problem} Atlas holds its work meanwhile and carries on by itself once a key works.`,
    opensModel: true,
  };
}

/** The first connection that stopped working, by its connector and account, with what the engine
 * said of it and how many more need the rep; null when every connection works. */
export function healthOf(connectors: ConnectorView[]): HealthAlert | null {
  const lost = connectors.flatMap((c) =>
    c.connections
      .filter((connection) => connection.state === "needs_reconnect")
      .map((connection) => ({ c, connection })),
  );
  const first = lost[0];
  if (!first) return null;
  const who = account(first.connection);
  return {
    text: `Atlas lost access to ${first.c.name}${who ? `, ${who}` : ""}`,
    detail: first.connection.problem ?? "Reconnect it so Atlas can use it again.",
    others: lost.length - 1,
    connector: first.connection.id,
    app: first.c.name,
    account: who,
    kind: "connection",
  };
}

/** The engine's list as the page's tiles: a connector with no connections is one tile to add, shown
 * only when this server offers it or the user's own app with it, so the user is never offered what
 * can't connect; each connection is a tile of its own. Every tile of the connector whose last
 * sign-in didn't connect carries that `problem`. */
export function connectorsRead(
  { connectors }: ConnectorListResult,
  problem: EngineSignInProblem | null = null,
): ConnectorsRead {
  const shelves = Object.keys(SHELVES)
    .filter(isShelf)
    .map((id) => ({ id, ...SHELVES[id] }));
  // The rep's mail carries everything else: the one mailbox left connected switches account and is
  // never disconnected (old Atlas ADR-298, ADR-525).
  const mailboxes = connectors
    .filter((c) => MAIL.has(c.id))
    .flatMap((c) => c.connections.filter((connection) => connection.state === "connected"));
  return {
    shelves,
    connectors: connectors.flatMap((c): Connector[] => {
      const tile = {
        signInProblem:
          problem?.provider === c.id ? { text: problem.text, adminLink: problem.admin_link } : null,
        name: c.name,
        monogram: c.name.slice(0, 2).toUpperCase(),
        shelf: c.shelf,
        what: c.what,
        why: c.why ?? null,
        reads: c.reads,
        mayDraft: c.may_draft,
        connect: howItConnects(c),
      };
      const offered = c.offered || (c.connects_by !== "key" && !!c.own_app);
      if (!c.connections.length) return offered ? [{ ...tile, id: c.id, status: "off" }] : [];
      return c.connections.map((connection) => ({
        ...tile,
        id: connection.id,
        connector: c.id,
        status: connection.state === "connected" ? "on" : "need",
        note: connection.state === "connected" ? connection.notice : "needs reconnecting",
        account: account(connection),
        connectedBy: connection.connected_by,
        problem: connection.problem,
        workspace: place(connection),
        member:
          connection.workspace || connection.crm_account
            ? [connection.name, connection.address].filter(Boolean).join(" · ")
            : null,
        products: c.connects_by === "sign_in" && SIGN_INS[c.id].ticks ? connection.products : null,
        answers: connection.settings,
        spine: mailboxes.length === 1 && mailboxes[0]?.id === connection.id,
      }));
    }),
  };
}

/** A connector's drawer: its sign-in, with what it asks before it (an app at the rep's own address:
 * that address) and the key it takes instead when it takes either, in view where only an admin may
 * sign in; or its key alone, with the user's own app to set up instead where only that could sign
 * in and none is saved yet. */
function howItConnects(c: ConnectorView): HowItConnects {
  if (c.connects_by === "key") return { kind: "key", ...pastedKeys(c) };
  const ownApp = c.own_app ? ownAppOf(c.own_app) : null;
  if (c.connects_by === "sign_in_or_key" && !signsInNow(ownApp))
    return { kind: "key", ...pastedKeys(c), ownApp };
  const throughOwnApp = ownApp && !signsInBuiltIn(ownApp);
  const { hint, beforehand } = { ...SIGN_INS[c.id], ...(throughOwnApp && OWN_APP_SIGN_INS[c.id]) };
  const fields = c.settings
    .filter((setting) => setting.asked === "before_sign_in")
    .map(settingField);
  const adminInvite = c.admin_invite;
  const orKey: KeyInstead | null =
    c.connects_by === "sign_in_or_key"
      ? { keys: pastedKeys(c), shown: adminInvite ? "beside" : "folded" }
      : null;
  return { kind: "signIn", provider: c.name, hint, beforehand, fields, orKey, adminInvite, ownApp };
}

/** What a sign-in through the user's own app says in place of the words for Esoteria's app: the
 * app Google hasn't verified is the user's own. */
const OWN_APP_SIGN_INS: Partial<Record<Provider, { hint: string }>> = {
  google: {
    hint: "Google may warn that it hasn't verified your app: choose Advanced, then go to your app.",
  },
};

function ownAppOf(view: OwnAppView | OwnAppTokenView): OwnApp {
  if (view.kind === "token")
    return {
      kind: "token",
      console: view.console,
      steps: view.steps,
      manifest: view.manifest,
      tokenName: view.token_name,
      tokenPrefix: view.token_prefix,
      builtIn: view.built_in,
    };
  return {
    kind: "client",
    console: view.console,
    steps: view.steps,
    returnAddress: view.return_address,
    scopes: view.scopes,
    optionalScopes: view.optional_scopes,
    clientId: view.client_id,
    builtIn: view.built_in,
  };
}

/** A key connector's fields: the key, what it asks beside the key (each with its help), where to
 * find the key, and what it asks once the key is good. */
function settingField(setting: ConnectorSetting): KeyField {
  const { id, label, help, default: value } = setting;
  const words = { id, label, help, value };
  return setting.kind === "choice"
    ? { ...words, kind: "choice", choices: setting.choices }
    : { ...words, kind: "text", secret: setting.secret };
}

function pastedKeys(c: ConnectorView): PastedKeys {
  return {
    fields: [
      { id: "key", label: `${c.name} key`, secret: true },
      ...c.settings.filter((setting) => setting.asked === "with_key").map(settingField),
    ],
    help: c.key_help?.words ?? null,
    link: c.key_help?.link ?? null,
    asks: c.settings
      .filter((setting) => setting.asked === "after_key" && setting.kind === "choice")
      .map(({ id, label, help, choices }) => ({ id, label, help, choices })),
  };
}

/** As whom a connection reads: its address, for Slack or Notion with the workspace it is in, for a
 * CRM with its account, and for one with no address (an Instantly workspace) its name. */
function account(connection: ConnectionView | null): string | null {
  if (!connection) return null;
  if (connection.workspace)
    return `${connection.address || connection.name} in ${connection.workspace.name}`;
  if (connection.crm_account) return `${connection.address} in ${connection.crm_account.name}`;
  return connection.address || connection.name;
}

/** Where a connection is: a Slack or Notion workspace (with its address, when it has one) or a CRM
 * account; null for any other. */
function place(connection: ConnectionView): string | null {
  const { workspace, crm_account: crm } = connection;
  if (workspace) return [workspace.name, workspace.address].filter(Boolean).join(", ");
  return crm ? crm.name : null;
}

/** The connector a tile is, by its own id or one of its connections'. */
function owning(connectors: ConnectorView[], id: string): ConnectorView {
  const found = connectors.find(
    (c) => c.id === id || c.connections.some((connection) => connection.id === id),
  );
  if (!found) throw new Error(`Atlas doesn't list ${id} any more`);
  return found;
}

const same = (a: ConnectionView, b: ConnectionView) => JSON.stringify(a) === JSON.stringify(b);

/** The connectors that are the rep's mailbox. */
const MAIL: ReadonlySet<string> = new Set(["google", "microsoft"]);

/** Asks `check` every few seconds and whenever the window gets focus, until it finds something;
 * rejects once `signal` gives up, or with a `SignInNotConnected` the check throws. Any other
 * failed check (Atlas away for a moment) is asked again. */
function whenChanged<T>(check: () => Promise<T | null>, signal: AbortSignal): Promise<T> {
  return new Promise((resolve, reject) => {
    let busy = false;
    const look = () => {
      if (busy) return;
      busy = true;
      check()
        .then(
          (found) => {
            if (found !== null && !signal.aborted) {
              stop();
              resolve(found);
            }
          },
          (error: unknown) => {
            if (!(error instanceof SignInNotConnected) || signal.aborted) return;
            stop();
            reject(error);
          },
        )
        .finally(() => {
          busy = false;
        });
    };
    const poll = every(SIGN_IN_POLL_MS, look);
    const stop = () => {
      poll();
      window.removeEventListener("focus", look);
      signal.removeEventListener("abort", gaveUp);
    };
    const gaveUp = () => {
      stop();
      reject(new Error("Gave up waiting"));
    };
    window.addEventListener("focus", look);
    signal.addEventListener("abort", gaveUp);
    if (signal.aborted) gaveUp();
  });
}
