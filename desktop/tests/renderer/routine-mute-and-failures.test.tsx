// Inline run/failure counts, real failure reasons, delivery muting, pause/delete reasons and
// pre-check script indicator on Routines.
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { FakeRoutines } from "./fake-routines";
import { at, openRoutines, routine } from "./routines-world";

afterEach(() => vi.useRealTimers());

describe("Routines mute, failure details, pause reasons and pre-check scripts", () => {
  it("shows inline run/failure counts, real failure details, pause reasons and pre-check script", async () => {
    const user = userEvent.setup();
    const active = routine({
      id: "own-metrics",
      name: "Metrics watch",
      does: "Checks error budgets every hour.",
      cadence: "every hour",
      next: at(9, 10),
      runCount: 12,
      failureCount: 2,
      checkScript: "python3 check_metrics.py",
      schedule: {
        trigger: {
          kind: "schedule",
          cron: "0 * * * *",
          check_script: "python3 check_metrics.py",
        },
      },
      runs: [
        {
          refs: { taskId: "t-fail" },
          at: at(9, 9, 5),
          status: "failed",
          output: { said: "Pre-check script failed (exit 2): token missing" },
        },
      ],
    });
    const paused = routine({
      id: "own-noisy",
      name: "Noisy digest",
      does: "Summarizes channel chatter.",
      cadence: "every day at 9 am",
      on: false,
      stopReason: "too_noisy",
      stopNote: "Too many morning cards",
    });

    const fakes = new FakeRoutines([active, paused]);
    await openRoutines(fakes);

    const activeRow = screen
      .getByRole("button", { name: "Metrics watch" })
      .closest("li") as HTMLElement;
    expect(within(activeRow).getByText(/12 runs · 2 failed/)).toBeInTheDocument();
    expect(
      within(activeRow).getByText(/Failed: Pre-check script failed \(exit 2\): token missing/),
    ).toBeInTheDocument();

    const pausedRow = screen
      .getByRole("button", { name: "Noisy digest" })
      .closest("li") as HTMLElement;
    expect(
      within(pausedRow).getByText("Off: Too noisy: Too many morning cards"),
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Metrics watch" }));
    const drawer = screen.getByRole("dialog", { name: "Metrics watch" });
    expect(within(drawer).getByText("12 runs · 2 failed")).toBeInTheDocument();
    expect(
      within(drawer).getByText(/Failed: Pre-check script failed \(exit 2\): token missing/),
    ).toBeInTheDocument();

    await user.click(within(drawer).getByText("How it runs"));
    expect(within(drawer).getByText("Pre-check script")).toBeInTheDocument();
    expect(
      within(drawer).getByText(
        "Runs before waking the model; empty output skips the run at no cost",
      ),
    ).toBeInTheDocument();

    await user.click(within(drawer).getByRole("button", { name: "Mute" }));
    expect(fakes.calls).toContain("mute own-metrics");
    expect(
      await within(drawer).findByText("Muted: runs silently; errors and approvals still alert you"),
    ).toBeInTheDocument();
    expect(within(drawer).getByRole("button", { name: "Unmute" })).toBeInTheDocument();
    expect(within(activeRow).getByText("Muted")).toBeInTheDocument();

    await user.click(within(drawer).getByRole("button", { name: "Unmute" }));
    expect(fakes.calls).toContain("unmute own-metrics");
    expect(await within(drawer).findByRole("button", { name: "Mute" })).toBeInTheDocument();
  });

  it("captures optional delete reason and note before deleting a routine", async () => {
    const user = userEvent.setup();
    const target = routine({
      id: "own-delete",
      name: "Old watch",
      does: "Watches an archived page.",
      cadence: "every day at 8 am",
    });

    const fakes = new FakeRoutines([target]);
    await openRoutines(fakes);

    await user.click(screen.getByRole("button", { name: "Old watch" }));
    const drawer = screen.getByRole("dialog", { name: "Old watch" });
    await user.click(within(drawer).getByRole("button", { name: "Delete" }));

    const confirm = screen.getByRole("alertdialog", { name: "Delete this routine?" });
    await user.click(within(confirm).getByRole("button", { name: "Too noisy" }));
    await user.type(within(confirm).getByLabelText("Optional delete note"), "Moved to Slack");
    await user.click(within(confirm).getByRole("button", { name: "Delete routine" }));

    expect(fakes.calls).toContain("delete own-delete (too_noisy: Moved to Slack)");
  });
});
