// A long job in the rep's chat: status, Atlas's note and continuation without internal cost
// telemetry, helper jobs or duplicate engine step records, including in developer mode.
import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow } from "./open-main-window";
import { openFromRail } from "./open-session";

it("continues a legacy budget pause without displaying costs or an allowance control", async () => {
  const engine = new FakeEngine();
  engine.seed("acme", [["rep", "Research Acme"]], "Acme");
  engine.tasks.set("task1", {
    steps: [],
    id: "task1",
    session_id: "acme",
    instruction: "Research Acme",
    parent_id: null,
    status: "waiting",
    wait_reason: "budget",
    result: "",
    stop_requested: false,
    iterations: 2,
    spent_usd: 0.8,
    reserved_usd: 0.15,
    created_at: 1,
    updated_at: 2,
  });
  const { user } = await openMainWindow({ engine, bridge: { developer: true } });
  await openFromRail("Acme");
  const task = await screen.findByRole("region", { name: "Task progress" });
  expect(within(task).getByText("Paused at its spending limit")).toBeInTheDocument();
  expect(within(task).queryByText(/\$0.80/)).toBeNull();
  expect(within(task).queryByText("Spending details")).toBeNull();
  expect(within(task).queryByRole("spinbutton", { name: "Task allowance in dollars" })).toBeNull();
  expect(within(task).queryByText(/allowance/i)).toBeNull();
  // Spending more stays a click: its card's Keep going, never a key on the line.
  expect(within(task).queryByRole("button", { name: "Continue" })).toBeNull();
  await user.click(screen.getByRole("button", { name: "Keep going" }));
  expect(engine.calls).toContain("task.continue");
  expect(engine.calls).not.toContain("prompt.submit");
  expect(screen.getByRole("button", { name: /^Needs you/ })).toBeInTheDocument();
});

it("reads only its own session's latest task, and never shows a helper job", async () => {
  const engine = new FakeEngine();
  engine.seed("acme", [["rep", "Research Acme"]], "Acme");
  const task = (id: string, session: string, parent: string | null, instruction: string) =>
    engine.tasks.set(id, {
      steps: [],
      id,
      session_id: session,
      instruction,
      parent_id: parent,
      status: "completed",
      wait_reason: null,
      result: "",
      stop_requested: false,
      iterations: 1,
      spent_usd: 0,
      reserved_usd: 0,
      created_at: 1,
      updated_at: 2,
    });
  task("old", "acme", null, "An earlier question");
  task("now", "acme", null, "Research Acme");
  task("child", "child-session", "now", "Read Acme's filings");
  task("elsewhere", "globex", null, "Research Globex");
  await openMainWindow({ engine });
  await openFromRail("Acme");
  await waitFor(() =>
    expect(engine.requests.some((request) => request.method === "task.list")).toBe(true),
  );
  // A finished answer with no plan says nothing, and a helper job is never named.
  expect(screen.queryByRole("region", { name: "Task progress" })).toBeNull();
  expect(screen.queryByText("Read Acme's filings")).toBeNull();
  const asked = () =>
    engine.requests
      .filter((request) => request.method === "task.list")
      .map((request) => JSON.stringify(request.params));
  // Its own session's newest task, and its own session's hand-overs across every turn.
  await waitFor(() =>
    expect(new Set(asked())).toEqual(
      new Set([
        JSON.stringify({ session_id: "acme", latest: true }),
        JSON.stringify({ session_id: "acme", hand_overs: true }),
      ]),
    ),
  );
});

it("shows a ready task's checkpoint quietly while its chat stays attached across a yield", async () => {
  const engine = new FakeEngine();
  engine.seed("acme", [["rep", "Research Acme"]], "Acme");
  engine.tasks.set("task1", {
    steps: [],
    id: "task1",
    session_id: "acme",
    instruction: "Research Acme",
    parent_id: null,
    status: "ready",
    wait_reason: null,
    result: "",
    stop_requested: false,
    iterations: 0,
    spent_usd: 1,
    created_at: 1,
    updated_at: 2,
    checkpoint_generation: 2,
    checkpoint: "Verified contract-731. Next: finish research.",
  });
  const { user } = await openMainWindow({ engine });
  await openFromRail("Acme");
  const progress = await screen.findByRole("region", { name: "Task progress" });
  expect(
    within(progress).getByText("Verified contract-731. Next: finish research."),
  ).toBeInTheDocument();
  expect(within(progress).queryByRole("button", { name: "Continue" })).toBeNull();
  const box = screen.getByRole("textbox", { name: "Message Atlas" });
  await user.type(box, "Finish the research{Enter}");
  const run = await engine.nextRun();
  engine.publish(run.sessionId, "message.complete", {
    status: "yielded",
    text: "",
    error: null,
    usage: {
      input_tokens: 0,
      cached_tokens: 0,
      cache_write_tokens: 0,
      output_tokens: 0,
      reasoning_tokens: 0,
      cost_usd: 0,
    },
  });
  expect(await screen.findByText("Continuing…")).toBeInTheDocument();
  expect(screen.queryByText("Private checkpoint")).toBeNull();
  run.complete("Research is finished.");
  expect((await screen.findAllByText("Research is finished.")).length).toBeGreaterThan(0);
});

it.each([false, true])(
  "keeps internal run costs out of chat with developer=%s",
  async (developer) => {
    const engine = new FakeEngine();
    engine.seed("acme", [["rep", "Research Acme"]], "Acme");
    engine.tasks.set("t-cost", {
      checkpoint: "Read 12 of 40 filings.",
      id: "t-cost",
      session_id: "acme",
      instruction: "Research Acme",
      parent_id: null,
      status: "running",
      wait_reason: null,
      result: "",
      stop_requested: false,
      iterations: 1,
      spent_usd: 0.8,
      reserved_usd: 0.15,
      created_at: 1,
      updated_at: 2,
    });
    await openMainWindow({ engine, bridge: { developer } });
    await openFromRail("Acme");
    const task = await screen.findByRole("region", { name: "Task progress" });
    expect(within(task).getByText("Working")).toBeInTheDocument();
    expect(within(task).queryByText(/\$0.80/)).toBeNull();
    expect(within(task).queryByText("Spending details")).toBeNull();
    expect(engine.calls).not.toContain("cost.read");
  },
);

it("leaves a task's recorded steps to the reply's step line, never listing them again", async () => {
  const engine = new FakeEngine();
  engine.seed("acme", [["rep", "Write to Priya about the renewal"]], "Acme");
  engine.tasks.set("task1", {
    checkpoint: "Checked the calendar. Next: the email.",
    steps: [
      {
        call_id: "c1",
        name: "calendar_events",
        doing: "Checking your calendar",
        did: "Checked your calendar",
        status: "completed",
        summary: "",
      },
    ],
    id: "task1",
    session_id: "acme",
    instruction: "Write to Priya about the renewal",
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
  await openMainWindow({ engine });
  await openFromRail("Acme");
  const task = await screen.findByRole("region", { name: "Task progress" });
  expect(within(task).getByText("Checked the calendar. Next: the email.")).toBeInTheDocument();
  expect(within(task).queryByText("Checked your calendar")).toBeNull();
  expect(within(task).queryByText("calendar_events")).toBeNull();
});
