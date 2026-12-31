// Routine linked_canvases render on routine cards and sheets and deep-link into Make.
import { act, screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { RoutineView } from "../../src/contract/generated";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, railTo } from "./open-main-window";

it("lists linked_canvases on a routine card and sheet and opens them in Make", async () => {
  const engine = new FakeEngine();
  const createdAt = Math.floor(Date.now() / 1000) - 600;
  engine.publishedFiles.set("canvas-r-v1", {
    id: "canvas-r-v1",
    task_id: "r-task",
    session_id: "r-chat",
    reply_id: null,
    name: "Weekly review.canvas.tsx",
    kind: "canvas",
    media_type: "text/plain",
    size: 900,
    digest: "digest-r",
    created_at: createdAt,
    version_of: "c-weekly",
  });
  engine.canvases = [
    {
      canvas_id: "c-weekly",
      title: "Weekly review",
      version: 1,
      module: 'export default function C() { return "ok"; }',
      file_id: "canvas-r-v1",
      updated_at: createdAt,
      live_consent: "none",
    },
  ];
  const baseRoutine: RoutineView = {
    skipped: [],
    id: "weekly-rev",
    name: "Weekly pipeline",
    instruction: "Refresh weekly review",
    trigger: { kind: "schedule", cron: "0 9 * * 1", timezone: "UTC" },
    timezone: "UTC",
    enabled: true,
    next_at: createdAt + 3600,
    runs: [],
    linked_canvases: [],
  };
  engine.routines.set("weekly-rev", baseRoutine);

  const { user } = await openMainWindow({ engine });
  await railTo(user, "Routines");
  await screen.findByText("Weekly pipeline");
  expect(screen.queryByRole("button", { name: "Open in Make" })).toBeNull();

  // Structural sharing after refetch from linked_canvases: [] -> populated keeps linkedCanvases.
  engine.routines.set("weekly-rev", {
    ...baseRoutine,
    linked_canvases: [
      {
        canvas_id: "c-weekly",
        file_id: "canvas-r-v1",
        title: "Weekly review",
        last_updated_at: createdAt,
      },
    ],
  });
  await act(async () => {
    engine.pages.changed(["routines"]);
  });

  const openBtns = await screen.findAllByRole("button", {
    name: "Open in Make",
  });
  expect(openBtns.length).toBeGreaterThanOrEqual(1);
  await user.click(openBtns[0] as HTMLElement);
  await screen.findByRole("heading", { level: 1, name: "Weekly review" });
  expect(document.querySelector('[data-piece-open="of:c-weekly"]')).not.toBeNull();

  await railTo(user, "Routines");
  await user.click(await screen.findByRole("button", { name: "Weekly pipeline" }));
  const sheet = await screen.findByRole("dialog", { name: "Weekly pipeline" });
  expect(within(sheet).getByText("Weekly review")).toBeVisible();
  await user.click(within(sheet).getByRole("button", { name: "Open in Make" }));
  await screen.findByRole("heading", { level: 1, name: "Weekly review" });
  expect(document.querySelector('[data-piece-open="of:c-weekly"]')).not.toBeNull();
});
