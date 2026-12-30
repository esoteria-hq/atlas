import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { FakeEngine } from "./fake-engine";
import { openMainWindow, reachAtlas } from "./open-main-window";

const sampleFile = (name: string) => new File(["hello world"], name, { type: "text/plain" });

describe("Launch-4 chat and markdown fixes", () => {
  it("enables Home AskBox Start for attachment-only messages", async () => {
    const engine = new FakeEngine();
    const { user } = await openMainWindow({ engine });
    reachAtlas();
    const input = await screen.findByLabelText("Files to attach");
    expect(screen.getByRole("button", { name: "Start" })).toBeDisabled();

    await user.upload(input, sampleFile("brief.txt"));
    const start = await screen.findByRole("button", { name: "Start" });
    expect(start).toBeEnabled();

    await user.click(start);
    const run = await engine.nextRun();
    expect(run.prompt).toBe("");
    const submitted = engine.requests.find((request) => request.method === "prompt.submit");
    expect(submitted?.params).toMatchObject({
      session_id: run.sessionId,
      file_ids: ["mf-1"],
    });
  });
});
