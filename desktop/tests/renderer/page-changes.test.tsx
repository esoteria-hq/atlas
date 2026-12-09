// Pages follow the engine live (routines.changed, connections.changed).
import { act, screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { FinancialSummary, ProfileEvent, TaskView, Worth } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { PRICING_DRAFT } from "./fake-execution-reviews";
import { openMainWindow, railTo, settle } from "./open-main-window";

const CHANGED = {
  routines: { type: "routines.changed", payload: {} },
  connections: { type: "connections.changed", payload: {} },
} satisfies Record<string, ProfileEvent>;

function changed(engine: FakeEngine, what: keyof typeof CHANGED): void {
  for (const socket of engine.sockets)
    socket.deliver({ jsonrpc: "2.0", method: "event", params: CHANGED[what] });
}

function run(id: string, result: string, at: number): TaskView {
  return {
    steps: [],
    id,
    session_id: `${id}-session`,
    instruction: "Look for new partner registrations",
    parent_id: null,
    status: "completed",
    wait_reason: null,
    result,
    stop_requested: false,
    iterations: 1,
    spent_usd: 0,
    created_at: at,
    updated_at: at,
  };
}

it("a stuck routine's card shows its resumed run's result once the engine says routines changed", async () => {
  const engine = new FakeEngine();
  const hour = Date.now() / 1000 - 3600;
  const runs = [run("first", "The partner portal needs your sign-in.", hour)];
  engine.routines.set("portal", {
    id: "portal",
    name: "Partner portal",
    instruction: "Look for new partner registrations",
    trigger: { kind: "schedule", cron: "0 9 * * 1", timezone: "UTC" },
    timezone: "UTC",
    enabled: true,
    next_at: 1800000000,
    stuck: { reason: "The partner portal needs your sign-in.", fix: "try_again", connector: null },
    runs,
    skipped: [],
  });
  const { user } = await openMainWindow({ engine });
  await railTo(user, "Routines");
  const card = (await screen.findByRole("button", { name: "Partner portal" })).closest(
    "li",
  ) as HTMLElement;
  await user.click(within(card).getByRole("button", { name: "Try again" }));
  expect(await screen.findByText("Partner portal runs again now.")).toBeInTheDocument();

  runs.unshift(run("again", "No new partner registrations.", Date.now() / 1000));
  changed(engine, "routines");

  const row = await screen.findByRole("button", { name: "Partner portal" });
  await waitFor(() => expect(row).toHaveAccessibleDescription(/no new partner registrations/i));
  expect(screen.queryByText(/needs your sign-in/)).toBeNull();
});

it("the Calendar takes a calendar connected elsewhere once the engine says connections changed", async () => {
  const engine = new FakeEngine();
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  await railTo(user, "Calendar");
  expect(await screen.findByText(/Connect a calendar and Atlas sees your day/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "New meeting" })).toBeNull();

  engine.calendar.accounts = [{ id: "dana", address: "dana@example.com", provider: "google" }];
  changed(engine, "connections");

  await waitFor(() => expect(screen.getByRole("button", { name: "New meeting" })).toBeEnabled());
  expect(screen.queryByText(/Connect a calendar and Atlas sees your day/)).toBeNull();
});

it("a page opened after the connection changed never first shows the state from before", async () => {
  const engine = new FakeEngine();
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  await railTo(user, "Calendar");
  expect(await screen.findByText(/Connect a calendar and Atlas sees your day/)).toBeInTheDocument();
  await railTo(user, "Routines");

  engine.calendar.accounts = [{ id: "dana", address: "dana@example.com", provider: "google" }];
  const asked = engine.requests.filter((r) => r.method === "calendar.list").length;
  changed(engine, "connections");
  await waitFor(() =>
    expect(engine.requests.filter((r) => r.method === "calendar.list").length).toBeGreaterThan(
      asked,
    ),
  );
  await settle();
  await railTo(user, "Calendar");

  expect(screen.getByRole("button", { name: "New meeting" })).toBeEnabled();
  expect(screen.queryByText(/Connect a calendar and Atlas sees your day/)).toBeNull();
});

const realized = (cents: number): FinancialSummary => ({
  month: "2026-11",
  in_play: [],
  realized: [{ book: "grow", currency: "USD", amount_cents: cents }],
});

const OWN_FIGURE: Worth = {
  deal_id: "companies/acme.md#Acme pilot",
  amount_cents: 3_000_000,
  currency: "USD",
  book: "grow",
  basis: "Acme pilot",
  how: "You said it's worth $30,000",
  source: "You said",
  by: "rep",
};

it("Home's realized line takes a new figure at once, whichever page it changed on", async () => {
  const engine = new FakeEngine();
  engine.money.financial = realized(5_400_000);
  const { user } = await openMainWindow({ engine });
  expect(
    await screen.findByRole("group", { name: /^Realized this month · Grow \$54,000/ }),
  ).toBeVisible();
  await railTo(user, /^Needs you/);

  engine.money.financial = realized(4_400_000);
  const card = { ...structuredClone(PRICING_DRAFT), value: OWN_FIGURE };
  const asked = engine.requests.filter((r) => r.method === "financial.summary").length;
  await act(async () => engine.publish(card.session_id, "approval.update", { card }));
  await waitFor(() =>
    expect(engine.requests.filter((r) => r.method === "financial.summary").length).toBeGreaterThan(
      asked,
    ),
  );
  await settle();
  await railTo(user, "Home");

  expect(screen.getByRole("group", { name: /^Realized this month · Grow \$44,000/ })).toBeVisible();
});
