// The one microphone prompt: onboarding's Allow and a meeting about to record asking at the same
// moment show macOS's prompt once (live 2026-11-06 two showed, and only the first answer counted;
// Cap's permissions.rs shares one pending request the same way).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const asked = vi.hoisted(() => ({
  prompts: 0,
  answer: null as ((allowed: boolean) => void) | null,
}));

vi.mock("electron", () => ({
  systemPreferences: {
    getMediaAccessStatus: () => "not-determined",
    askForMediaAccess: () =>
      new Promise<boolean>((resolve) => {
        asked.prompts += 1;
        asked.answer = resolve;
      }),
  },
}));

const { askMicrophone } = await import("../../src/main/mic-ask");

describe("the microphone prompt", () => {
  const platform = process.platform;
  beforeEach(() => {
    Object.defineProperty(process, "platform", { value: "darwin" });
    asked.prompts = 0;
  });
  afterEach(() => Object.defineProperty(process, "platform", { value: platform }));

  it("shows once while it is up: a second ask joins it and gets the same answer", async () => {
    const onboarding = askMicrophone();
    const meeting = askMicrophone();

    asked.answer?.(true);

    await expect(onboarding).resolves.toBe(true);
    await expect(meeting).resolves.toBe(true);
    expect(asked.prompts).toBe(1);
  });

  it("an ask after the answer is a new one", async () => {
    const first = askMicrophone();
    asked.answer?.(false);
    await first;

    const second = askMicrophone();

    expect(asked.prompts).toBe(2);
    // Answered, so no ask is left up for the next test to join.
    asked.answer?.(false);
    await second;
  });
});
