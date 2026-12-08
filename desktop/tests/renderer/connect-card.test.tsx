// The Connect card in a chat
// (docs/adr/2026-10-22-a-connect-card-is-a-row-under-the-answer.md): one row under Atlas's answer,
// the app's mark and name, Connect (the app's sign-in, started from the chat; an app
// that asks something first opens its own steps on Connectors) and a quiet Not now; never "Stuck",
// with no Grow/Save/Answer line. It arrives live by `connect.card`, a reopened chat reads it from
// `connect_card.list`, and settled it says which account answered it, or that the app isn't
// connected, with no keys.
import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { ConnectCard, McpConnectionView } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { ANY_STEP } from "./fake-run";
import { agreeToGoogle } from "./google-notice";
import { engineDoes, openFromRail, openSessionPage } from "./open-session";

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

async function askedForServer(engine: FakeEngine, lost: McpConnectionView, named = true) {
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
    });
    run.complete(`${lost.name} stopped letting me in.`);
  });
  const card = within(await screen.findByRole("region", { name: `Connect ${lost.name}` }));
  return { ...opened, card };
}

it("a lost custom connection's card opens that connection's Reconnect, of two at one address", async () => {
  const engine = new FakeEngine();
  const url = "https://tools.example/mcp";
  const crm = lostCustom("conn-crm", "Company CRM", url);
  const sales = lostCustom("conn-sales", "Sales CRM", url);
  engine.handlers["mcp.list"] = (_, { answer }) => answer({ connections: [crm, sales] });
  const { user, card } = await askedForServer(engine, sales);

  await user.click(card.getByRole("button", { name: "Connect" }));

  const drawer = within(await screen.findByRole("dialog", { name: "Reconnect custom MCP" }));
  expect(drawer.getByRole("textbox", { name: "Connection name" })).toHaveValue("Sales CRM");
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
  expect(waiting.getAllByRole("button").map((key) => key.textContent)).toEqual(["Reopen"]);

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
  expect(await screen.findByRole("region", { name: "Waiting for Google" })).toBeVisible();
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
