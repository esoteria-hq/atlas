// The ask box on a Rolodex page and on a document, as a packaged build wires it.
import { screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { entryOf, pageOf } from "./fake-rolodex-pages";
import { openMainWindow, railTo } from "./open-main-window";
import { NOW } from "./people-fixtures";
import { dayKeyOf } from "../../src/renderer/lib/time";

const DANA = pageOf(
  entryOf({
    path: "people/dana-kim.md",
    name: "Dana Kim",
    company: "companies/keel-marine.md",
    company_name: "Keel Marine",
    relationship: "client",
    tab: "clients",
    last_touch: "2026-09-08",
  }),
  { handles: ["dana@keelmarine.com"], body: "Renewal due in March." },
);
const ON_DANA = { kind: "rolodex", id: DANA.entry.path } as const;
const BOX = "Ask about Dana, or fix this page";

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});
afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

const answers = () => screen.getByRole("region", { name: "Answers on this page" });

function engineWithDana(): FakeEngine {
  const engine = new FakeEngine();
  engine.rolodexPages.add(structuredClone(DANA));
  return engine;
}

async function openDana(engine: FakeEngine) {
  const page = await openMainWindow({ engine, served: { meetings: "engine" } });
  await openDanaAgain(page.user);
  return page;
}

async function openDanaAgain(user: Awaited<ReturnType<typeof openMainWindow>>["user"]) {
  await railTo(user, "Rolodex");
  await user.click(await screen.findByRole("tab", { name: /^Everyone/ }));
  await user.click(within(screen.getByRole("tabpanel")).getByRole("button", { name: /Dana Kim/ }));
  await screen.findByRole("heading", { level: 1, name: "Dana Kim" });
}

it("asks the engine on a Rolodex page, and keeps what was asked there", async () => {
  const engine = engineWithDana();
  const { user } = await openDana(engine);

  const box = await screen.findByRole("textbox", { name: BOX });
  await user.type(box, "What did we agree last time?{Enter}");

  expect(
    await within(answers()).findByText("Dana asked for the renewal terms in writing."),
  ).toBeInTheDocument();
  expect(engine.requests.find((r) => r.method === "page.ask")?.params).toEqual({
    page: ON_DANA,
    text: "What did we agree last time?",
  });

  await railTo(user, "Home");
  await openDanaAgain(user);
  expect(await within(answers()).findByText("What did we agree last time?")).toBeInTheDocument();
  expect(engine.requests.filter((r) => r.method === "page.ask")).toHaveLength(1);
});

it("opens again with only what Atlas kept: an ask whose task failed is gone the next time", async () => {
  const engine = engineWithDana();
  const keeps = engine.handlers["page.ask"];
  engine.handlers["page.ask"] = (params, exchange) =>
    params.text === "Send her the deck"
      ? exchange.answer({
          text: "Task failed: Atlas couldn't reach Gmail.",
          status: "complete",
          session_id: engine.pageAsks.sessionOf(params.page),
        })
      : keeps(params, exchange);
  const { user } = await openDana(engine);

  const box = await screen.findByRole("textbox", { name: BOX });
  await user.type(box, "Send her the deck{Enter}");
  await within(answers()).findByText("Task failed: Atlas couldn't reach Gmail.");
  await user.type(box, "What did we agree last time?{Enter}");
  await within(answers()).findByText("Dana asked for the renewal terms in writing.");

  await railTo(user, "Home");
  await openDanaAgain(user);
  expect(await within(answers()).findByText("What did we agree last time?")).toBeInTheDocument();
  expect(within(answers()).queryByText("Send her the deck")).toBeNull();
});

it("asks the engine about a document at its foot, by the document's id", async () => {
  const engine = new FakeEngine();
  engine.pageAsks.reply = "Call Acme first, before noon.";
  engine.documents.set("morning-doc", {
    id: "morning-doc",
    kind: "morning",
    title: "Morning brief",
    for_date: dayKeyOf(NOW),
    created_at: NOW.getTime() / 1000,
    task_id: "brief-task",
    skill_id: "personal:morning-brief",
    skill_version: "version",
    body: "# First move\nCall Acme today.",
    read_at: null,
  });
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  const wrote = await screen.findByRole("region", { name: "Updates" });
  await user.click(await within(wrote).findByRole("button", { description: /^Morning brief/ }));

  await user.type(
    await screen.findByRole("textbox", { name: "Ask about this brief" }),
    "Who do I call first?{Enter}",
  );

  expect(await within(answers()).findByText("Call Acme first, before noon.")).toBeInTheDocument();
  expect(engine.requests.find((r) => r.method === "page.ask")?.params).toEqual({
    page: { kind: "document", id: "morning-doc" },
    text: "Who do I call first?",
  });
  expect(engine.requests.find((r) => r.method === "page.history")?.params).toEqual({
    page: { kind: "document", id: "morning-doc" },
  });
  expect(engine.pageAsks.suggested.find((page) => page.kind === "document")?.subject).toEqual({
    kind: "document",
    id: "morning-doc",
  });
});

it("a routine Atlas saves answering a typed question is confirmed in its answer, with no card", async () => {
  const engine = engineWithDana();
  engine.pageAsks.reply = "Saved: I'll check in with Dana every Monday at 9.";
  engine.routineSavedIn(engine.pageAsks.sessionOf(ON_DANA), {
    id: "dana-monday",
    name: "Monday check-in with Dana",
    instruction: "Check in.",
    description: "Checks in with Dana every Monday morning.",
    trigger: { kind: "schedule", cron: "0 9 * * 1" },
    enabled: true,
    next_at: 1800000000,
    timezone: "UTC",
    runs: [],
    skipped: [],
  });
  const { user } = await openDana(engine);

  await user.type(
    await screen.findByRole("textbox", { name: BOX }),
    "Check in with her every Monday{Enter}",
  );

  expect(
    (await screen.findAllByText("Saved: I'll check in with Dana every Monday at 9.")).length,
  ).toBeGreaterThan(0);
  expect(screen.queryByRole("region", { name: "Monday check-in with Dana" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Pause routine" })).toBeNull();
});

it("keeps the asks on list pages hidden while nothing answers about them", async () => {
  const engine = engineWithDana();
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  await railTo(user, "Rolodex");
  await screen.findByRole("tab", { name: /^Everyone/ });
  expect(screen.queryByRole("button", { name: /Find someone$/ })).toBeNull();
  expect(screen.queryByRole("textbox", { name: /ask about your people/ })).toBeNull();
});

it("offers what Atlas suggests asking on a Rolodex page, from what the page shows", async () => {
  const engine = engineWithDana();
  engine.pageAsks.suggest = (page) =>
    page.kind === "rolodex"
      ? [{ icon: "mail", label: "Nudge Dana", ask: "Draft a short nudge to Dana." }]
      : [];
  const { user } = await openDana(engine);

  const say = await screen.findByRole("group", { name: "Things to say" });
  await user.click(within(say).getByRole("button", { name: "“Nudge Dana”" }));

  expect(engine.pageAsks.suggested.find((page) => page.kind === "rolodex")).toMatchObject({
    title: "Dana Kim",
    lines: expect.arrayContaining(["Renewal due in March."]),
    subject: { kind: "rolodex", id: "people/dana-kim.md" },
  });
  expect(
    await within(answers()).findByText("Dana asked for the renewal terms in writing."),
  ).toBeInTheDocument();
  expect(engine.requests.find((r) => r.method === "page.ask")?.params).toMatchObject({
    text: "Draft a short nudge to Dana.",
  });
});

it("Continue in a chat on a brief opens the brief's kept session with its history instead of starting a new chat", async () => {
  const engine = new FakeEngine();
  const briefSession = engine.pageAsks.sessionOf({ kind: "document", id: "morning-doc" });
  engine.pageAsks.reply = "Call Acme first, before noon.";
  engine.seed(briefSession, [
    ["rep", "Who do I call first?"],
    ["atlas", "Call Acme first, before noon."],
  ]);
  engine.documents.set("morning-doc", {
    id: "morning-doc",
    kind: "morning",
    title: "Morning brief",
    for_date: dayKeyOf(NOW),
    created_at: NOW.getTime() / 1000,
    task_id: "brief-task",
    skill_id: "personal:morning-brief",
    skill_version: "version",
    body: "# First move\nCall Acme today.",
    read_at: null,
  });
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  const wrote = await screen.findByRole("region", { name: "Updates" });
  await user.click(await within(wrote).findByRole("button", { description: /^Morning brief/ }));

  await user.type(
    await screen.findByRole("textbox", { name: "Ask about this brief" }),
    "Who do I call first?{Enter}",
  );
  await within(answers()).findByText("Call Acme first, before noon.");

  await user.click(within(answers()).getByRole("button", { name: "Continue in a chat" }));

  const log = await screen.findByRole("log", { name: "Messages" });
  expect(await within(log).findByText("Call Acme first, before noon.")).toBeInTheDocument();
  expect(within(log).getByText("Who do I call first?")).toBeInTheDocument();
  expect(engine.calls).not.toContain("session.create");
  expect(
    engine.requests.some(
      (r) =>
        r.method === "session.history" &&
        (r.params as { session_id?: string }).session_id === briefSession,
    ),
  ).toBe(true);
});

it("Continue in a chat after reopening a page still opens the kept session from history", async () => {
  const engine = engineWithDana();
  const danaSession = engine.pageAsks.sessionOf(ON_DANA);
  engine.seed(danaSession, [
    ["rep", "What did we agree last time?"],
    ["atlas", "Dana asked for the renewal terms in writing."],
  ]);
  const { user } = await openDana(engine);

  const box = await screen.findByRole("textbox", { name: BOX });
  await user.type(box, "What did we agree last time?{Enter}");
  await within(answers()).findByText("Dana asked for the renewal terms in writing.");

  await railTo(user, "Home");
  await openDanaAgain(user);
  await within(answers()).findByText("Dana asked for the renewal terms in writing.");

  await user.click(within(answers()).getByRole("button", { name: "Continue in a chat" }));

  const log = await screen.findByRole("log", { name: "Messages" });
  expect(
    await within(log).findByText("Dana asked for the renewal terms in writing."),
  ).toBeInTheDocument();
  expect(engine.calls).not.toContain("session.create");
});
