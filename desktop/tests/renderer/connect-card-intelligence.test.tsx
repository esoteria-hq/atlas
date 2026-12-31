import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { ConnectCard } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { ANY_STEP } from "./fake-run";
import { engineDoes, openSessionPage } from "./open-session";

const WHY = "I need HubSpot to read Acme's deal history.";

const asked = (
  sessionId: string,
  overrides: Partial<Omit<ConnectCard, "state" | "asked_at">> = {},
): Omit<ConnectCard, "state" | "asked_at"> => ({
  id: "connect-1",
  session_id: sessionId,
  tool_call_id: "call-1",
  connector: "hubspot",
  name: "HubSpot",
  why: WHY,
  category: "answer",
  category_reason: "",
  ...overrides,
});

async function askConnector(
  engine: FakeEngine,
  overrides: Partial<Omit<ConnectCard, "state" | "asked_at">>,
) {
  const opened = await openSessionPage(engine);
  await opened.user.type(opened.messageBox(), "Connect this app{Enter}");
  const run = await engine.nextRun();
  const name = overrides.name ?? "HubSpot";
  await engineDoes(() => {
    engine.title(run.sessionId, "Connect app");
    run.toolStart("call-1", "ask_to_connect", {
      connector: overrides.connector ?? "hubspot",
      why: overrides.why ?? WHY,
    });
    run.toolComplete("call-1", "ask_to_connect", true, `Asked the user to connect ${name}.`);
    engine.fixes.askToConnect(asked(run.sessionId, overrides));
    run.complete(`I need ${name} for that.`);
  });
  const card = within(await screen.findByRole("region", { name: `Connect ${name}` }));
  return { ...opened, run, card };
}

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
  expect(screen.queryByRole("heading", { level: 1, name: "Plugins" })).toBeNull();
  expect(await screen.findByRole("region", { name: "Waiting for Zoho CRM" })).toBeVisible();
});

it("a settled connected card shows Pairs with companion pills that open Connectors", async () => {
  const engine = new FakeEngine();
  engine.fixes.connectCards = [
    {
      ...asked("acme"),
      state: "connected",
      asked_at: 1_800_000_000,
      connected_account: "alex@acme.com",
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
