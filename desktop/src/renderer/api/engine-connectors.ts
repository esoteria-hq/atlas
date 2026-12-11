// Engine-backed Connectors API: connector list, sign-in (OAuth, device code, API key, own app,
// admin invite), connection updates/removal, account switching, mailbox lookup, and health alerts.
import { answerOf, type EngineClient } from "../../shared/engine-client";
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
import { heldOn, NO_AI } from "../../shared/no-ai";
import type {
  Connector,
  ConnectorsApi,
  ShelfMeta,
  ConnectorsRead,
  HowItConnects,
  KeyAnswer,
  KeyField,
  KeyInstead,
  OwnApp,
  PastedKeys,
  SignInCode,
  WhatItRead,
} from "./connectors";
import { csvSources } from "./csv-upload";
import { readAccount } from "./engine-account";
import { defineEngineApi, useEngineApi } from "./engine-api";
import type { HealthAlert, ModelHealthAlert } from "./health";
import { linkedInSources } from "./linkedin-upload";
import { every } from "../lib/timers";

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

/** A sign-in the provider sent back without connecting: the connector's tiles carry why. */
export class SignInNotConnected extends Error {}

const SHELVES: Record<EngineShelf, Omit<ShelfMeta, "id">> = {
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
    hint: "Pick your Google account, choose what Atlas may access, then press Continue.",
    ticks: true,
  },
  microsoft: {
    hint: "If your company's IT must approve Atlas first, Microsoft will say so.",
    ticks: true,
  },
  slack: {
    hint: "Pick the workspace at the top of Slack's page, then press Allow.",
    // Slack never sends the user back when they ask their admin instead, so Atlas says it first.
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
  // Close lets the user pick how much Atlas may do; its updates need the most.
  close: {
    hint: "Sign in to Close if it asks, then allow Atlas with the access it asks for, so it can update your records.",
    ticks: false,
  },
  folk: { hint: "Sign in to folk if it asks, then allow Atlas.", ticks: false },
  streak: { hint: "Sign in to Streak if it asks, then allow Atlas.", ticks: false },
  dayai: {
    hint: "Sign in to Day.ai if it asks, pick the workspace and assistant Atlas works as, then allow Atlas.",
    ticks: false,
  },
  affinity: { hint: "Sign in to Affinity if it asks, then allow Atlas.", ticks: false },
  hunter: { hint: "Sign in to Hunter if it asks, then allow Atlas.", ticks: false },
  prospeo: { hint: "Sign in to Prospeo if it asks, then allow Atlas.", ticks: false },
  rocketreach: { hint: "Sign in to RocketReach if it asks, then allow Atlas.", ticks: false },
  anymailfinder: {
    hint: "Sign in to Anymail Finder if it asks, pick your workspace, then allow Atlas.",
    ticks: false,
  },
  findymail: { hint: "Sign in to Findymail if it asks, then allow Atlas.", ticks: false },
  lusha: { hint: "Sign in to Lusha if it asks, then allow Atlas.", ticks: false },
  leadmagic: { hint: "Sign in to LeadMagic if it asks, then allow Atlas.", ticks: false },
  dropcontact: { hint: "Sign in to Dropcontact if it asks, then allow Atlas.", ticks: false },
  bouncer: {
    hint: "Sign in to Bouncer if it asks, pick your organization, then allow Atlas.",
    ticks: false,
  },
  theirstack: { hint: "Sign in to TheirStack if it asks, then allow Atlas.", ticks: false },
  storeleads: { hint: "Sign in to Store Leads if it asks, then allow Atlas.", ticks: false },
  explorium: { hint: "Sign in to Explorium if it asks, then allow Atlas.", ticks: false },
  monid: {
    hint: "Sign in to Monid if it asks, pick your workspace, then allow Atlas.",
    ticks: false,
  },
  treg: {
    hint: "Sign in to Treg if it asks, pick which team pays, then allow Atlas.",
    ticks: false,
  },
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
    beforehand:
      "If your company signs in to Navan through single sign-on, a Navan admin must first switch on MCP under Company, then Integrations.",
    ticks: false,
  },
  stripe: {
    hint: "Pick your Stripe account, then install Atlas's app. Atlas acts within what the app asks for.",
    beforehand:
      "Only a Stripe admin can install Atlas's Stripe App. If you aren't one, send your admin a link to sign in with, or ask them for a restricted key and paste it below instead.",
    ticks: false,
  },
  link: {
    hint: "Sign in to Link with your own wallet, then press Allow. Atlas asks you in Link before any purchase.",
    beforehand: "Link pays only for customers in the US and Canada.",
    ticks: false,
  },
  quickbooks: {
    hint: "Sign in to Intuit, pick your company, then press Connect.",
    beforehand:
      "Only a QuickBooks admin can connect Atlas. If you aren't one, send your admin a link to sign in with.",
    ticks: false,
  },
  xero: {
    hint: "Sign in to Xero, pick one organisation, then press Allow access.",
    beforehand:
      "Atlas connects one Xero organisation at a time. To connect another, press Connect again and pick it.",
    ticks: false,
  },
  ramp: {
    hint: "Sign in to Ramp with your own login, then press Allow. Atlas acts with your own Ramp permissions.",
    beforehand:
      "If Ramp says you can't connect, ask a Ramp admin to let you use Ramp MCP under Company, then Integrations.",
    ticks: false,
  },
  intercom: { hint: "Sign in to Intercom if it asks, then allow Atlas.", ticks: false },
  calendly: { hint: "Log in to Calendly if it asks, then allow Atlas.", ticks: false },
  fireflies: { hint: "Sign in to Fireflies if it asks, then allow Atlas.", ticks: false },
  dropbox: { hint: "Sign in to Dropbox if it asks, then allow Atlas.", ticks: false },
  gamma: {
    hint: "Sign in to Gamma if it asks, pick your workspace, then allow Atlas.",
    ticks: false,
  },
  canva: { hint: "Sign in to Canva if it asks, then allow Atlas.", ticks: false },
  miro: {
    hint: "Sign in to Miro if it asks, pick your team, then allow Atlas.",
    beforehand:
      "Miro connects one team at a time: picking another team here disconnects Miro's other apps from the first.",
    ticks: false,
  },
  // Atlassian takes sign-ins only from addresses the user's organization allows.
  atlassian: {
    hint: "Log in to Atlassian if it asks, pick your site, then press Accept.",
    beforehand:
      "If Atlassian says your organization admin must authorize Atlas, ask them to add Atlas under Rovo MCP server, Domain settings, then connect again.",
    ticks: false,
  },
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
  airtable: {
    hint: "Log in to Airtable if it asks, choose the bases Atlas may use, then grant access.",
    ticks: false,
  },
};

const isShelf = (id: string): id is EngineShelf => Object.hasOwn(SHELVES, id);

function keyProvider(c: ConnectorView): KeyProvider {
  if (c.connects_by === "sign_in") throw new Error(`${c.name} takes no key`);
  return c.id;
}

function signInProvider(c: ConnectorView): Provider {
  if (c.connects_by === "key") throw new Error(`${c.name} takes a key`);
  return c.id;
}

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
}): Omit<ConnectorsApi, "waysIn" | "addFromCsv" | "addLinkedInConnections"> {
  const list = async () => (await engine.request("connector.list", {})).connectors;
  const remove = async (id: string, read: WhatItRead) => {
    await engine.once("connection.remove", {
      connection_id: id,
      ...(read === "delete" ? { forget: true } : {}),
    });
  };
  const signIn = async (
    provider: Provider,
    signal: AbortSignal,
    answers?: Record<string, string>,
    as?: string,
    shown?: (code: SignInCode) => void,
    onUrl?: (url: string) => void,
  ): Promise<ConnectionView> => {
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
    } else {
      await (host ? openSignIn(url, { provider, host }) : openSignIn(url));
      onUrl?.(url);
    }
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
      const [listed, { sign_in_problem }, relay] = await Promise.all([
        engine.request("connector.list", {}),
        engine.request("connection.list", {}),
        signInRelay(),
      ]);
      return connectorsRead(listed, sign_in_problem, relay);
    },
    async signInTo(id, signal, answers, as, shown, onUrl) {
      const connector = owning(await list(), id);
      return account(await signIn(signInProvider(connector), signal, answers, as, shown, onUrl));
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
    async switchAccount(id, signal, read) {
      const connector = owning(await list(), id);
      const landed = await signIn(signInProvider(connector), signal);
      if (landed.id !== id) await remove(id, read);
      return account(landed);
    },
    disconnect: remove,
    mailAccount: async () => {
      const { mailbox } = await readAccount(engine);
      return mailbox ? { provider: mailbox.provider, account: mailbox.address } : null;
    },
    health: async () =>
      (await modelHealth(engine)) ?? healthOf(await list()) ?? (await browserHealth(engine)),
  };
}

export const connectorsApi = defineEngineApi<ConnectorsApi>("connectors", (engine) => ({
  ...engineConnectors({
    engine,
    openSignIn: (...page) => window.atlas.openSignIn(...page),
    signInRelay: () => window.atlas.signInRelay(),
  }),
  ...csvSources(engine),
  ...linkedInSources(engine),
}));

export function useConnectorsApi(): ConnectorsApi {
  return useEngineApi(connectorsApi);
}

function keyAnswer({ connection, refused, guesses, setup }: ConnectionAddKeyResult): KeyAnswer {
  if (!connection) return { refused: refused ?? "Atlas couldn't connect it." };
  return {
    connected: connection.id,
    account: account(connection),
    guesses,
    notice: connection.notice,
    ...(setup !== undefined ? { setup } : {}),
  };
}

async function modelHealth(engine: EngineClient): Promise<HealthAlert | null> {
  const { problem, allowance_used, fix, kind, resets_at } = await engine.request(
    "model.health",
    {},
  );
  if (!problem) return null;
  if (allowance_used || kind === "allowance_used")
    return {
      text: "Your free week's AI allowance is used up",
      detail: "Start a plan and Atlas carries on where it left off.",
      others: 0,
      kind: "model",
      action: "start_plan",
      modelKind: "allowance_used",
      resetsAt: null,
    };
  if (kind === "plan_limit") {
    const view = await engine.request("model_key.get", {}).catch(() => null);
    const title = planLimitTitle(view?.use ?? null, problem);
    const resetLine = resets_at ? `Resets ${formatResetTime(resets_at)}. ` : "";
    return {
      text: title,
      detail: `${resetLine}Background work is paused until then, or switch models in Settings › Models.`,
      others: 0,
      kind: "model",
      action: fix === "yours" ? "open_model" : null,
      modelKind: "plan_limit",
      resetsAt: resets_at ?? null,
    };
  }
  if (fix === "yours")
    return {
      ...(await heldOnYours(engine, problem)),
      others: 0,
      kind: "model",
      modelKind: kind ?? null,
      resetsAt: null,
    };
  return {
    text: "Atlas can't reach its AI model",
    detail: `${problem} Atlas holds its work meanwhile and carries on by itself once it's fixed.`,
    others: 0,
    kind: "model",
    action: null,
    modelKind: kind ?? "model_error",
    resetsAt: null,
  };
}

function planLimitTitle(use: string | null, problem: string): string {
  if (use === "chatgpt-subscription" || /chatgpt/i.test(problem))
    return "Your ChatGPT subscription hit its usage limit";
  if (use === "claude-subscription" || /claude/i.test(problem))
    return "Your Claude subscription hit its usage limit";
  return "Your AI model hit its usage limit";
}

function formatResetTime(resetsAtSeconds: number): string {
  const date = new Date(resetsAtSeconds * 1000);
  const now = new Date();
  const sameDay =
    date.getFullYear() === now.getFullYear() &&
    date.getMonth() === now.getMonth() &&
    date.getDate() === now.getDate();
  if (sameDay)
    return `at ${new Intl.DateTimeFormat("en-US", { hour: "numeric", minute: "2-digit" }).format(date)}`;
  return new Intl.DateTimeFormat("en-US", {
    weekday: "short",
    hour: "numeric",
    minute: "2-digit",
  }).format(date);
}

async function browserHealth(engine: EngineClient): Promise<HealthAlert | null> {
  const { why, fix, command } = await engine.request("browser.health", {});
  if (!why) return null;
  return {
    text: `Atlas can't browse here: ${why.replace(/\.$/, "")}`,
    detail: fix ?? "",
    others: 0,
    kind: "browser",
    ...(command != null ? { command } : {}),
  };
}

async function heldOnYours(
  engine: EngineClient,
  problem: string,
): Promise<Pick<ModelHealthAlert, "text" | "detail" | "action">> {
  const view = await engine.request("model_key.get", {}).catch(() => null);
  const on = view ? heldOn(view) : "key";
  const carriesOn = "Atlas holds its work meanwhile and carries on by itself once it can.";
  if (on === "no-ai")
    return { text: NO_AI.title, detail: `${NO_AI.choices} ${carriesOn}`, action: "open_model" };
  const [named, why] = problem.split(/: (.*)/s);
  if (on === "subscription" && why)
    return { text: named ?? problem, detail: `${why} ${carriesOn}`, action: "open_model" };
  return {
    text: "Atlas needs your AI key",
    detail: `${problem} Atlas holds its work meanwhile and carries on by itself once a key works.`,
    action: "open_model",
  };
}

/** The first connection that stopped working, with what the engine said of it and how many more
 * need the user; null when every connection works. */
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
 * only when it can connect; each connection is a tile of its own. */
export function connectorsRead(
  { connectors }: ConnectorListResult,
  problem: EngineSignInProblem | null = null,
  relayPort: number | null = null,
): ConnectorsRead {
  const shelves = Object.keys(SHELVES)
    .filter(isShelf)
    .map((id) => ({ id, ...SHELVES[id] }));
  const mailboxes = connectors
    .filter((c) => MAIL.has(c.id))
    .flatMap((c) => c.connections.filter((connection) => connection.state === "connected"));
  return {
    shelves,
    connectors: connectors.flatMap((c): Connector[] => {
      const signInProblem =
        problem?.provider === c.id ? { text: problem.text, adminLink: problem.admin_link } : null;
      const tile = {
        name: c.name,
        monogram: c.name.slice(0, 2).toUpperCase(),
        shelf: c.shelf,
        what: c.what,
        reads: c.reads,
        connect: howItConnects(c, relayPort),
        copy: {
          why: c.why ?? null,
          mayDraft: c.may_draft,
        },
        issue: { signInProblem },
      };
      const offered = c.offered || (c.connects_by !== "key" && !!c.own_app);
      if (!c.connections.length) return offered ? [{ ...tile, id: c.id, status: "off" }] : [];
      return c.connections.map((connection) => ({
        ...tile,
        id: connection.id,
        status: connection.state === "connected" ? "on" : "need",
        identity: {
          connector: c.id,
          account: account(connection),
          connectedBy: connection.connected_by,
          workspace: place(connection),
          member:
            connection.workspace || connection.crm_account
              ? [connection.name, connection.address].filter(Boolean).join(" · ")
              : null,
        },
        access: {
          products:
            c.connects_by === "sign_in" && SIGN_INS[c.id].ticks ? connection.products : null,
          answers: connection.settings,
          spine: mailboxes.length === 1 && mailboxes[0]?.id === connection.id,
        },
        issue: {
          signInProblem,
          note: connection.state === "connected" ? connection.notice : "needs reconnecting",
          problem: connection.problem,
          signOut: signOutOf(connection),
          blockedProducts: connection.blocked_products?.length ? connection.blocked_products : null,
        },
      }));
    }),
  };
}

function howItConnects(c: ConnectorView, relayPort: number | null): HowItConnects {
  if (c.connects_by === "key") return { kind: "key", ...pastedKeys(c) };
  const ownApp = c.own_app ? ownAppOf(c.own_app, relayPort) : null;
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
  return {
    kind: "signIn",
    provider: c.name,
    hint,
    ...(beforehand !== undefined ? { beforehand } : {}),
    fields,
    orKey,
    adminInvite,
    ownApp,
  };
}

const OWN_APP_SIGN_INS: Partial<Record<Provider, { hint: string }>> = {
  google: {
    hint: "Google may warn that it hasn't verified your app: choose Advanced, then go to your app.",
  },
};

function ownAppOf(view: OwnAppView | OwnAppTokenView, relayPort: number | null): OwnApp {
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
    returnAddress: relayedOwnAppReturn(view.return_address, relayPort),
    scopes: view.scopes,
    optionalScopes: view.optional_scopes,
    clientId: view.client_id,
    builtIn: view.built_in,
  };
}

function relayedOwnAppReturn(address: string, relayPort: number | null): string {
  if (relayPort === null || !URL.canParse(address)) return address;
  const parsed = new URL(address);
  if (parsed.protocol !== "http:" || parsed.pathname !== "/oauth/callback") return address;
  if (
    parsed.hostname === "localhost" ||
    parsed.hostname === "127.0.0.1" ||
    parsed.hostname === "[::1]"
  )
    return address;
  return `http://localhost:${relayPort}/oauth/callback`;
}

function settingField(setting: ConnectorSetting): KeyField {
  const { id, label, help, default: value } = setting;
  const words = { id, label, help, value };
  return setting.kind === "choice"
    ? { ...words, kind: "choice", choices: setting.choices }
    : {
        ...words,
        kind: "text",
        ...(setting.secret !== undefined ? { secret: setting.secret } : {}),
      };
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

function account(connection: ConnectionView | null): string | null {
  if (!connection) return null;
  if (connection.workspace)
    return `${connection.address || connection.name} in ${connection.workspace.name}`;
  if (connection.crm_account) return `${connection.address} in ${connection.crm_account.name}`;
  return connection.address || connection.name;
}

function place(connection: ConnectionView): string | null {
  const { workspace, crm_account: crm } = connection;
  if (workspace) return [workspace.name, workspace.address].filter(Boolean).join(", ");
  return crm ? crm.name : null;
}

function owning(connectors: ConnectorView[], id: string): ConnectorView {
  const found = connectors.find(
    (c) => c.id === id || c.connections.some((connection) => connection.id === id),
  );
  if (!found) throw new Error(`Atlas doesn't list ${id} any more`);
  return found;
}

const signOutOf = (c: ConnectionView) =>
  c.sign_out_reason ? { reason: c.sign_out_reason, helpUrl: c.sign_out_help_url ?? null } : null;
const same = (a: ConnectionView, b: ConnectionView) => JSON.stringify(a) === JSON.stringify(b);

const MAIL: ReadonlySet<string> = new Set(["google", "microsoft"]);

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
