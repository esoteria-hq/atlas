// Connect cards for reconnecting lost connections: Hosted MCP preset reconnects, missing
// saved connections falling back to Connectors, and native reconnect reason fallbacks.
import { screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { ConnectCard, McpConnectionView, McpPresetView } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { engineDoes, openSessionPage } from "./open-session";

const asked = (sessionId: string): Omit<ConnectCard, "state" | "asked_at"> => ({
  id: "connect-1",
  session_id: sessionId,
  tool_call_id: "call-1",
  connector: "hubspot",
  name: "HubSpot",
  why: "to read Acme's deal history",
  category: "answer",
  category_reason: "",
});

const lostCustom = (id: string, name: string, url: string): McpConnectionView => ({
  id,
  name,
  url,
  auth: "oauth",
  state: "needs_reconnect",
  problem: `${name} stopped accepting Atlas's sign-in.`,
  generation: 1,
  revision: 1,
  checked_at: 0,
  tools: [],
});

async function askedForReconnect(
  engine: FakeEngine,
  cardFields: Partial<ConnectCard> & Pick<ConnectCard, "name">,
) {
  const opened = await openSessionPage(engine);
  await opened.user.type(opened.messageBox(), `Reconnect ${cardFields.name}{Enter}`);
  const run = await engine.nextRun();
  await engineDoes(() => {
    run.toolStart("call-1", "ask_to_connect", {
      connector: cardFields.connector ?? "hubspot",
      why: cardFields.why ?? "to carry out this action",
    });
    run.toolComplete("call-1", "ask_to_connect", true, `Asked to reconnect ${cardFields.name}.`);
    engine.fixes.askToConnect({
      ...asked(run.sessionId),
      ...cardFields,
      reconnect: true,
    });
    run.complete(`${cardFields.name} needs you to sign in again.`);
  });
  const region = await screen.findByRole("region", { name: `Sign in again to ${cardFields.name}` });
  return { ...opened, region, card: within(region) };
}

it("a lost Hosted MCP preset connection uses the preset mark and opens Reconnect <Preset> inline in chat", async () => {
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
  const lostVercel: McpConnectionView = {
    ...lostCustom("conn-vercel", "Vercel", vercel.url),
    preset_id: "vercel",
  };
  engine.handlers["mcp.catalog"] = (_, { answer }) => answer({ presets: [vercel] });
  engine.handlers["mcp.list"] = (_, { answer }) => answer({ connections: [lostVercel] });
  const { user, region, card } = await askedForReconnect(engine, {
    connector: "custom_mcp",
    name: lostVercel.name,
    why: "to carry out this action",
    server_url: lostVercel.url,
    connection_id: lostVercel.id,
  });

  expect(card.getByText("Needs sign-in")).toBeVisible();
  expect(card.getByText("Vercel stopped accepting Atlas's sign-in.")).toBeVisible();
  expect(region.querySelector("[data-letter-mark]")).toBeNull();

  await user.click(card.getByRole("button", { name: "Sign in again" }));
  expect(await screen.findByRole("dialog", { name: "Reconnect Vercel" })).toBeVisible();
  expect(screen.queryByRole("heading", { name: "Connectors" })).toBeNull();
});

it("a connection_id reconnect card falls back to Connectors only if the saved MCP connection is absent", async () => {
  const engine = new FakeEngine();
  const gone = lostCustom("conn-gone", "Gone CRM", "https://gone.example/mcp");
  engine.handlers["mcp.list"] = (_, { answer }) => answer({ connections: [] });
  const { user, card } = await askedForReconnect(engine, {
    connector: "custom_mcp",
    name: gone.name,
    why: "to carry out this action",
    server_url: gone.url,
    connection_id: gone.id,
  });

  await user.click(card.getByRole("button", { name: "Sign in again" }));

  expect(await screen.findByRole("heading", { name: "Connectors" })).toBeVisible();
});

it("a native reconnect card falls back to card.why when no connection problem is present", async () => {
  const engine = new FakeEngine();
  engine.providers.push("hubspot");
  const { card } = await askedForReconnect(engine, {
    connector: "hubspot",
    name: "HubSpot",
    why: "to read Acme's deal history",
  });

  expect(card.getByText("Needs sign-in")).toBeVisible();
  expect(card.getByText("Sign in again to read Acme's deal history.")).toBeVisible();
  expect(card.getByRole("button", { name: "Sign in again" })).toHaveAttribute(
    "data-variant",
    "primary",
  );
});
