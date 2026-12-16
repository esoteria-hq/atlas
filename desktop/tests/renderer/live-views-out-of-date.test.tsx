// Each view that follows live work keeps what it last read while its reads fail, and says it may
// be out of date once they keep failing (components/out-of-date.tsx); the next good read takes the
// note away.
import { act, screen, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import type { RpcMethod } from "../../src/contract/generated";
import { NO_STARTERS } from "../../src/renderer/api/starters";
import { eventually } from "./eventually";
import type { Handler } from "./fake-approval-cards-engine";
import { atlasWork } from "./fake-atlas-work";
import { noExtras } from "./fake-chat-extras";
import { FakeEngine } from "./fake-engine";
import { PRICING_DRAFT } from "./fake-execution-reviews";
import { FakeAccount } from "./fake-bridge";
import { makeBox, makeTask } from "./make-world";
import {
  type MainWindowOptions,
  openMainWindow,
  railTo,
  settingsTo,
  userOnTheClock,
} from "./open-main-window";
import { openFromRail, sessionLog } from "./open-session";

const pass = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));
const note = () => screen.queryByRole("status", { name: "Out of date" });

/** Opens the main window on the fake clock, quieting background pollers a case isn't testing so
 * multi-minute timer advances don't fire thousands of unrelated reads. */
async function openLiveWindow(
  options: MainWindowOptions & { pollCards?: boolean; pollMarks?: boolean } = {},
) {
  const { pollCards = false, pollMarks = false, ...rest } = options;
  const engine = rest.engine ?? new FakeEngine();
  if (!pollCards) engine.pages.follows = ["cards"];
  const sources = pollMarks ? rest.sources : { ...noExtras().sources, ...rest.sources };
  const window = await openMainWindow({
    ...rest,
    engine,
    ...(sources !== undefined ? { sources } : {}),
  });
  return { ...window, engine, user: userOnTheClock() };
}

/** Makes every read of `method` fail until the call it returns puts it back. */
function failing(engine: FakeEngine, method: RpcMethod): () => void {
  const good = engine.handlers[method];
  const refused: Handler<RpcMethod> = (_params, { refuse }) =>
    refuse({ code: -32603, message: "Temporary read failure." });
  Object.assign(engine.handlers, { [method]: refused });
  return () => Object.assign(engine.handlers, { [method]: good });
}

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
});
// The clock goes back to real in dom-setup's clean-up (`userOnTheClock`).

it("Routines' What routines can read says it may be out of date once its reads keep failing", async () => {
  const engine = new FakeEngine();
  engine.handlers["source.list"] = (_params, { answer }) =>
    answer({
      catalogue: [{ provider: "google", transport: "push", reason: "", products: ["Gmail"] }],
      connections: [
        {
          connection_id: "google",
          provider: "google",
          product: "Gmail",
          state: "monitoring",
          reason: "",
        },
      ],
    });
  const { user } = await openLiveWindow({ engine });
  await railTo(user, "Routines");
  const reads = await screen.findByRole("region", { name: "What routines can read" });
  await within(reads).findByText("Gmail");
  const back = failing(engine, "source.list");
  await pass(30_000);
  expect(note()).not.toBeInTheDocument();
  await pass(20_000);
  await eventually(() =>
    expect(within(reads).getByRole("status", { name: "Out of date" })).toBeInTheDocument(),
  );
  expect(within(reads).getByText("Gmail")).toBeInTheDocument();
  back();
  await pass(16_000);
  await eventually(() => expect(note()).not.toBeInTheDocument());
});

it("Needs you says it may be out of date once the set-aside cards' reads keep failing", async () => {
  const engine = new FakeEngine();
  engine.cards.set("aside", {
    ...structuredClone(PRICING_DRAFT),
    id: "aside",
    heading: "Send the pricing note",
    lifecycle: { status: "pending", set_aside_until: Date.now() / 1000 + 86_400 },
  });
  const { user } = await openLiveWindow({ engine });
  await railTo(user, /^Needs you/);
  const aside = await screen.findByRole("region", { name: "Set aside" });
  await eventually(() => expect(aside).toHaveTextContent("Send the pricing note"));
  const good = engine.handlers["approval.list"];
  engine.handlers["approval.list"] = (params, exchange) =>
    params.set_aside
      ? exchange.refuse({ code: -32603, message: "Temporary read failure." })
      : good(params, exchange);
  const stale = () =>
    screen.queryByText("This may be out of date. Atlas will refresh it when it can.");
  await pass(20_000);
  expect(stale()).not.toBeInTheDocument();
  await pass(15_000);
  await eventually(() => expect(stale()).toBeInTheDocument());
  expect(aside).toHaveTextContent("Send the pricing note");
  engine.handlers["approval.list"] = good;
  await pass(6_000);
  await eventually(() => expect(stale()).not.toBeInTheDocument());
});

it("the rail's chats say they may be out of date once their marks' reads keep failing", async () => {
  const engine = new FakeEngine();
  engine.seed("acme", [["rep", "How is Acme doing?"]], "Acme");
  await openLiveWindow({ engine, pollMarks: true });
  const rail = await screen.findByRole("navigation", { name: "Atlas" });
  await within(rail).findByRole("button", { name: /^Acme/ });
  await eventually(() => expect(engine.calls).toContain("session.marks"));
  const back = failing(engine, "session.marks");
  await pass(20_000);
  expect(within(rail).queryByRole("status", { name: "Out of date" })).not.toBeInTheDocument();
  await pass(15_000);
  await eventually(() =>
    expect(within(rail).getByRole("status", { name: "Out of date" })).toBeInTheDocument(),
  );
  expect(within(rail).getByRole("button", { name: /^Acme/ })).toBeInTheDocument();
  back();
  await pass(4_000);
  await eventually(() => expect(note()).not.toBeInTheDocument());
});

it("a new chat's starters say they may be out of date once their reads keep failing", async () => {
  const engine = new FakeEngine();
  // `again_in: 3` polls at the 3 s production cadence (`preparing: true` drops to 50 ms in tests,
  // firing 700+ failed reads over 35 s of fake time).
  engine.starters = { ...structuredClone(NO_STARTERS), again_in: 3 };
  const { user } = await openLiveWindow({ engine });
  await user.click(await screen.findByRole("button", { name: "Start a new chat" }));
  const invite = await screen.findByRole("region", { name: "What should we work on?" });
  await eventually(() => expect(engine.calls).toContain("starters.today"));
  const back = failing(engine, "starters.today");
  await pass(25_000);
  expect(within(invite).queryByRole("status", { name: "Out of date" })).not.toBeInTheDocument();
  await pass(10_000);
  await eventually(() =>
    expect(within(invite).getByRole("status", { name: "Out of date" })).toBeInTheDocument(),
  );
  expect(within(invite).getByText("Or try")).toBeInTheDocument();
  back();
  await pass(3_500);
  await eventually(() => expect(note()).not.toBeInTheDocument());
});

it("Home's first discovery line says it may be out of date once its reads keep failing", async () => {
  const engine = new FakeEngine();
  engine.discovery = { ...structuredClone(engine.discovery), state: "investigating" };
  await openLiveWindow({ engine });
  await screen.findByText("Atlas is reading your recent conversations.");
  const back = failing(engine, "discovery.status");
  await pass(25_000);
  expect(note()).not.toBeInTheDocument();
  await pass(10_000);
  await eventually(() => expect(note()).toBeInTheDocument());
  expect(screen.getByText("Atlas is reading your recent conversations.")).toBeInTheDocument();
  back();
  await pass(3_000);
  await eventually(() => expect(note()).not.toBeInTheDocument());
});

it("Settings' Invite says it may be out of date once its reads keep failing", async () => {
  const account = new FakeAccount(null);
  account.invite = {
    link: "https://atlas.esoteria.ai/invite/k3Xq9vTa",
    phone_page: "https://atlas.esoteria.ai/invite/k3Xq9vTa/show",
    places: 10,
    places_left: 10,
    guests: [],
  };
  const { user } = await openLiveWindow({
    bridge: { account: account.bridge },
  });
  const section = await settingsTo(user, "Invite");
  await within(section).findByText(/k3Xq9vTa/);
  account.inviteFails = true;
  await pass(150_000);
  expect(note()).not.toBeInTheDocument();
  await pass(40_000);
  await eventually(() => expect(note()).toBeInTheDocument());
  expect(within(section).getByText(/k3Xq9vTa/)).toBeInTheDocument();
  account.inviteFails = false;
  await pass(61_000);
  await eventually(() => expect(note()).not.toBeInTheDocument());
});

it("Settings' Your plan says it may be out of date once its reads keep failing", async () => {
  const account = new FakeAccount(null, {
    plan: "ok",
    kind: "free",
    until: null,
    since: null,
    kept_until: null,
    ended_at: null,
    renews: true,
    payment_failed: false,
    works_until: null,
    manage: "/plan",
    price: "$259 a month",
    can_pay: true,
  });
  const { user } = await openLiveWindow({
    bridge: { account: account.bridge },
  });
  await settingsTo(user, "Billing");
  const section = await screen.findByRole("region", { name: "Your plan" });
  account.planFails = true;
  await pass(14 * 60_000);
  expect(note()).not.toBeInTheDocument();
  await pass(2 * 60_000);
  await eventually(() => expect(note()).toBeInTheDocument());
  expect(section).toHaveTextContent("Free from esoteria.");
  account.planFails = false;
  await pass(5 * 60_000 + 1_000);
  await eventually(() => expect(note()).not.toBeInTheDocument());
});

it("Home's Today says it may be out of date once the cards' reads keep failing", async () => {
  const engine = new FakeEngine();
  atlasWork(engine, "globex", {
    title: "Globex renewed for another year",
    communication: "Nothing new was asked; the renewal stands as it was.",
    own_work: true,
  });
  await openLiveWindow({ engine, pollCards: true });
  const today = await screen.findByRole("region", { name: "Updates" });
  await within(today).findByText("Globex renewed for another year");
  const back = failing(engine, "execution.list");
  await pass(25_000);
  expect(note()).not.toBeInTheDocument();
  await pass(10_000);
  await eventually(() =>
    expect(within(today).getByRole("status", { name: "Out of date" })).toBeInTheDocument(),
  );
  expect(today).toHaveTextContent("Globex renewed for another year");
  back();
  await pass(3_000);
  await eventually(() => expect(note()).not.toBeInTheDocument());
});

it("a chat says it may be out of date once its job's reads keep failing", async () => {
  const engine = new FakeEngine();
  engine.seed(
    "acme",
    [
      ["rep", "Build a list of 40 sustainability heads"],
      ["atlas", "Working on it: research first."],
    ],
    "Acme",
  );
  engine.tasks.set("job", {
    steps: [],
    id: "job",
    session_id: "acme",
    instruction: "Build a list of sustainability heads",
    parent_id: null,
    status: "running",
    wait_reason: null,
    result: "",
    stop_requested: false,
    iterations: 1,
    spent_usd: 0,
    reserved_usd: 0,
    created_at: 1,
    updated_at: 2,
  });
  await openLiveWindow({ engine });
  await openFromRail("Acme");
  await eventually(() => expect(engine.calls).toContain("task.list"));
  const back = failing(engine, "task.list");
  await pass(20_000);
  expect(note()).not.toBeInTheDocument();
  await pass(15_000);
  await eventually(() => expect(note()).toBeInTheDocument());
  expect(within(sessionLog()).getByText("Working on it: research first.")).toBeInTheDocument();
  back();
  await pass(2_000);
  await eventually(() => expect(note()).not.toBeInTheDocument());
});

it("a tile Make is making says it may be out of date once its job's reads keep failing", async () => {
  const engine = new FakeEngine();
  const { user } = await openLiveWindow({ engine });
  await railTo(user, "Make");
  await screen.findByRole("heading", { level: 1, name: "Make" });
  await user.type(makeBox(), "a summary of Acme{Enter}");
  const run = await engine.nextRun();
  makeTask(engine, run.sessionId, "running");
  await eventually(() => expect(engine.calls).toContain("task.list"));
  const tile = () => document.querySelector<HTMLElement>("[data-making]");
  expect(tile()).not.toBeNull();
  const back = failing(engine, "task.list");
  await pass(20_000);
  expect(note()).not.toBeInTheDocument();
  await pass(15_000);
  await eventually(() =>
    expect(
      within(tile() ?? document.body).getByRole("status", { name: "Out of date" }),
    ).toBeVisible(),
  );
  back();
  await pass(2_000);
  await eventually(() => expect(note()).not.toBeInTheDocument());
  expect(tile()).not.toBeNull();
});
