// Stuck cards the engine keeps itself, as Approvals shows them.
import { act, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { NotificationTarget, TaskView } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { atlasWork } from "./fake-atlas-work";
import { openMainWindow, railTo, undoRunsOut } from "./open-main-window";

it("a morning brief Atlas couldn't start sits open on Approvals and tries again", async () => {
  const engine = new FakeEngine();
  const words =
    "Atlas couldn't start your morning brief between 6:00 am and 8:00 am: Atlas wasn't running then. Try again writes it now.";
  atlasWork(
    engine,
    "missed-morning",
    {
      routine_id: "brief:morning",
      origin: { kind: "routine", id: "brief:morning" },
      title: "Morning brief",
      needs_you: true,
      stuck: { fix: "try_again", reason: words },
    },
    { status: "waiting", wait_reason: "try-again", result: words },
  );
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  const card = within(await screen.findByRole("region", { name: "Morning brief" }));
  expect(card.getByText(/Atlas wasn.t running then/)).toBeVisible();
  expect(card.queryByText(/try-again/)).toBeNull();
  await user.click(card.getByRole("button", { name: "Try again" }));
  await waitFor(() =>
    expect(engine.requests.find((r) => r.method === "task.continue")?.params).toEqual({
      task_id: "missed-morning",
    }),
  );
});

it("a stuck card whose work failed, or that has no run of its own, is stopped by Stop this task once its note has gone", async () => {
  const engine = new FakeEngine();
  atlasWork(
    engine,
    "inbox-job",
    {
      origin: { kind: "check", id: "job:rolodex.read" },
      title: "Atlas can't keep reading your inbox",
      needs_you: true,
      stuck: { fix: "try_again", reason: "Atlas has failed at reading your inbox for a day." },
    },
    { status: "failed" },
  );
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  const card = within(
    await screen.findByRole("region", { name: "Atlas can't keep reading your inbox" }),
  );
  expect(card.queryByRole("button", { name: "Dismiss" })).toBeNull();
  await user.click(card.getByRole("button", { name: "More" }));
  const stop = await screen.findByRole("menuitem", { name: "Stop this task" });
  vi.useFakeTimers({ shouldAdvanceTime: true });
  try {
    await user.click(stop);
    expect(engine.requests.some((r) => r.method === "execution.attention")).toBe(false);
    await undoRunsOut();
    expect(engine.requests.find((r) => r.method === "execution.attention")?.params).toEqual({
      task_id: "inbox-job",
      action: "dismiss",
    });
  } finally {
    vi.useRealTimers();
  }
});

it("clicking a notice opens its one card on Approvals, brought into view and focused", async () => {
  const engine = new FakeEngine();
  let open: ((target: NotificationTarget) => void) | undefined;
  for (const id of ["first-job", "second-job"])
    atlasWork(
      engine,
      id,
      {
        title: `Atlas can't keep up: ${id}`,
        needs_you: true,
        stuck: { fix: "try_again", reason: "Atlas has failed at this for a day." },
      },
      { status: "failed" },
    );
  await openMainWindow({
    engine,
    bridge: {
      alerts: {
        deviceId: async () => "test-device",
        show: async () => true,
        onOpen: (listener) => {
          open = listener;
          return () => undefined;
        },
      },
    },
  });
  act(() =>
    open?.({ session_id: "job-second-job", execution_id: "second-job", card_id: "second-job" }),
  );
  const card = await screen.findByRole("region", { name: "Atlas can't keep up: second-job" });
  await waitFor(() => expect(card).toHaveFocus());
});

it("clicking a “did it go through?” notice opens that card on Approvals, focused", async () => {
  const engine = new FakeEngine();
  let open: ((target: NotificationTarget) => void) | undefined;
  atlasWork(
    engine,
    "send-run",
    { title: "Rosa's follow-up", needs_you: true },
    {
      status: "waiting",
      wait_reason: "reconciliation",
      steps: [
        {
          call_id: "send",
          name: "ClickElement",
          doing: "Sending Rosa the follow-up",
          did: "Sent Rosa the follow-up",
          status: "uncertain",
          summary: "",
        },
      ],
    },
  );
  await openMainWindow({
    engine,
    bridge: {
      alerts: {
        deviceId: async () => "test-device",
        show: async () => true,
        onOpen: (listener) => {
          open = listener;
          return () => undefined;
        },
      },
    },
  });
  act(() => open?.({ session_id: "job-send-run", execution_id: "send-run", card_id: "send-run" }));
  const card = await screen.findByRole("region", { name: "Did this go through?" });
  await waitFor(() => expect(card).toHaveFocus());
});

it("a “did it go through?” card carries its work's Save tag, and its letter keys answer it", async () => {
  const engine = new FakeEngine();
  atlasWork(
    engine,
    "refund-run",
    {
      title: "Contoso's refund",
      needs_you: true,
      category: "save",
      category_reason: "A refund sent keeps Contoso.",
      estimate: {
        amount_cents: 1_800_000,
        currency: "USD",
        basis: "keeps Contoso",
        how: "Contoso's renewal, $18,000 a year",
        source: "Contoso's contract in Drive",
      },
    },
    {
      status: "waiting",
      wait_reason: "reconciliation",
      steps: [
        {
          call_id: "refund",
          name: "ClickElement",
          doing: "Refunding Contoso",
          did: "Refunded Contoso",
          status: "uncertain",
          summary: "",
        },
      ],
    },
  );
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  const card = within(await screen.findByRole("region", { name: "Did this go through?" }));
  expect(card.getByText("$18,000")).toBeVisible();
  expect(card.getByText("to save")).toBeVisible();
  expect(card.queryByRole("button", { name: / to (earn|save)$/ })).toBeNull();
  expect(card.queryByText("keeps Contoso")).toBeNull();

  await user.click(card.getByRole("button", { name: "Answer" }));
  expect(card.getByRole("status")).toHaveTextContent("Pick one first.");
  expect(engine.requests.some((r) => r.method === "task.resolve")).toBe(false);
  card.getByRole("button", { name: /No, it didn't/ }).focus();
  await user.keyboard("a");
  await user.click(card.getByRole("button", { name: "Answer" }));
  await waitFor(() =>
    expect(engine.requests.find((r) => r.method === "task.resolve")?.params).toMatchObject({
      call_id: "refund",
      outcome: "completed",
    }),
  );
});

it("paused work is one stuck card, with the fix the engine names, counted once", async () => {
  const engine = new FakeEngine();
  atlasWork(
    engine,
    "stalled-run",
    {
      title: "The inbox sweep stopped making progress",
      needs_you: true,
      stuck: {
        fix: "try_again",
        reason: "Atlas kept repeating a step here without getting anywhere, so it paused.",
      },
    },
    { status: "waiting", wait_reason: "stalled" },
  );
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  const cards = await screen.findAllByRole("region", {
    name: "The inbox sweep stopped making progress",
  });
  expect(cards).toHaveLength(1);
  expect(within(cards[0] as HTMLElement).getByRole("button", { name: "Try again" })).toBeVisible();
  expect(
    within(screen.getByRole("navigation", { name: "Atlas" })).getByRole("button", {
      name: "Needs you, 1 stopping Atlas, 1 in all",
    }),
  ).toBeInTheDocument();
});

it("a follow-up's pause the work's stuck card doesn't say offers Continue, which the engine carries on", async () => {
  const engine = new FakeEngine();
  const work = atlasWork(engine, "sweep", { title: "The inbox sweep", needs_you: true });
  work.followups = [
    { ...work.task, id: "sweep-2", status: "waiting", wait_reason: "stalled", parent_id: null },
  ];
  engine.tasks.set("sweep-2", work.followups[0] as TaskView);
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  const card = within(await screen.findByRole("region", { name: "The inbox sweep" }));
  expect(card.getByText("Paused")).toBeVisible();
  await user.click(card.getByRole("button", { name: "Continue" }));
  await waitFor(() =>
    expect(engine.requests.find((r) => r.method === "task.continue")?.params).toEqual({
      task_id: "sweep-2",
    }),
  );
});

it("a connection Atlas lost access to sits open, says what it needs and opens its Connect", async () => {
  const engine = new FakeEngine();
  const words =
    "Google no longer accepts Atlas's sign-in for user@acme.com, so Atlas can't read or act there. Connect it again and Atlas carries on with the work it held.";
  const google = engine.connect("user@acme.com");
  engine.lose(google.id, "Google no longer accepts Atlas's sign-in.");
  atlasWork(
    engine,
    "lost-google",
    {
      origin: { kind: "connection", id: google.id },
      about: {
        routine: null,
        item: { app: "Google", title: "Google", state: null, people: [], link: null },
      },
      title: "Google stopped letting Atlas in",
      needs_you: true,
      stuck: { fix: "connect", reason: words, connector: "google" },
    },
    { status: "waiting", wait_reason: "connect", result: words },
  );
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  const card = within(
    await screen.findByRole("region", { name: "Google stopped letting Atlas in" }),
  );
  expect(card.getByText(/no longer accepts Atlas.s sign-in/)).toBeVisible();
  expect(card.getByText("Google")).toBeVisible();
  expect(card.queryByText(/^connect$/)).toBeNull();
  expect(card.queryByText("Stuck")).toBeNull();
  // Not its kind word again: its top line says where it came from
  // (docs/adr/2026-11-06-cards-say-each-thing-once.md).
  expect(card.getAllByText("Reconnect")).toHaveLength(1);
  await user.click(card.getByRole("button", { name: "Reconnect" }));
  expect(await screen.findByRole("dialog", { name: /Google/ })).toBeVisible();
});

it("a stuck card leads with what Atlas needs; its reason and what happened fold under Details", async () => {
  const engine = new FakeEngine();
  const story =
    "The failed job's annotation and traceback are only visible to an account with access.";
  const happened = "Main moved twice since the card you're seeing, and the red moved shard.";
  atlasWork(engine, "main-red", {
    title: "Main still red on one test shard",
    needs_you: true,
    communication: happened,
    stuck: {
      fix: "connect",
      reason: story,
      connector: "github",
      need: "Connect GitHub so Atlas can read why main is failing.",
      by_atlas: true,
    },
  });
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  const card = within(
    await screen.findByRole("region", { name: "Main still red on one test shard" }),
  );

  expect(card.getByText("Connect GitHub so Atlas can read why main is failing.")).toBeVisible();
  expect(card.getByText(story)).not.toBeVisible();
  expect(card.getByText(happened)).not.toBeVisible();
  await user.click(card.getByText("Details"));
  expect(card.getByText(story)).toBeVisible();
  expect(card.getByText(happened)).toBeVisible();
});

it("a check-in on Atlas's own work is a card of its own, its words never a task's private notes", async () => {
  const engine = new FakeEngine();
  atlasWork(
    engine,
    "long-check",
    {
      title: "Deal sweep",
      needs_you: true,
      communication: "Swept 40 of 90 deals; shall Atlas keep going?",
    },
    {
      status: "waiting",
      wait_reason: "check-in",
      checkpoint: "PRIVATE checkpoint",
      result: "PRIVATE result",
    },
  );
  const { user } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  const card = within(await screen.findByRole("region", { name: "Deal sweep" }));
  expect(card.getByText("Paused")).toBeVisible();
  expect(card.getByText(/Swept 40 of 90 deals/)).toBeVisible();
  expect(screen.queryByText(/PRIVATE/)).toBeNull();
  await user.click(card.getByRole("button", { name: "Continue" }));
  await waitFor(() =>
    expect(engine.requests.find((r) => r.method === "task.continue")?.params).toEqual({
      task_id: "long-check",
    }),
  );
});

it("a stuck card hears its fix and Not now said over the window, as clicked", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const engine = new FakeEngine();
  atlasWork(
    engine,
    "pipeline-read",
    {
      title: "The pipeline read is stuck",
      needs_you: true,
      stuck: { fix: "try_again", reason: "HubSpot timed out three times." },
    },
    { status: "waiting", wait_reason: "try-again" },
  );
  const { user, say } = await openMainWindow({ engine });
  await railTo(user, /^Needs you/);
  const card = within(await screen.findByRole("region", { name: "The pipeline read is stuck" }));
  expect(card.getByRole("button", { name: "Try again" })).toBeVisible();

  expect((await say("try again")).kind).toBe("acted");
  await undoRunsOut();

  await waitFor(() =>
    expect(engine.requests.find((r) => r.method === "task.continue")?.params).toEqual({
      task_id: "pipeline-read",
    }),
  );
});

describe("the printed word is the key's word", () => {
  const lostGoogle = () => {
    const engine = new FakeEngine();
    atlasWork(
      engine,
      "lost-google",
      {
        origin: { kind: "connection", id: "google-1" },
        title: "Google stopped letting Atlas in",
        needs_you: true,
        stuck: {
          fix: "connect",
          reason: "Google no longer accepts Atlas's sign-in.",
          connector: "google",
        },
      },
      { status: "waiting", wait_reason: "connect" },
    );
    return engine;
  };

  it("a connection's card prints “Reconnect”, and both words reach the same run", async () => {
    const page = await openMainWindow({ engine: lostGoogle() });
    await railTo(page.user, /^Needs you/);
    const card = await screen.findByRole("region", { name: "Google stopped letting Atlas in" });
    const said = card.querySelector("[data-card-say]");
    expect(said?.textContent?.replace(/\s/g, "")).toBe("Hold⌥Spaceandsay“Reconnect”or“Notnow”");
    expect(card).not.toHaveTextContent("“Connect”");
    expect(within(card).getByRole("button", { name: "Reconnect" })).toHaveAttribute(
      "data-main-key",
    );
    expect(await page.say("connect")).toMatchObject({
      kind: "acted",
      notice: "Reconnect in 5 seconds. Undo is on the page.",
    });
  });

  it("“Reconnect” said on a connection's card is the same act", async () => {
    const page = await openMainWindow({ engine: lostGoogle() });
    await railTo(page.user, /^Needs you/);
    await screen.findByRole("region", { name: "Google stopped letting Atlas in" });
    expect(await page.say("reconnect")).toMatchObject({
      kind: "acted",
      notice: "Reconnect in 5 seconds. Undo is on the page.",
    });
  });

  it("an app never connected prints and hears Connect only", async () => {
    const engine = new FakeEngine();
    atlasWork(engine, "main-red", {
      title: "Main still red on one test shard",
      needs_you: true,
      stuck: { fix: "connect", reason: "Atlas can't read GitHub.", connector: "github" },
    });
    const page = await openMainWindow({ engine });
    await railTo(page.user, /^Needs you/);
    const card = await screen.findByRole("region", { name: "Main still red on one test shard" });
    expect(within(card).getByRole("button", { name: "Connect" })).toHaveAttribute("data-main-key");
    expect(card.querySelector("[data-card-say]")).toHaveTextContent("“Connect”");
    expect(card).not.toHaveTextContent("“Reconnect”");
    expect(await page.say("reconnect")).not.toMatchObject({ kind: "acted" });
  });
});
