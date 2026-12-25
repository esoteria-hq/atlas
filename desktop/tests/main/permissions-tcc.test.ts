import { describe, expect, it, vi } from "vitest";
import { tccServicesFor } from "../../src/main/permissions";

vi.mock("electron", () => ({
  app: { isPackaged: false, getAppPath: () => "" },
  shell: { openExternal: async () => undefined },
}));

describe("macOS Accessibility and PostEvent TCC handling", () => {
  it("clears both Accessibility and PostEvent when resetting a stale Accessibility switch", () => {
    expect(tccServicesFor("accessibility")).toEqual(["Accessibility", "PostEvent"]);
    expect(tccServicesFor("input_monitoring")).toEqual(["ListenEvent"]);
    expect(tccServicesFor("screen_recording")).toEqual(["ScreenCapture"]);
    expect(tccServicesFor("meeting_audio")).toEqual(["AudioCapture"]);
    expect(tccServicesFor("full_disk_access")).toEqual(["SystemPolicyAllFiles"]);
  });
});
