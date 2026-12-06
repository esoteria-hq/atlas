// Teach a task on the Screen: one press records the cloud
// computer, Stop recording has Atlas learn the task in the chat, Discard recording deletes it.
import { act, screen, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { TeachingView } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { demonstration, LEARN } from "./fake-teaching";
import { engineDoes, openSessionPage } from "./open-session";

/** A chat with its cloud computer on the Screen, holding `demo` (made in that chat) if given. */
async function onTheScreen(engine: FakeEngine, demo?: Partial<TeachingView>) {
  const opened = await openSessionPage(engine);
  await opened.user.type(opened.messageBox(), "Open the computer{Enter}");
  const run = await engine.nextRun();
  if (demo) engine.teaching.entries = [demonstration({ session_id: run.sessionId, ...demo })];
  await engineDoes(() => {
    engine.publish(run.sessionId, "computer.update", {
      state: "ready",
      text: "Computer ready",
      page_title: "Reports",
      page_url: "https://example.com",
      route: "cloud",
      held_by: "atlas",
      lifecycle: "ready",
    });
    run.complete();
  });
  return opened;
}

/** The Screen beside the chat, where Take over and Teach a task sit. */
const screenHeader = () => within(screen.getByRole("complementary", { name: "Screen" }));

it("starts recording at once from Teach a task beside Take over, asking nothing", async () => {
  const engine = new FakeEngine();
  const { user } = await onTheScreen(engine);

  await user.click(screenHeader().getByRole("button", { name: "Teach a task" }));

  expect(await screenHeader().findByRole("button", { name: "Stop recording" })).toBeVisible();
  expect(screenHeader().getByRole("button", { name: "Discard recording" })).toBeVisible();
  expect(screenHeader().getByText(/^Recording · (10:00|9:5\d)$/)).toBeVisible();
  const started = engine.requests.find((r) => r.method === "teaching.start")?.params;
  expect(started).not.toHaveProperty("goal");
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
});

it("Stop recording has Atlas learn the task in the chat", async () => {
  const engine = new FakeEngine();
  const { user } = await onTheScreen(engine);
  await user.click(screenHeader().getByRole("button", { name: "Teach a task" }));

  await user.click(await screenHeader().findByRole("button", { name: "Stop recording" }));
  const learning = await engine.nextRun();
  await engineDoes(() => learning.delta("Watching your recording now."));

  expect(learning.prompt).toBe(LEARN);
  expect(await screen.findByText(LEARN)).toBeInTheDocument();
  expect(await screenHeader().findByRole("button", { name: "Teach a task" })).toBeVisible();
});

it("Discard recording deletes it and offers Teach a task again", async () => {
  const engine = new FakeEngine();
  const { user } = await onTheScreen(engine);
  await user.click(screenHeader().getByRole("button", { name: "Teach a task" }));

  await user.click(await screenHeader().findByRole("button", { name: "Discard recording" }));

  expect(await screenHeader().findByRole("button", { name: "Teach a task" })).toBeVisible();
  expect(engine.requests.filter((r) => r.method === "teaching.cancel")).toHaveLength(1);
  expect(screen.queryByText(LEARN)).not.toBeInTheDocument();
});

it("warns in the recording's last minute", async () => {
  const engine = new FakeEngine();
  await onTheScreen(engine, { deadline: Date.now() / 1000 + 30 });

  expect(
    await screenHeader().findByText(/^Recording · 0:\d\d · Less than a minute left$/),
  ).toBeVisible();
});

it("says a finished recording waits for the chat to be free, asking for no press but Discard", async () => {
  const engine = new FakeEngine();
  const { user } = await onTheScreen(engine, { state: "captured" });

  expect(
    await screenHeader().findByText("Recording ended · Atlas learns from it once it's free"),
  ).toBeVisible();
  expect(screenHeader().queryByRole("button", { name: "Learn from it" })).not.toBeInTheDocument();
  expect(screenHeader().queryByRole("button", { name: "Stop recording" })).not.toBeInTheDocument();
  await user.click(screenHeader().getByRole("button", { name: "Discard recording" }));

  expect(await screenHeader().findByRole("button", { name: "Teach a task" })).toBeVisible();
  expect(engine.requests.filter((r) => r.method === "teaching.finish")).toHaveLength(0);
});

it("says so when the recording came out empty", async () => {
  const engine = new FakeEngine();
  engine.teaching.empty = true;
  const { user } = await onTheScreen(engine);
  await user.click(screenHeader().getByRole("button", { name: "Teach a task" }));

  await user.click(await screenHeader().findByRole("button", { name: "Stop recording" }));

  expect(await screenHeader().findByText("The recording came out empty. Try again.")).toBeVisible();
  expect(screen.queryByText(LEARN)).not.toBeInTheDocument();
});

it("offers Discard beside a failed recording's reason, which clears it", async () => {
  const engine = new FakeEngine();
  const why = "Atlas couldn't start learning from the recording. Try again.";
  const { user } = await onTheScreen(engine, { state: "failed", detail: why });

  expect(await screenHeader().findByText(why)).toBeVisible();
  await user.click(screenHeader().getByRole("button", { name: "Discard recording" }));

  expect(engine.requests.filter((r) => r.method === "teaching.cancel")).toHaveLength(1);
  expect(await screenHeader().findByRole("button", { name: "Teach a task" })).toBeVisible();
  expect(screenHeader().queryByText(why)).not.toBeInTheDocument();
});

it("stops reading after a failed read and offers an explicit retry", async () => {
  const engine = new FakeEngine();
  engine.teaching.readProblem = "Computer offline";
  const { user } = await onTheScreen(engine, {});
  expect(await screen.findByText("The recording could not be loaded.")).toBeInTheDocument();
  const reads = engine.requests.filter((r) => r.method === "teaching.list").length;
  vi.useFakeTimers();
  try {
    await act(() => vi.advanceTimersByTimeAsync(6000));
    expect(engine.requests.filter((r) => r.method === "teaching.list")).toHaveLength(reads);
  } finally {
    vi.useRealTimers();
  }
  engine.teaching.readProblem = null;
  await user.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screenHeader().findByRole("button", { name: "Stop recording" })).toBeVisible();
});

it("wears the app's keys", async () => {
  const engine = new FakeEngine();
  const { user } = await onTheScreen(engine);
  const keys = (names: string[]) =>
    names.map((name) => screenHeader().getByRole("button", { name }).getAttribute("data-slot"));
  expect(keys(["Teach a task"])).toEqual(["button"]);
  await user.click(screenHeader().getByRole("button", { name: "Teach a task" }));
  await screenHeader().findByRole("button", { name: "Stop recording" });
  expect(keys(["Stop recording", "Discard recording"])).toEqual(["button", "button"]);
});
