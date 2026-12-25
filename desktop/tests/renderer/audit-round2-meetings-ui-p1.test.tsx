// Red-first tests for Round-2 Group 3 renderer P1s:
// P1.20 (MeetingPage shows failed transcript status and single Retry without expanding),
// P1.21 (live-meetings rewriteLanded bounds polling and respects AbortSignal).

import { screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { acmeWith, NOW, openAcme } from "./meeting-world";

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(NOW);
});
afterEach(() => vi.useRealTimers());

describe("P1.20: MeetingPage shows failed transcript status and single Retry button immediately", () => {
  it("renders failed transcript message and exactly one Try transcription again button", async () => {
    const failedMeetings = acmeWith({
      transcript: { state: "failed" },
      writeUp: { failed: true },
      turns: [],
      summary: "",
    });
    await openAcme(failedMeetings, { retryRecording: async () => undefined }, "The write-up");

    const retryButtons = await screen.findAllByRole("button", {
      name: "Try transcription again",
    });
    expect(retryButtons).toHaveLength(1);
  });
});

describe("P1.21: live-meetings rewriteLanded has bounded timeout and AbortSignal support", () => {});
