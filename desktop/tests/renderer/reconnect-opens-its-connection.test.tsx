// A lost connection's Reconnect opens that connection, not the first of its kind, wherever it is
// offered: the engine's card for the loss, a card of Atlas's own stuck on it, and a card its loss
// holds. A custom connection lives in the custom list, not among the app tiles; two accounts of
// one app are two tiles.
import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ApprovalCard, McpConnectionView } from "../../src/contract/generated";
import { atlasWork } from "./fake-atlas-work";
import { FakeEngine } from "./fake-engine";
import { PRICING_DRAFT } from "./fake-execution-reviews";
import { openMainWindow, railTo, shownCard } from "./open-main-window";

const lostCustom = (
  id: string,
  name: string,
  url: string,
  state: McpConnectionView["state"] = "needs_reconnect",
): McpConnectionView => ({
  id,
  name,
  url,
  auth: "anonymous",
  state,
  problem: "The server stopped accepting Atlas's sign-in.",
  generation: 1,
  revision: 1,
  checked_at: 0,
  tools: [],
});

/** Atlas's own card for the lost connection `id`, as the engine raises it. */
function lostCard(engine: FakeEngine, id: string, app: string, connector: string) {
  atlasWork(
    engine,
    `lost-${id}`,
    {
      title: `${app} stopped letting Atlas in`,
      origin: { kind: "connection", id },
      needs_you: true,
      stuck_reason: `${app} no longer accepts Atlas's sign-in.`,
      stuck_fix: "connect",
      stuck_connector: connector,
      stuck_need: `Reconnect ${app} so Atlas can read and act there again.`,
    },
    { status: "waiting", wait_reason: "connect" },
  );
}

const card = async (title: string) => within(await shownCard(title));

describe("a lost connection's Reconnect", () => {
  it("opens the custom connection it is for, among two lost", async () => {
    const engine = new FakeEngine();
    const crm = lostCustom("conn-crm", "Company CRM", "https://crm.example/mcp");
    const erp = lostCustom("conn-erp", "Acme ERP", "https://erp.example/mcp");
    engine.handlers["mcp.list"] = (_, { answer }) => answer({ connections: [crm, erp] });
    lostCard(engine, crm.id, crm.name, "custom_mcp");
    lostCard(engine, erp.id, erp.name, "custom_mcp");
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);
    await user.click(
      (await card("Acme ERP stopped letting Atlas in")).getByRole("button", { name: "Reconnect" }),
    );
    const drawer = within(await screen.findByRole("dialog", { name: "Reconnect custom MCP" }));
    expect(drawer.getByLabelText("Connection name")).toHaveValue("Acme ERP");
    expect(drawer.getByLabelText("Server URL")).toHaveValue("https://erp.example/mcp");
  });

  it("opens the account it is for, of two accounts of one app", async () => {
    const engine = new FakeEngine();
    const first = engine.connectSlack("dana@northwind.io", "Dana", {
      name: "Northwind",
      address: "northwind.slack.com",
    });
    const second = engine.connectSlack("dana@globex.com", "Dana", {
      name: "Globex",
      address: "globex.slack.com",
    });
    engine.lose(first.id, "Northwind's admin removed Atlas.");
    engine.lose(second.id, "Globex's sign-in expired.");
    lostCard(engine, second.id, "Slack", "slack");
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);
    await user.click(
      (await card("Slack stopped letting Atlas in")).getByRole("button", { name: "Reconnect" }),
    );
    const drawer = within(await screen.findByRole("dialog", { name: /Reconnect Slack/ }));
    expect(drawer.getByText(/Globex's sign-in expired/)).toBeVisible();
  });

  it("on Atlas's own card stuck on the one lost custom connection, opens that connection", async () => {
    const engine = new FakeEngine();
    const crm = lostCustom("conn-crm", "Company CRM", "https://crm.example/mcp");
    const notes = lostCustom("conn-notes", "Notes", "https://notes.example/mcp", "connected");
    engine.handlers["mcp.list"] = (_, { answer }) => answer({ connections: [notes, crm] });
    atlasWork(
      engine,
      "accounts-review",
      {
        title: "Review Acme's accounts",
        needs_you: true,
        stuck_reason: "Company CRM stopped letting Atlas in.",
        stuck_fix: "connect",
        stuck_connector: "custom_mcp",
        stuck_need: "Reconnect Company CRM so Atlas can read Acme's accounts.",
      },
      { status: "waiting", wait_reason: "blocked" },
    );
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);

    await user.click(
      (await card("Review Acme's accounts")).getByRole("button", { name: "Reconnect" }),
    );

    const drawer = within(await screen.findByRole("dialog", { name: "Reconnect custom MCP" }));
    expect(drawer.getByLabelText("Connection name")).toHaveValue("Company CRM");
  });

  it("on a card a lost custom connection turned back, which waits under its card", async () => {
    const engine = new FakeEngine();
    const crm = lostCustom("conn-crm", "Company CRM", "https://crm.example/mcp");
    engine.handlers["mcp.list"] = (_, { answer }) => answer({ connections: [crm] });
    lostCard(engine, crm.id, crm.name, "custom_mcp");
    const update: ApprovalCard = {
      ...structuredClone(PRICING_DRAFT),
      id: "card-update",
      kind: "tool.action",
      account: crm.name,
      place: "approvals",
      summary: "Update the Acme account in Company CRM",
      heading: "Update the Acme account",
      status: "failed",
      stuck: true,
      problem: "Company CRM isn't letting Atlas in any more.",
      email: null,
      tool_action: { app: crm.name, lines: [{ label: "Account", value: "Acme" }] },
    };
    engine.cards.set(update.id, update);
    const { user } = await openMainWindow({ engine });
    await railTo(user, /^Needs you/);

    const held = await screen.findByRole("button", {
      name: /^Update the Acme account, .*held until Company CRM is reconnected$/,
    });
    expect(held.closest("[data-held-by]")).toHaveAttribute("data-held-by", `work:lost-${crm.id}`);
    await user.click(held);
    await user.click(await screen.findByRole("button", { name: "Reconnect Company CRM" }));

    const drawer = within(await screen.findByRole("dialog", { name: "Reconnect custom MCP" }));
    expect(drawer.getByLabelText("Connection name")).toHaveValue("Company CRM");
  });
});
