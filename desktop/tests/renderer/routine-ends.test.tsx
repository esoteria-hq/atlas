// The Ends line a routine's panel and New routine's reading show: a routine that runs once ends
// with its run, so neither says "When you stop it" for it (ESO-396).
import { screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { RoutineTrigger } from "../../src/contract/generated";
import { FakeRoutines } from "./fake-routines";
import {
  BUILT_INS,
  MARKET,
  NOW,
  at,
  openRoutines,
  routine,
  sayRoutine,
  yours,
} from "./routines-world";

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});
afterEach(() => vi.useRealTimers());

describe("A routine's Ends line", () => {
  it("a routine that runs once has no Ends line, in its panel or New routine's reading", async () => {
    const once = { kind: "once", at: Date.UTC(2026, 9, 10, 16) / 1000 } satisfies RoutineTrigger;
    const reminder = routine({
      id: "own-reminder",
      name: "Call Dana back",
      cadence: "once",
      trigger: once,
      next: at(10, 16),
      hasRuns: false,
    });
    const routines = new FakeRoutines([reminder, MARKET, ...BUILT_INS]);
    routines.read = () => ({
      name: "Call Dana back",
      description: "Reminds you to call Dana back.",
      task: "Remind the user to call Dana back",
      trigger: once,
      scheduleSaid: "Once, Sat Oct 10 at 4 pm",
      endsAt: null,
    });
    const { user } = await openRoutines(routines);
    await user.click(within(yours()).getByRole("button", { name: /^Call Dana back/ }));
    const sheet = screen.getByRole("dialog", { name: "Call Dana back" });
    expect(within(sheet).getByText("Once")).toBeInTheDocument();
    expect(within(sheet).queryByText("Ends")).toBeNull();
    expect(within(sheet).queryByText("When you stop it")).toBeNull();
    await user.click(within(sheet).getByRole("button", { name: "Close" }));

    await user.click(sayRoutine());
    const draft = await screen.findByRole("dialog", { name: "New routine" });
    await user.type(
      within(draft).getByRole("textbox", { name: "What should Atlas do, and when?" }),
      "Tomorrow at 4 pm, remind me to call Dana back",
    );
    expect(await within(draft).findByText("Once, Sat Oct 10 at 4 pm")).toBeInTheDocument();
    expect(within(draft).queryByText("Ends")).toBeNull();
    expect(within(draft).queryByText("When you stop it")).toBeNull();
  });
});
