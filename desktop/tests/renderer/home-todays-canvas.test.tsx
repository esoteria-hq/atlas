// Deep-linking a Today Finding's Canvas artifact into Work ▸ Make.
import { screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ArtifactView } from "../../src/contract/generated";
import { routineRun } from "./fake-atlas-work";
import { FakeEngine } from "./fake-engine";
import { actOf, openMainWindow, railTo } from "./open-main-window";
import { minutesAgo, output } from "./home-today-world";

describe("Home Finding Canvas links", () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(2026, 10, 4, 12));
  });
  afterEach(() => vi.useRealTimers());

  it("opens a Finding's Canvas in Make from both its file row and its Open in Make footer button", async () => {
    const engine = new FakeEngine();
    const canvas: ArtifactView = {
      id: "canvas-home-v1",
      task_id: "canvas-run",
      session_id: "job-canvas-run",
      reply_id: null,
      name: "Q4 pipeline.canvas.tsx",
      kind: "canvas",
      media_type: "text/plain",
      size: 900,
      digest: "digest-home",
      created_at: Date.now() / 1000,
      version_of: "canvas-q4",
    };
    engine.publishedFiles.set(canvas.id, canvas);
    engine.canvases = [
      {
        canvas_id: "canvas-q4",
        title: "Q4 pipeline",
        version: 1,
        module: 'export default function C() { return "ok"; }',
        file_id: canvas.id,
        updated_at: canvas.created_at,
        live_consent: "none",
      },
    ];
    routineRun(engine, "canvas-run", "Weekly board", {
      title: "Pipeline board updated",
      communication: "Updated the live Q4 Canvas.",
      scheduled_at: minutesAgo(2),
      files: [canvas],
    });
    const { user } = await openMainWindow({ engine, served: { meetings: "engine" } });

    const region = await output();
    await user.click(
      await within(region).findByRole("button", { name: actOf("Pipeline board updated") }),
    );
    const openMakeBtn = await within(region).findByRole("button", { name: "Open in Make" });
    await user.click(openMakeBtn);

    await screen.findByRole("heading", { level: 1, name: "Q4 pipeline" });
    expect(document.querySelector('[data-piece-open="of:canvas-q4"]')).not.toBeNull();

    await railTo(user, "Home");
    const homeRegion = await output();
    await user.click(
      await within(homeRegion).findByRole("button", { name: actOf("Pipeline board updated") }),
    );
    const fileCard = await within(homeRegion).findByRole("group", {
      name: "Q4 pipeline.canvas.tsx",
    });
    await user.click(within(fileCard).getByRole("button", { name: "Open" }));
    await screen.findByRole("heading", { level: 1, name: "Q4 pipeline" });
    expect(document.querySelector('[data-piece-open="of:canvas-q4"]')).not.toBeNull();
  });
});
