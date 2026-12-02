// A job's plan in a chat: Atlas keeps its to-do list as its own working state, like its Tool steps,
// so the chat never shows it as a checklist, nor how much of it is done
// (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
import { screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";
import { openFromRail } from "./open-session";
import type { TaskView } from "../../src/contract/generated";

const task: TaskView = {
  id: "task1",
  session_id: "acme",
  instruction: "Research accounts",
  parent_id: null,
  status: "stopped",
  wait_reason: null,
  result: "",
  stop_requested: true,
  iterations: 2,
  spent_usd: 0,
  created_at: 1,
  updated_at: 2,
};

it("a job with a plan shows no checklist, count or plan key in the chat", async () => {
  const engine = new FakeEngine();
  engine.seed("acme", [["rep", "Research accounts"]], "Acme");
  engine.tasks.set("task1", {
    ...task,
    todos: {
      offset: 0,
      revision: 1,
      total: 3,
      counts: { completed: 1, blocked: 1, cancelled: 1 },
      next_offset: null,
      items: [
        { id: "read", text: "Read accounts", status: "completed", note: "Read input" },
        { id: "write", text: "Write report", status: "blocked", note: "Missing file" },
        { id: "send", text: "Send report", status: "cancelled", note: "Draft only" },
      ],
    },
  });
  await openMainWindow({ engine });
  await openFromRail("Acme");

  // The job that ended short still says so, to carry it on.
  expect(await screen.findByRole("region", { name: "Task progress" })).toHaveTextContent("Stopped");
  expect(screen.queryByRole("region", { name: "Plan" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Show the plan" })).toBeNull();
  expect(screen.queryByText("Read accounts")).toBeNull();
  expect(screen.queryByText(/of 2 done/)).toBeNull();
});
