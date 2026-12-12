// The microphone's switch where Electron has no call to read it (Linux, the verify container).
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

  it("is allowed when asked on Linux because Linux has no OS-level mic permission gate", async () => {
    await expect(askMicrophone()).resolves.toBe(true);
  });
});
