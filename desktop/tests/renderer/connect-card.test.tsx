// The Connect card in a chat
// (docs/adr/2026-10-22-a-connect-card-is-a-row-under-the-answer.md): one row under Atlas's answer,
// the app's mark and name, Connect (the app's sign-in, started from the chat; an app
// that asks something first opens its own steps on Connectors) and a quiet Not now; never "Stuck",
// with no Grow/Save/Answer line. It arrives live by `connect.card`, a reopened chat reads it from
// `connect_card.list`, and settled it says which account answered it, or that the app isn't
// connected, with no keys.
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import {
  RPC_ERROR_CODES,
  type ConnectCard,
  type KeyProvider,
  type McpConnectionView,
  type McpPresetView,
} from "../../src/contract/generated";
import { FakeAccount } from "./fake-bridge";
import { LINEAR } from "./fake-catalogue";
import { DEVICE_CODE } from "./fake-connections-engine";
import { FakeEngine } from "./fake-engine";
import { ANY_STEP } from "./fake-run";
import { agreeToGoogle } from "./google-notice";
import { openMainWindow } from "./open-main-window";
import { engineDoes, messageBox, openFromRail, openSessionPage } from "./open-session";

const WHY = "I need HubSpot to read Acme's deal history.";
const HEADING = "Connect HubSpot";

const asked = (sessionId: string): Omit<ConnectCard, "state" | "asked_at"> => ({
  id: "connect-1",
  session_id: sessionId,
  tool_call_id: "call-1",
  connector: "hubspot",
  name: "HubSpot",
  why: WHY,
  category: "answer",
  category_reason: "",
});

async function askedToConnect(engine: FakeEngine) {
  const opened = await openSessionPage(engine);
  await opened.user.type(opened.messageBox(), "How did Acme's deals go?{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => {
    engine.title(run.sessionId, "Acme deals");
    run.toolStart("call-1", "ask_to_connect", { connector: "hubspot", why: WHY });
    run.toolComplete("call-1", "ask_to_connect", true, "Asked the rep to connect HubSpot.");
    engine.fixes.askToConnect(asked(run.sessionId));
    run.complete("I need HubSpot for that.");
  });
  const card = within(await screen.findByRole("region", { name: HEADING }));
  return { ...opened, run, card };
}

it("arrives live as a row under Atlas's answer: the app, what it is, and Connect alone", async () => {
  const engine = new FakeEngine();
  engine.providers.push("hubspot");
  const { card } = await askedToConnect(engine);

  const row = screen.getByRole("region", { name: HEADING });
  const reply = row.closest<HTMLElement>("article[data-role='atlas']");
  if (!reply) throw new Error("The row isn't in Atlas's reply.");
  const answer = within(reply).getByText("I need HubSpot for that.");
  expect(answer.compareDocumentPosition(row) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(card.getByRole("heading", { name: "HubSpot" })).toBeVisible();
  expect(
    await card.findByText("CRM · your contacts, companies, deals and their activity"),
  ).toBeVisible();
  expect(card.queryByText(WHY)).toBeNull();
  expect(card.getAllByRole("button").map((key) => key.textContent)).toEqual(["Connect"]);
  expect(card.getByRole("button", { name: "Connect" })).toBeEnabled();
  expect(card.queryByText(/^From /)).toBeNull();
  expect(card.queryByText("HubSpot · Connect")).toBeNull();
  expect(card.queryByText(/\d:\d\d/)).toBeNull();
});

it("a server the user named by its address opens Add custom MCP filled in, from the chat", async () => {
  const engine = new FakeEngine();
  const opened = await openSessionPage(engine);
  await opened.user.type(opened.messageBox(), "Connect our runbooks MCP server{Enter}");
  const run = await engine.nextRun();
  const url = "https://mcp.runbooks.example.com/mcp";
  await engineDoes(() => {
    run.toolStart("call-1", "ask_to_connect", { server_url: url, why: WHY });
    run.toolComplete("call-1", "ask_to_connect", true, "Asked the user to connect it.");
    engine.fixes.askToConnect({
      ...asked(run.sessionId),
      connector: "custom_mcp",
      name: "mcp.runbooks.example.com",
      server_url: url,
    });
    run.complete("Connect it and I'll read the runbooks.");
  });
  const card = within(
    await screen.findByRole("region", { name: "Connect mcp.runbooks.example.com" }),
  );

  await opened.user.click(card.getByRole("button", { name: "Connect" }));

  const drawer = within(await screen.findByRole("dialog", { name: "Add custom MCP" }));
  expect(drawer.getByRole("textbox", { name: "Server URL" })).toHaveValue(url);
  expect(drawer.getByRole("textbox", { name: "Connection name" })).toHaveValue(
    "mcp.runbooks.example.com",
  );
});

const lostCustom = (id: string, name: string, url: string): McpConnectionView => ({
  id,
  name,
  url,
  auth: "anonymous",
  state: "needs_reconnect",
  problem: "The server stopped accepting Atlas's sign-in.",
  generation: 1,
  revision: 1,
  checked_at: 0,
  tools: [],
});

async function askedForServer(
  engine: FakeEngine,
  lost: McpConnectionView,
  named = true,
  reconnect = false,
) {
  const opened = await openSessionPage(engine);
  await opened.user.type(opened.messageBox(), "Update the Acme account{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => {
    engine.fixes.askToConnect({
      ...asked(run.sessionId),
      connector: "custom_mcp",
      name: lost.name,
      why: "to carry out this action",
      server_url: lost.url,
      connection_id: named ? lost.id : null,
      reconnect: reconnect || named,
    });
    run.complete(`${lost.name} stopped letting me in.`);
  });
  const region = named || reconnect ? `Sign in again to ${lost.name}` : `Connect ${lost.name}`;
  const card = within(await screen.findByRole("region", { name: region }));
  return { ...opened, card };
}

it("a lost custom connection's card shows Needs sign-in and opens that connection's Reconnect inline in chat", async () => {
  const engine = new FakeEngine();
  const url = "https://tools.example/mcp";
  const crm = lostCustom("conn-crm", "Company CRM", url);
  const sales = lostCustom("conn-sales", "Sales CRM", url);
  engine.handlers["mcp.list"] = (_, { answer }) => answer({ connections: [crm, sales] });
  const { user, card } = await askedForServer(engine, sales);

  expect(card.getByText("Needs sign-in")).toBeVisible();
  expect(card.getByText("The server stopped accepting Atlas's sign-in.")).toBeVisible();
  await user.click(card.getByRole("button", { name: "Sign in again" }));

  const drawer = within(await screen.findByRole("dialog", { name: "Reconnect custom MCP" }));
  expect(drawer.getByRole("textbox", { name: "Connection name" })).toHaveValue("Sales CRM");
  expect(screen.queryByRole("heading", { name: "Connectors" })).toBeNull();
});

it("a lost Company CRM card shows Sign in again to Company CRM and opens Reconnect custom MCP inline in chat", async () => {
  const engine = new FakeEngine();
  const crm = lostCustom("conn-crm", "Company CRM", "https://crm.example/mcp");
  const waiting: (() => void)[] = [];
  engine.handlers["mcp.list"] = (_, { answer }) =>
    void waiting.push(() => answer({ connections: [crm] }));
  const { user, card } = await askedForServer(engine, crm, true, true);

  expect(card.getByText("Needs sign-in")).toBeVisible();
  const signInAgain = card.getByRole("button", { name: "Sign in again" });
  expect(signInAgain).toBeDisabled();

  await engineDoes(() => waiting.splice(0).forEach((answer) => answer()));
  await waitFor(() => expect(signInAgain).toBeEnabled());
  await user.click(signInAgain);

  const drawer = within(await screen.findByRole("dialog", { name: "Reconnect custom MCP" }));
  expect(drawer.getByRole("textbox", { name: "Connection name" })).toHaveValue("Company CRM");
  expect(screen.queryByRole("heading", { name: "Connectors" })).toBeNull();
});

it("a server's card waits for the custom connections before Connect, never adding a second", async () => {
  const engine = new FakeEngine();
  const crm = lostCustom("conn-crm", "Company CRM", "https://crm.example/mcp");
  const waiting: (() => void)[] = [];
  engine.handlers["mcp.list"] = (_, { answer }) =>
    void waiting.push(() => answer({ connections: [crm] }));
  const { user, card } = await askedForServer(engine, crm, false);
  const connect = card.getByRole("button", { name: "Connect" });
  expect(connect).toBeDisabled();

  await engineDoes(() => waiting.splice(0).forEach((answer) => answer()));
  await waitFor(() => expect(connect).toBeEnabled());
  await user.click(connect);

  const drawer = within(await screen.findByRole("dialog", { name: "Reconnect custom MCP" }));
  expect(drawer.getByRole("textbox", { name: "Connection name" })).toHaveValue("Company CRM");
  expect(screen.queryByRole("dialog", { name: /Add custom MCP/ })).toBeNull();
  expect(screen.queryByRole("heading", { name: "Connectors" })).toBeNull();
});

it("is an offer, never a stuck card, and carries no Grow/Save/Answer line", async () => {
  const { card } = await askedToConnect(new FakeEngine());

  expect(card.queryByText("Stuck")).toBeNull();
  expect(card.queryByText("Answer")).toBeNull();
  expect(card.queryByText(/\$/)).toBeNull();
});

it("Connect starts HubSpot's sign-in from the chat; once connected Atlas carries on and the card asks no more", async () => {
  const engine = new FakeEngine();
  engine.providers.push("hubspot");
  const { user, card } = await askedToConnect(engine);

  await user.click(card.getByRole("button", { name: "Connect" }));
  await waitFor(() =>
    expect(
      engine.requests.some(
        (request) =>
          request.method === "connection.start" &&
          (request.params as { provider?: string }).provider === "hubspot",
      ),
    ).toBe(true),
  );
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(screen.queryByRole("heading", { name: "Connectors" })).toBeNull();
  const waiting = within(await screen.findByRole("region", { name: "Waiting for HubSpot" }));
  expect(waiting.getByText(/Sign in to HubSpot in your browser/)).toBeVisible();
  expect(waiting.getAllByRole("button").map((key) => key.textContent)).toEqual([
    "Reopen",
    "Copy link",
  ]);

  await user.click(waiting.getByRole("button", { name: "Reopen" }));
  await waitFor(() =>
    expect(engine.requests.filter((request) => request.method === "connection.start")).toHaveLength(
      2,
    ),
  );
  expect(screen.getByRole("region", { name: "Waiting for HubSpot" })).toBeVisible();

  await engineDoes(() => {
    engine.connectApp("hubspot", "rep@acme.com", "Acme HubSpot");
    engine.fixes.recover();
  });

  const run = await engine.nextRun();
  expect(run.prompt).toBe("I connected HubSpot: carry on.");
  const settled = within(await screen.findByRole("region", { name: "HubSpot connected" }));
  expect(settled.getByText("rep@acme.com")).toBeVisible();
  expect(settled.queryByRole("button", { name: "Connect" })).toBeNull();
  expect(settled.queryByText(/Atlas carries on/)).toBeNull();
  expect(settled.queryByRole("button")).toBeNull();
});

it("Connect for Google says Google's notice first, and only its Agree starts the sign-in", async () => {
  const engine = new FakeEngine();
  const opened = await openSessionPage(engine);
  await opened.user.type(opened.messageBox(), "What's on my calendar?{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => {
    run.toolStart("call-1", "ask_to_connect", { connector: "google", why: "For your calendar." });
    run.toolComplete("call-1", "ask_to_connect", true, "Asked the user to connect Google.");
    engine.fixes.askToConnect({
      ...asked(run.sessionId),
      connector: "google",
      name: "Google",
      why: "For your calendar.",
    });
    run.complete("I need Google for that.");
  });
  const card = within(await screen.findByRole("region", { name: "Connect Google" }));
  const starts = () => engine.requests.filter((request) => request.method === "connection.start");

  await opened.user.click(card.getByRole("button", { name: "Connect" }));
  const notice = screen.getByRole("dialog", { name: "Connect Google" });
  expect(notice).toHaveTextContent("here's what Atlas does with your Google data.");
  expect(starts()).toEqual([]);
  await agreeToGoogle(opened.user, notice);

  await waitFor(() => expect(starts()).toHaveLength(1));
  const waiting = within(await screen.findByRole("region", { name: "Waiting for Google" }));
  await opened.user.click(waiting.getByRole("button", { name: "Reopen" }));
  await waitFor(() => expect(starts()).toHaveLength(2));
  expect(screen.queryByRole("dialog")).toBeNull();
});

it("a card the engine settled as not now reads HubSpot not connected, with no keys", async () => {
  const engine = new FakeEngine();
  engine.fixes.connectCards = [{ ...asked("acme"), state: "not_now", asked_at: 1_800_000_000 }];
  engine.seed("acme", [
    ["rep", "How did Acme's deals go?"],
    [
      "atlas",
      "I need HubSpot for that.",
      [
        {
          kind: "tool",
          tool_call_id: "call-1",
          name: "ask_to_connect",
          arguments: {},
          ...ANY_STEP,
          ok: true,
          summary: "Asked.",
        },
        { kind: "text", text: "I need HubSpot for that." },
      ],
    ],
  ]);
  const { user } = await openSessionPage(engine);

  await user.click(await screen.findByRole("button", { name: "How did Acme's deals go?" }));

  const putOff = within(await screen.findByRole("region", { name: "HubSpot not connected" }));
  expect(putOff.queryByRole("button")).toBeNull();
});

it("a reopened chat reads its Connect cards, each under its answer, as they stand", async () => {
  const engine = new FakeEngine();
  engine.fixes.connectCards = [
    {
      ...asked("acme"),
      state: "connected",
      asked_at: 1_800_000_000,
      connected_account: "rep@acme.com",
      connected_workspace: "acme.com",
    },
  ];
  engine.seed("acme", [
    ["rep", "How did Acme's deals go?"],
    [
      "atlas",
      "I need HubSpot for that.",
      [
        {
          kind: "tool",
          tool_call_id: "call-1",
          name: "ask_to_connect",
          arguments: {},
          ...ANY_STEP,
          ok: true,
          summary: "Asked.",
        },
        { kind: "text", text: "I need HubSpot for that." },
      ],
    ],
  ]);
  const { user } = await openSessionPage(engine);

  await user.click(await screen.findByRole("button", { name: "How did Acme's deals go?" }));

  const card = within(await screen.findByRole("region", { name: "HubSpot connected" }));
  expect(card.getByText("rep@acme.com · acme.com")).toBeVisible();
  expect(card.queryByRole("button")).toBeNull();
  expect(card.queryByText("Stuck")).toBeNull();
});

it("a card for another account adds it: Manage opens on Add another account, and only that one carries on", async () => {
  const engine = new FakeEngine();
  engine.providers.push("hubspot");
  engine.connectApp("hubspot", "maya@acme.com", "Maya");
  const opened = await openSessionPage(engine);
  await opened.user.type(opened.messageBox(), "How did Acme's deals go?{Enter}");
  const run = await engine.nextRun();
  await engineDoes(() => {
    engine.title(run.sessionId, "Acme deals");
    run.toolStart("call-1", "ask_to_connect", { connector: "hubspot", why: WHY });
    run.toolComplete("call-1", "ask_to_connect", true, "Asked the user to connect HubSpot.");
    engine.fixes.askToConnect({ ...asked(run.sessionId), target_account: "jordan@acme.com" });
    run.complete("Acme's deals are Jordan's, so Maya's HubSpot can't see them.");
  });
  const card = within(
    await screen.findByRole("region", { name: "Connect HubSpot · jordan@acme.com" }),
  );

  await opened.user.click(card.getByRole("button", { name: "Add account" }));
  const drawer = await screen.findByRole("dialog", { name: /HubSpot/ });
  expect(within(drawer).getByText(/Sign in with another HubSpot account/)).toBeVisible();

  await engineDoes(() => {
    engine.connectApp("hubspot", "maya@acme.com", "Maya");
    engine.fixes.recover();
  });
  await opened.user.keyboard("{Escape}");
  await openFromRail("Acme deals");
  const missed = within(await screen.findByRole("region", { name: "Connected maya@acme.com" }));
  expect(missed.getByText("That isn't jordan@acme.com. Add the account that is.")).toBeVisible();
  expect(missed.getByRole("button", { name: "Add account" })).toBeEnabled();
  expect(engine.fixes.connectCards[0]?.state).toBe("waiting");

  await engineDoes(() => {
    engine.connectApp("hubspot", "jordan@acme.com", "Jordan");
    engine.fixes.recover();
  });
  expect((await engine.nextRun()).prompt).toBe("I connected HubSpot as jordan@acme.com: carry on.");
  const settled = within(await screen.findByRole("region", { name: "HubSpot connected" }));
  expect(settled.getByText("jordan@acme.com")).toBeVisible();
});

it("a Connect card answered while the engine restarted reads as answered once it is back", async () => {
  const engine = new FakeEngine();
  await askedToConnect(engine);

  await engineDoes(() => {
    const card = engine.fixes.connectCards[0];
    if (!card) throw new Error("The card was not asked.");
    card.state = "not_now";
    engine.restart();
  });

  expect(await screen.findByRole("region", { name: "HubSpot not connected" })).toBeVisible();
  expect(screen.queryByRole("region", { name: HEADING })).toBeNull();
});

async function askConnector(
  engine: FakeEngine,
  card: { connector: string; name: string; why?: string } & Partial<ConnectCard>,
  options?: { account?: FakeAccount; linksOpen?: (url: string) => void },
) {
  const { connector, name, why, ...rest } = card;
  const opened = options
    ? await openMainWindow({
        engine,
        bridge: {
          ...(options.account ? { account: options.account.bridge } : {}),
          ...(options.linksOpen
            ? { links: { open: options.linksOpen, openDriveFile: () => undefined } }
            : {}),
        },
      })
    : await openSessionPage(engine);
  await opened.user.type(messageBox(), `Connect ${name}{Enter}`);
  const run = await engine.nextRun();
  await engineDoes(() => {
    run.toolStart("call-1", "ask_to_connect", {
      connector,
      why: why ?? WHY,
    });
    run.toolComplete("call-1", "ask_to_connect", true, `Asked to connect ${name}.`);
    engine.fixes.askToConnect({
      ...asked(run.sessionId),
      connector,
      name,
      why: why ?? WHY,
      ...rest,
    });
    run.complete(`I need ${name} for that.`);
  });
  const regionName = rest.key_help
    ? `${name} API key`
    : rest.reconnect || rest.connection_id
      ? `Sign in again to ${name}`
      : `Connect ${name}`;
  const region = await screen.findByRole("region", { name: regionName });
  return { ...opened, run, region, card: within(region) };
}

it("a needs_reconnect card matches its connection tile, shows its subtitle, and signs in inline", async () => {
  const engine = new FakeEngine();
  engine.connectorEntries.push(LINEAR);
  engine.providers.push("linear");
  const lost = engine.connectApp("linear", "maya@acme.com", "Maya");
  engine.lose(lost.id, "Linear stopped accepting Atlas's sign-in.");
  const { user, card } = await askConnector(engine, { connector: "linear", name: "Linear" });

  expect(await card.findByText("Code · your issues and projects when asked")).toBeVisible();
  await user.click(card.getByRole("button", { name: "Connect" }));

  await waitFor(() =>
    expect(
      engine.requests.some(
        (request) =>
          request.method === "connection.start" &&
          (request.params as { provider?: string }).provider === "linear",
      ),
    ).toBe(true),
  );
  expect(screen.queryByRole("heading", { name: "Connectors" })).toBeNull();
  expect(await screen.findByRole("region", { name: "Waiting for Linear" })).toBeVisible();
});

it("a needs_reconnect mail card omits loginHint when reconnecting inline", async () => {
  const engine = new FakeEngine();
  const lost = engine.connectMicrosoft("dana@northwind.io");
  engine.lose(lost.id, "Microsoft stopped accepting Atlas's sign-in.");
  const account = new FakeAccount({
    email: "dana@northwind.io",
    signed_in_with: "microsoft",
    devices: [],
    shared_key: false,
    mac_app: null,
  });
  const { user, card } = await askConnector(
    engine,
    { connector: "microsoft", name: "Microsoft 365" },
    { account },
  );

  await user.click(card.getByRole("button", { name: "Connect" }));

  await waitFor(() =>
    expect(
      engine.requests.some(
        (request) =>
          request.method === "connection.start" &&
          (request.params as { provider?: string }).provider === "microsoft",
      ),
    ).toBe(true),
  );
  expect(engine.loginHints).toEqual([]);
  expect(await screen.findByRole("region", { name: "Waiting for Microsoft 365" })).toBeVisible();
});

it("Connect for GitHub Device Flow shows the code inline in chat instead of a toast", async () => {
  const engine = new FakeEngine();
  engine.offerGitHubByCode();
  const linksOpen = vi.fn();
  const { user, card } = await askConnector(
    engine,
    { connector: "github", name: "GitHub" },
    { linksOpen },
  );

  await user.click(card.getByRole("button", { name: "Connect" }));

  const waiting = within(await screen.findByRole("region", { name: "Waiting for GitHub" }));
  expect(waiting.getByText("Type the code below on GitHub.")).toBeVisible();
  expect(waiting.queryByRole("button", { name: "Reopen" })).toBeNull();
  expect(await screen.findByLabelText("Code for GitHub")).toHaveTextContent(DEVICE_CODE);
  expect(screen.getByRole("button", { name: "Copy code" })).toBeVisible();
  await user.click(screen.getByRole("button", { name: "Open GitHub" }));
  expect(linksOpen).toHaveBeenCalledWith("https://github.com/login/device");
  expect(screen.queryByRole("heading", { name: "Connectors" })).toBeNull();
});

it("an OAuth refusal renders SignInProblemNote inline with any IT admin link", async () => {
  const engine = new FakeEngine();
  const { user, card } = await askConnector(engine, {
    connector: "microsoft",
    name: "Microsoft 365",
  });

  await user.click(card.getByRole("button", { name: "Connect" }));
  await screen.findByRole("region", { name: "Waiting for Microsoft 365" });

  engine.signInProblem = {
    provider: "microsoft",
    text: "Not connected: your company's IT must approve Atlas first.",
    admin_link: "https://login.microsoftonline.com/adminconsent?client_id=atlas",
  };
  await act(async () => {
    fireEvent.focus(window);
  });

  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent("Not connected: your company's IT must approve Atlas first.");
  expect(within(alert).getByLabelText("Link for your IT admin")).toHaveTextContent(
    "https://login.microsoftonline.com/adminconsent?client_id=atlas",
  );
});

it("a sign_in connector needing an unsaved own app opens Connectors instead of calling connection.start", async () => {
  const engine = new FakeEngine();
  engine.offerOwnApp("google", null, false);
  const { user, card } = await askConnector(engine, { connector: "google", name: "Google" });

  await user.click(card.getByRole("button", { name: "Connect" }));

  const drawer = await screen.findByRole("dialog", { name: "Connect Google" });
  expect(await within(drawer).findByText(/Create client/)).toBeVisible();
  expect(engine.requests.filter((request) => request.method === "connection.start")).toEqual([]);
});

it("when a sign_in_or_key connector refuses to start OAuth, the card switches to an inline KeyCard", async () => {
  const engine = new FakeEngine();
  engine.connectorEntries.push(LINEAR);
  engine.providers.push("linear");
  engine.startRefusal =
    "Linear's sign-in only returns to ports 8700-8709. Paste a Linear personal API key instead.";
  engine.appKey("linear", "lin_api_acme", "maya@acme.com");
  engine.handlers["connect_card.save_key"] = ({ card_id, key }, { socket, answer, refuse }) => {
    const found = engine.fixes.connectCards.find((each) => each.id === card_id);
    if (!found || found.state !== "waiting")
      return refuse({
        code: RPC_ERROR_CODES.INVALID_PARAMS,
        message: "This Connect card no longer waits.",
      });
    engine.handlers["connection.add_key"](
      { connector: found.connector as KeyProvider, key, settings: {} },
      {
        socket,
        refuse,
        answer: ({ refused }) => {
          if (!refused) engine.fixes.recover();
          answer({ card: structuredClone(found), refused });
        },
      },
    );
  };
  const { user, card } = await askConnector(engine, { connector: "linear", name: "Linear" });

  await user.click(card.getByRole("button", { name: "Connect" }));

  const keyCard = within(await screen.findByRole("region", { name: "Linear API key" }));
  expect(keyCard.getByText(engine.startRefusal)).toBeVisible();
  await user.type(keyCard.getByLabelText("Linear API key"), "lin_api_acme");
  await user.click(keyCard.getByRole("button", { name: "Save" }));

  await waitFor(() =>
    expect(
      engine.requests.find((request) => request.method === "connect_card.save_key")?.params,
    ).toEqual({ card_id: "connect-1", key: "lin_api_acme" }),
  );
  expect((await engine.nextRun()).prompt).toBe("I connected Linear: carry on.");
  const settled = within(await screen.findByRole("region", { name: "Linear API key" }));
  expect(await settled.findByText("Saved")).toBeVisible();
});

it("disables Connect while connector.list is pending, then signs in inline once loaded", async () => {
  const engine = new FakeEngine();
  engine.providers.push("hubspot");
  const waiting: (() => void)[] = [];
  const baseList = engine.handlers["connector.list"];
  engine.handlers["connector.list"] = (params, exchange) =>
    void waiting.push(() => baseList(params, exchange));

  const { user, card } = await askedToConnect(engine);
  const connect = card.getByRole("button", { name: "Connect" });
  expect(connect).toBeDisabled();

  await engineDoes(() => waiting.splice(0).forEach((answer) => answer()));
  await waitFor(() => expect(connect).toBeEnabled());
  await user.click(connect);

  expect(await screen.findByRole("region", { name: "Waiting for HubSpot" })).toBeVisible();
  expect(screen.queryByRole("heading", { name: "Connectors" })).toBeNull();
});

it("offers Copy link while waiting, nudges after 10 minutes without cancelling, and Try again starts a fresh link", async () => {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"], shouldAdvanceTime: true });
  try {
    const engine = new FakeEngine();
    engine.providers.push("hubspot");
    const { user, card } = await askedToConnect(engine);

    await user.click(card.getByRole("button", { name: "Connect" }));
    const waiting = within(await screen.findByRole("region", { name: "Waiting for HubSpot" }));
    const copy = await waiting.findByRole("button", { name: "Copy link" });
    await user.click(copy);
    expect(await navigator.clipboard.readText()).toBe(
      "https://app.hubspot.com/oauth/authorize?state=1",
    );
    expect(waiting.queryByText(/Still signing in\?/)).toBeNull();
    expect(waiting.queryByRole("button", { name: "Try again" })).toBeNull();

    act(() => {
      vi.advanceTimersByTime(10 * 60_000);
    });
    expect(waiting.getByText(/Still signing in\?/)).toBeVisible();
    const tryAgain = waiting.getByRole("button", { name: "Try again" });
    expect(tryAgain).toBeVisible();

    await user.click(tryAgain);
    await waitFor(() =>
      expect(
        engine.requests.filter((request) => request.method === "connection.start"),
      ).toHaveLength(2),
    );
    expect(waiting.queryByText(/Still signing in\?/)).toBeNull();

    act(() => {
      vi.advanceTimersByTime(15 * 60_000);
    });
    expect(waiting.getByText(/Still signing in\?/)).toBeVisible();
    await engineDoes(() => {
      engine.connectApp("hubspot", "user@acme.com", "Acme HubSpot");
      engine.fixes.recover();
    });
    expect(await screen.findByRole("region", { name: "HubSpot connected" })).toBeVisible();
  } finally {
    vi.useRealTimers();
  }
});

it("a Hosted MCP preset card shows category and about, and opens Connect <Preset> inline in chat", async () => {
  const engine = new FakeEngine();
  const vercel: McpPresetView = {
    id: "vercel",
    service_id: "vercel",
    name: "Vercel",
    url: "https://mcp.vercel.com",
    auth: "oauth",
    category: "engineering",
    business: "engineering",
    about: "Inspect and manage web projects and deployments.",
    advertised_scopes: [],
    offered: true,
    problem: null,
    checks_meeting_notes: false,
  };
  engine.handlers["mcp.catalog"] = (_, { answer }) => answer({ presets: [vercel] });
  const { user, region, card } = await askConnector(engine, {
    connector: "custom_mcp",
    name: "Vercel",
    why: "check deploys",
    server_url: vercel.url,
  });

  expect(region).toHaveClass("bg-paper-2", "border", "border-hair", "rounded-[14px]");
  expect(card.getByRole("heading", { name: "Vercel" })).toBeVisible();
  expect(
    await card.findByText("Engineering · Inspect and manage web projects and deployments."),
  ).toBeVisible();
  expect(card.queryByText("Needs sign-in")).toBeNull();
  const connect = card.getByRole("button", { name: "Connect" });
  expect(connect).toHaveAttribute("data-variant", "primary");

  await user.click(connect);

  const drawer = within(await screen.findByRole("dialog", { name: "Connect Vercel" }));
  expect(drawer.getByText("Inspect and manage web projects and deployments.")).toBeVisible();
  expect(screen.queryByRole("heading", { name: "Connectors" })).toBeNull();
});

it("a native reconnect card shows Needs sign-in, Sign in again Ink button, Waiting, and settles to Connected", async () => {
  const engine = new FakeEngine();
  engine.connectorEntries.push(LINEAR);
  engine.providers.push("linear");
  const lost = engine.connectApp("linear", "maya@acme.com", "Maya");
  engine.lose(lost.id, "Linear stopped accepting Atlas's sign-in.");
  const { user, card } = await askConnector(engine, {
    connector: "linear",
    name: "Linear",
    why: "to read issues",
    reconnect: true,
  });

  expect(card.getByRole("heading", { name: "Linear" })).toBeVisible();
  expect(card.getByText("Needs sign-in").closest("[data-card-state]")).toHaveAttribute(
    "data-card-state",
    "failure",
  );
  expect(await card.findByText("Linear stopped accepting Atlas's sign-in.")).toBeVisible();
  const signInAgain = card.getByRole("button", { name: "Sign in again" });
  expect(signInAgain).toHaveAttribute("data-variant", "primary");

  await user.click(signInAgain);
  await waitFor(() =>
    expect(
      engine.requests.some(
        (request) =>
          request.method === "connection.start" &&
          (request.params as { provider?: string }).provider === "linear",
      ),
    ).toBe(true),
  );
  expect(screen.queryByRole("heading", { name: "Connectors" })).toBeNull();
  const waiting = within(await screen.findByRole("region", { name: "Waiting for Linear" }));
  expect(waiting.getByText("Waiting").closest("[data-card-state]")).toHaveAttribute(
    "data-card-state",
    "working",
  );
  expect(waiting.queryByText("Needs sign-in")).toBeNull();

  await engineDoes(() => {
    engine.connectApp("linear", "maya@acme.com", "Maya");
    engine.fixes.recover();
  });

  expect((await engine.nextRun()).prompt).toBe("I connected Linear: carry on.");
  const settled = within(await screen.findByRole("region", { name: "Linear connected" }));
  expect(settled.getByText("Connected").closest("[data-card-state]")).toHaveAttribute(
    "data-card-state",
    "success",
  );
});

it("a reconnect KeyCard shows Needs sign-in and a fresh API key placeholder", async () => {
  const { card } = await askConnector(new FakeEngine(), {
    connector: "instantly",
    name: "Instantly",
    why: "to read campaign replies",
    reconnect: true,
    key_help: {
      words: "In Instantly, open Settings, then Integrations, then API Keys.",
      link: "https://app.instantly.ai/app/settings/integrations",
    },
  });

  expect(card.getByText("Needs sign-in").closest("[data-card-state]")).toHaveAttribute(
    "data-card-state",
    "failure",
  );
  expect(card.getByPlaceholderText("Paste a fresh Instantly API key")).toBeVisible();
});

it("a connector with only a regional data-center choice renders an inline picker and sends its setting", async () => {
  const engine = new FakeEngine();
  engine.connectorEntries.push({
    id: "zoho_crm",
    name: "Zoho CRM",
    what: "Sales records in your Zoho organization",
    shelf: "crm",
    connects_by: "sign_in",
    key_help: null,
    settings: [
      {
        id: "region",
        label: "Zoho data center",
        help: "Choose the region where your Zoho account is hosted.",
        kind: "choice",
        choices: [
          { value: "us", label: "United States" },
          { value: "eu", label: "Europe" },
          { value: "in", label: "India" },
        ],
        asked: "before_sign_in",
        default: "us",
      },
    ],
    reads: "your organization and sales records",
    may_draft: "Leads and deals you ask to create or update",
  });
  engine.providers.push("zoho_crm");
  const { user, card } = await askConnector(engine, {
    connector: "zoho_crm",
    name: "Zoho CRM",
    why: "to read your Zoho leads",
  });

  const picker = await card.findByRole("combobox", { name: "Zoho data center" });
  expect(picker).toHaveValue("us");
  await user.selectOptions(picker, "eu");
  await user.click(card.getByRole("button", { name: "Connect" }));

  await waitFor(() =>
    expect(
      engine.requests.find((request) => request.method === "connection.start")?.params,
    ).toMatchObject({ provider: "zoho_crm", settings: { region: "eu" } }),
  );
  expect(screen.queryByRole("heading", { name: "Connectors" })).toBeNull();
  expect(await screen.findByRole("region", { name: "Waiting for Zoho CRM" })).toBeVisible();
});

it("a settled connected card shows Pairs with companion pills that open Connectors", async () => {
  const engine = new FakeEngine();
  engine.fixes.connectCards = [
    {
      ...asked("acme"),
      state: "connected",
      asked_at: 1_800_000_000,
      connected_account: "rep@acme.com",
      connected_workspace: "acme.com",
      companions: [
        { id: "slack", name: "Slack", about: "Your channels and messages" },
        { id: "notion", name: "Notion", about: "Only the pages you share" },
      ],
    },
  ];
  engine.seed("acme", [
    ["rep", "How did Acme's deals go?"],
    [
      "atlas",
      "I need HubSpot for that.",
      [
        {
          kind: "tool",
          tool_call_id: "call-1",
          name: "ask_to_connect",
          arguments: {},
          ...ANY_STEP,
          ok: true,
          summary: "Asked.",
        },
        { kind: "text", text: "I need HubSpot for that." },
      ],
    ],
  ]);
  const { user } = await openSessionPage(engine);

  await user.click(await screen.findByRole("button", { name: "How did Acme's deals go?" }));

  expect(await screen.findByRole("region", { name: "HubSpot connected" })).toBeVisible();
  expect(screen.getByText("Pairs with")).toBeVisible();
  const slackPill = screen.getByRole("button", { name: "Connect Slack" });
  expect(slackPill).toBeVisible();
  expect(screen.getByRole("button", { name: "Connect Notion" })).toBeVisible();

  await user.click(slackPill);
  expect(await screen.findByRole("dialog", { name: "Connect Slack" })).toBeVisible();
});
