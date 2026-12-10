// A meeting's task progress follows the meeting's chat while it reads, and a failed read waits
// for Try again rather than a timer.
import { act, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";

afterEach(() => vi.useRealTimers());

function meetingWithPausedTask() {
  const engine = new FakeEngine();
  engine.calendar.accounts = [{ id: "dana", address: "dana@example.com", provider: "google" }];
  engine.calendar.meetings = [
    {
      id: "buyer",
      title: "Buyer call",
      start: new Date(2026, 9, 10, 9).toISOString(),
      end: new Date(2026, 9, 10, 10).toISOString(),
      attendees: ["buyer@example.com"],
      join_url: "https://meet.google.com/abc-defg-hij",
      transcript_state: "ready",
      brief_state: "absent",
      write_up_state: "absent",
    },
  ];
  engine.seed("meeting-chat", [["rep", "Research this buyer"]], "Meeting research");
  engine.calendar.chatSessions.set("buyer", "meeting-chat");
  engine.tasks.set("meeting-task", {
    steps: [],
    id: "meeting-task",
    session_id: "meeting-chat",
    instruction: "Research this buyer",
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
  return engine;
}

it("a meeting's task progress that can't be read waits for Try again rather than a timer", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  vi.setSystemTime(new Date(2026, 9, 10, 8));
  const engine = meetingWithPausedTask();
  const history = engine.handlers["meeting.history"];
  engine.handlers["meeting.history"] = (_params, { refuse }) =>
    refuse({ code: -32603, message: "Temporary read failure." });
  const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });
  await railTo(user, "Calendar");
  await user.click(await screen.findByRole("button", { name: /Open the meeting/ }));
  const failed = (
    await screen.findByText(/Atlas couldn.t read the meeting's task progress/)
  ).closest("p");
  if (!failed) throw new Error("The failure has no line of its own");
  const asked = () => engine.calls.filter((method) => method === "meeting.history").length;
  const before = asked();

  await act(() => vi.advanceTimersByTimeAsync(5_000));
  expect(asked()).toBe(before);

  engine.handlers["meeting.history"] = history;
  await user.click(within(failed).getByRole("button", { name: "Try again" }));
  const progress = within(await screen.findByRole("region", { name: "Task progress" }));
  expect(progress.getByText("Paused at its spending limit")).toBeInTheDocument();

  const settledReads = asked();
  await act(() => vi.advanceTimersByTimeAsync(10_000));
  expect(asked()).toBe(settledReads);
});
