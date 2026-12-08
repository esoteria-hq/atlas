import { screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { TaskView } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { atMidday } from "./midday";
import { openMainWindow, railTo } from "./open-main-window";
import { decides, EMAIL } from "./spoken-cards";

atMidday();

it("offers the run's private report and its pending review as separate actions", async () => {
  const engine = new FakeEngine();
  const now = Date.now() / 1000;
  const run: TaskView = {
    id: "inventory-run",
    session_id: "inventory-session",
    steps: [],
    instruction: "Check the fixture inventory.",
    parent_id: null,
    status: "completed",
    wait_reason: null,
    result: "The private inventory report is ready.",
    stop_requested: false,
    iterations: 1,
    spent_usd: 0,
    created_at: now,
    updated_at: now,
  };
  engine.tasks.set(run.id, run);
  engine.cards.set(EMAIL.id, {
    ...EMAIL,
    execution_id: run.id,
    session_id: run.session_id,
    proposed_at: now,
  });
  engine.routines.set("inventory", {
    id: "inventory",
    name: "Inventory check",
    instruction: run.instruction,
    trigger: { kind: "schedule", cron: "0 9 * * 1" },
    timezone: "UTC",
    enabled: true,
    next_at: now + 3600,
    runs: [run],
    documents: { [run.id]: "inventory-report" },
  });
  engine.documents.set("inventory-report", {
    id: "inventory-report",
    task_id: run.id,
    title: "Private fixture inventory",
    kind: "routine",
    for_date: "2026-12-08",
    created_at: now,
    body: "The original inventory report.",
  });

  const { user } = await openMainWindow({ engine });
  await railTo(user, "Routines");
  const openRuns = async () => {
    if (!screen.queryByRole("list", { name: "Recent runs" })) {
      await user.click(await screen.findByRole("button", { name: "Inventory check" }));
    }
    return within(await screen.findByRole("list", { name: "Recent runs" }));
  };
  const recent = await openRuns();
  expect(await recent.findByRole("button", { name: "Review" })).toBeVisible();
  await user.click(recent.getByRole("button", { name: "Open the report" }));
  expect(await screen.findByRole("heading", { name: "Private fixture inventory" })).toBeVisible();
  await user.click(screen.getByRole("button", { name: "Back" }));
  const returned = await openRuns();
  await user.click(await returned.findByRole("button", { name: "Review" }));
  expect(await screen.findByRole("heading", { level: 1, name: "Needs you" })).toBeVisible();
  expect(decides(engine)).toEqual([]);
});
