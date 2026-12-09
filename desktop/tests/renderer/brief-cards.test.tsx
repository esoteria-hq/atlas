// A finished brief is a document, never a result card; only a stuck brief has a card.
import { screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { ExecutionCard } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { routineRun } from "./fake-atlas-work";
import { openMainWindow, railTo } from "./open-main-window";
import { runWords } from "../../src/renderer/api/engine-routines";
import { dayKeyOf } from "../../src/renderer/lib/time";

const BODY = "# First move\n\n**Call Acme today.** Priya signs Thursday.";

function morningBrief(engine: FakeEngine) {
  routineRun(
    engine,
    "brief-task",
    "Morning brief",
    {
      routine_id: "brief:morning",
      origin: { kind: "routine", id: "brief:morning" },
      about: { routine: null, item: null },
      title: "Morning brief",
    },
    { result: BODY },
  );
  engine.documents.set("morning-doc", {
    id: "morning-doc",
    kind: "morning",
    title: "Morning brief",
    for_date: dayKeyOf(new Date()),
    created_at: Date.now() / 1000,
    task_id: "brief-task",
    skill_id: "personal:morning-brief",
    skill_version: "version",
    preview: "Call Acme today.",
    body: BODY,
    read_at: null,
  });
}

it("a finished brief is a document, not a result: under Atlas wrote, opening in the reader", async () => {
  const engine = new FakeEngine();
  morningBrief(engine);
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  const wrote = within(await screen.findByRole("region", { name: "Updates" }));
  await user.click(
    wrote.getByRole("button", {
      name: /^[A-Z][a-z]+day, .*, unread$/,
      description: /^Morning brief/,
    }),
  );
  expect((await screen.findAllByText(/Priya signs Thursday/)).length).toBeGreaterThan(0);
  expect(engine.calls).toContain("document.get");
  expect(screen.queryByRole("region", { name: "Results" })).toBeNull();
  await railTo(user, /^Needs you/);
  await screen.findByRole("heading", { level: 1, name: "Needs you" });
  expect(screen.queryByRole("region", { name: "Morning brief" })).toBeNull();
});

it("a morning brief is headed by its headline on Home's raised row and in the reader, its kind in its description", async () => {
  const headline = "Answer Sasha's five questions before tonight's call";
  const engine = new FakeEngine();
  morningBrief(engine);
  const doc = engine.documents.get("morning-doc");
  if (!doc) throw new Error("Expected the brief");
  Object.assign(doc, { title: headline });
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });

  const row = await screen.findByRole("button", { name: `${headline}, unread` });
  expect(row).toHaveClass("unread-rest");
  expect(row).toHaveTextContent(new RegExp(`^${headline}`));
  expect(row).toHaveAccessibleDescription(/^Morning brief/);
  expect(row).not.toHaveTextContent(/Morning brief.*Morning brief/);
  await user.click(row);
  expect(await screen.findByRole("heading", { level: 1, name: headline })).toBeVisible();
});

it("a post-meeting brief is a document whose reader opens the meeting", async () => {
  const engine = new FakeEngine();
  morningBrief(engine);
  const work = engine.executions.get("brief-task");
  const doc = engine.documents.get("morning-doc");
  if (!work || !doc) throw new Error("Expected the brief and its work");
  Object.assign(work, { routine_id: "brief:post", title: "Post-meeting brief: Acme renewal" });
  Object.assign(doc, {
    kind: "post",
    title: "Acme renewal",
    meeting_id: "acme-renewal",
    starts_at: new Date(Date.now() - 3600_000).toISOString(),
  });
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  const wrote = within(await screen.findByRole("region", { name: "Updates" }));
  expect(screen.queryByRole("region", { name: "Results" })).toBeNull();
  await user.click(wrote.getByRole("button", { name: /^Acme renewal, / }));
  expect(await screen.findByRole("button", { name: "Open the meeting" })).toBeVisible();
});

function briefSays(engine: FakeEngine, says: Partial<ExecutionCard>) {
  morningBrief(engine);
  Object.assign(engine.executions.get("brief-task") ?? {}, {
    needs_you: true,
    stuck_reason: "Atlas couldn't read your calendar.",
    stuck_fix: "try_again",
  });
  const work = engine.executions.get("brief-task");
  if (!work) throw new Error("Expected the brief's work");
  Object.assign(work, says);
}

it("a brief's stuck card with no deal behind its meeting is an Answer, whatever Atlas called it", async () => {
  const engine = new FakeEngine();
  briefSays(engine, { category: "save", category_reason: "Acme's renewal is up this month." });
  await openMainWindow({ engine, served: { meetings: "engine" } });
  const card = within(await screen.findByRole("region", { name: "Morning brief" }));
  expect(card.queryByText("Answer")).toBeNull();
  expect(card.queryByText("Save")).toBeNull();
  expect(card.queryByText(/Acme's renewal is up this month/)).toBeNull();
});

it.each(["brief:morning", "brief:pre", "brief:post"])(
  "%s carries no money, so its stuck card is an Answer even with a linked deal",
  async (routine_id) => {
    const engine = new FakeEngine();
    briefSays(engine, {
      routine_id,
      category: "save",
      category_reason: "Acme's renewal is up this month.",
      worth: {
        deal_id: "deal-acme",
        amount_cents: 3_600_000,
        currency: "USD",
        book: "save",
        basis: "Acme renewal",
        how: "Acme's open renewal, $36,000",
        source: "HubSpot deal 1",
        by: "atlas",
      },
    });
    await openMainWindow({ engine, served: { meetings: "engine" } });
    const card = within(await screen.findByRole("region", { name: "Morning brief" }));
    expect(card.queryByText("Answer")).toBeNull();
    expect(card.queryByText("Save")).toBeNull();
    expect(card.queryByText(/\$/)).toBeNull();
  },
);

it("a brief's run never shows its Markdown on Approvals or in its routine's runs", async () => {
  const engine = new FakeEngine();
  morningBrief(engine);
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  await railTo(user, /^Needs you/);
  await screen.findByRole("heading", { level: 1, name: "Needs you" });
  expect(screen.queryByText(/# First move|\*\*Call Acme/)).toBeNull();
  const run = engine.tasks.get("brief-task");
  if (!run) throw new Error("Expected the brief's run");
  expect(runWords("brief:morning", run)).toBe("First move");
  expect(runWords("pipeline", { ...run, result: "Three quiet deals." })).toBe("Three quiet deals.");
  for (const status of ["running", "ready", "completed"] as const)
    expect(runWords("pipeline", { ...run, status, result: "" })).toBe("");
});
