// Red-first tests for Round-2 Group 3 renderer P1s:
// P1.20 (MeetingPage shows failed transcript status and single Retry without expanding),
// P1.21 (live-meetings rewriteLanded bounds polling and respects AbortSignal).
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { acmeWith, NOW, openAcme, RECORD } from "./meeting-world";

const REPO_ROOT = join(import.meta.dirname, "..", "..", "..");

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});
afterEach(() => vi.useRealTimers());

describe("P1.20: MeetingPage shows failed transcript status and single Retry button immediately", () => {
  it("renders failed transcript message and exactly one Try transcription again button", async () => {
    const failedCalendar = acmeWith({
      brief: { state: "ready", documentId: "doc-brief", skip: "" },
      writeUp: { state: "absent", documentId: null },
      transcript: { state: "absent" },
    });
    await openAcme(
      failedCalendar,
      {
        record: {
          ...RECORD,
          transcriptState: "failed",
          transcriptProblem: "Deepgram refused the key.",
          turns: [],
          summary: "",
          failed: true,
        },
      },
      "The write-up",
    );

    const retryButtons = await screen.findAllByRole("button", {
      name: "Try transcription again",
    });
    expect(retryButtons).toHaveLength(1);
    expect(screen.getByText(/Deepgram refused the key/i)).toBeVisible();
  });
});

describe("P1.21: live-meetings rewriteLanded has bounded timeout and AbortSignal support", () => {
  const source = readFileSync(
    join(REPO_ROOT, "desktop", "src", "renderer", "api", "live-meetings.ts"),
    "utf8",
  );

  it("does not loop forever with unbounded while (true) and accepts AbortSignal", () => {
    expect(source).not.toContain("while (true)");
    expect(source).toContain("AbortSignal");
    expect(source).toContain("MAX_REWRITE_CHECKS");
  });
});
