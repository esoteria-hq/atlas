// The ask box on a Rolodex page and on a document, as a packaged build wires it: each asks the
// engine about that page (page.ask) and opens with what was asked there before (page.history).
// Asks on list pages stay hidden until the engine answers about them.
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
  const wrote = await screen.findByRole("region", { name: "Today" });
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
  // What Atlas suggests there is asked by the document's id too.
  expect(engine.pageAsks.suggested.find((page) => page.kind === "document")?.subject).toEqual({
    kind: "document",
    id: "morning-doc",
  });
});

// No card shows the routine there (the user, 2026-11-06): Atlas's answer confirms it.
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
