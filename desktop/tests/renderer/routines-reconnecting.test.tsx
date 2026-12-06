// New routine while Atlas reconnects: the sentence waits, as it does while Atlas is offline, and
// Atlas reads it once it is back, never saying it couldn't read the routine in between.
import { act, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo, signIn } from "./open-main-window";

afterEach(() => vi.useRealTimers());

/** Let `ms` pass on the fake clock, and what it set off land. */
const wait = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));

it("New routine waits through a reconnect and reads the sentence once Atlas is back", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const engine = new FakeEngine();
  engine.handlers["routine.read"] = (_params, { answer }) =>
    answer({
      name: "Pipeline recap",
      description: "Recaps my pipeline",
      task: "Recap my pipeline",
      trigger: { kind: "schedule", cron: "0 17 * * 5" },
      schedule_said: "Every Friday at 5 pm",
    });
  const { user } = await openMainWindow({ engine });
  await railTo(user, "Routines");
  await user.click(await screen.findByRole("button", { name: "Make the routine" }));
  const drawer = within(await screen.findByRole("dialog", { name: "New routine" }));

  signIn.verdict = "unreachable";
  engine.refusing = true;
  await act(async () => engine.drop());
  await wait(2_500);
  expect(screen.getByRole("status", { name: "Reconnecting", hidden: true })).toBeInTheDocument();
  fireEvent.change(drawer.getByRole("textbox", { name: "What should Atlas do, and when?" }), {
    target: { value: "Every Friday at 5, recap my pipeline" },
  });
  await wait(1_500);
  expect(drawer.queryByText(/couldn't read that routine/)).toBeNull();

  signIn.verdict = "signed-in";
  engine.refusing = false;
  await wait(2_000);

  expect(await drawer.findByText("Every Friday at 5 pm")).toBeInTheDocument();
  expect(drawer.queryByText(/couldn't read that routine/)).toBeNull();
});
