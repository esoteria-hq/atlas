// P2-6: Inspectable/editable routine instruction, Dry run, Reset memory, and Skipped run mark.
import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { Routine, RoutineToSave } from "../../src/renderer/api/routines";
import { FakeRoutines } from "./fake-routines";
import { openMainWindow, railTo } from "./open-main-window";

const ROUTINE: Routine = {
  id: "r-1",
  name: "Morning follow-ups",
  does: "Checks unanswered client threads every weekday.",
  cadence: "every weekday at 8 am",
  schedule: { trigger: { kind: "schedule", cron: "0 8 * * 1-5", timezone: "UTC" } },
  editing: {
    instruction: "Read inbox for unanswered client threads older than 2 days and summarize them.",
    revision: 3,
  },
  builtIn: false,
  on: false,
  muted: false,
  stopReason: null,
  stopNote: null,
  runCount: 0,
  failureCount: 0,
  checkScript: null,
  next: null,
  running: false,
  hasRuns: true,
  runsLeftOut: false,
  runs: [
    {
      at: "2026-10-09T08:00:00.000Z",
      status: "skipped",
      skip: { reason: "budget" },
      said: "Over monthly budget.",
    },
    {
      refs: { taskId: "t-1" },
      at: "2026-10-08T08:00:00.000Z",
      status: "ran",
      output: { quiet: true, said: "" },
    },
  ],
};

describe("P2-6 routine inspector, dry run, reset memory, and skipped runs", () => {
  it("inspects and edits instruction preserving memory, runs Dry run while paused, resets memory, and marks skipped runs", async () => {
    const fake = new FakeRoutines([ROUTINE]);
    const saveRoutine = vi.fn<(draft: RoutineToSave) => Promise<null>>().mockResolvedValue(null);
    const { user } = await openMainWindow({
      sources: { ...fake.sources, saveRoutine },
    });

    await railTo(user, "Routines");
    await user.click(await screen.findByRole("button", { name: "Morning follow-ups" }));
    const drawer = await screen.findByRole("dialog", { name: "Morning follow-ups" });

    // Distinct skipped count and mark
    expect(within(drawer).getByText("1 skipped run")).toBeInTheDocument();
    expect(drawer.querySelector('[data-dot="skipped"]')).not.toBeNull();

    // Dry run works even while routine is paused
    await user.click(within(drawer).getByRole("button", { name: "Dry run" }));
    await waitFor(() => expect(fake.calls).toContain("dry_run r-1"));

    // Reset memory under How it runs
    await user.click(within(drawer).getByText("How it runs"));
    await user.click(within(drawer).getByRole("button", { name: "Reset memory" }));
    await waitFor(() => expect(fake.calls).toContain("reset_memory r-1"));

    // Inspect and edit instruction with preserveMemory=true
    await user.click(within(drawer).getByText("Instruction"));
    expect(
      within(drawer).getByText(
        "Read inbox for unanswered client threads older than 2 days and summarize them.",
      ),
    ).toBeInTheDocument();
    await user.click(within(drawer).getByRole("button", { name: "Edit instruction" }));
    const field = within(drawer).getByRole("textbox", { name: "Routine instruction" });
    await user.clear(field);
    await user.type(field, "Check unanswered threads older than 3 days.");
    await user.click(within(drawer).getByRole("button", { name: "Save instruction" }));

    await waitFor(() =>
      expect(saveRoutine).toHaveBeenCalledWith(
        expect.objectContaining({
          editing: expect.objectContaining({ id: "r-1", preserveMemory: true }),
          task: "Check unanswered threads older than 3 days.",
        }),
      ),
    );
  });
});
