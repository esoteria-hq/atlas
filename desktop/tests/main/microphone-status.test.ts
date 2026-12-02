// The microphone's switch where Electron has no call to read it (Linux, the verify container):
// "unknown", never a throw. The tray asked at start and the main process logged an unhandled
// rejection on every Linux run (2026-11-09).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("electron", () => ({ systemPreferences: {} }));

const { askMicrophone, microphoneStatus } = await import("../../src/main/mic-ask");

describe("the microphone on Linux", () => {
  const platform = process.platform;
  beforeEach(() => Object.defineProperty(process, "platform", { value: "linux" }));
  afterEach(() => Object.defineProperty(process, "platform", { value: platform }));

  it("reads as unknown", () => {
    expect(microphoneStatus()).toBe("unknown");
  });

  it("is not allowed when asked, with no prompt to show", async () => {
    await expect(askMicrophone()).resolves.toBe(false);
  });
});
