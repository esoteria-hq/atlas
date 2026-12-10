// Dictate & Compose P0.5 + P0.6: Linux capsule clickability and Linux mic/tray readiness.
import { describe, expect, it } from "vitest";
import type { CapsuleView } from "../../src/preload/bridge";
import { capsuleMouseMode } from "../../src/main/capsule";
import { microphoneAllowed } from "../../src/main/mic-ask";
import { trayStatus, type TrayState } from "../../src/main/tray";
import { defaultKeys } from "../../src/shared/keys";
import { HEALTHY } from "../../src/shared/key-health";

describe("Linux capsule mouse mode (P0.5)", () => {
  it("never sets click-through forward mode on pressable views on Linux", () => {
    const pressableViews: readonly CapsuleView[] = [
      { kind: "questions", lead: "Which one?", questions: [], line: null },
      { kind: "answer", text: "Done", insertable: false, line: null },
      { kind: "notice", text: "Needs mic", act: { label: "Open Settings", does: "mic-settings" } },
    ];

    for (const view of pressableViews) {
      expect(capsuleMouseMode(view, true, "linux")).toBe("accept");
      expect(capsuleMouseMode(view, false, "linux")).toBe("accept");
      expect(capsuleMouseMode(view, true, "darwin")).toBe("forward");
      expect(capsuleMouseMode(view, true, "win32")).toBe("forward");
    }

    expect(capsuleMouseMode({ kind: "listening", bead: true }, true, "linux")).toBe("ignore");
    expect(capsuleMouseMode({ kind: "working", going: true, line: null }, true, "linux")).toBe(
      "ignore",
    );
    expect(capsuleMouseMode({ kind: "notice", text: "Copied." }, true, "linux")).toBe("ignore");
  });
});

describe("Linux microphone and tray readiness (P0.6)", () => {
  it("treats unknown microphone status as allowed on Linux but blocked on macOS", () => {
    expect(microphoneAllowed("unknown", "linux")).toBe(true);
    expect(microphoneAllowed("granted", "linux")).toBe(true);
    expect(microphoneAllowed("denied", "linux")).toBe(false);
    expect(microphoneAllowed("restricted", "linux")).toBe(false);
    expect(microphoneAllowed("unknown", "darwin")).toBe(false);
    expect(microphoneAllowed("granted", "darwin")).toBe(true);
    expect(microphoneAllowed("denied", "win32")).toBe(false);
    expect(microphoneAllowed("granted", "win32")).toBe(true);
  });

  it("shows ready status on Linux instead of Mic blocked or Keys unavailable", () => {
    const state: TrayState = {
      onboarded: true,
      keysReady: true,
      micAllowed: microphoneAllowed("unknown", "linux"),
      connection: "open",
      reach: "open",
      dictate: "idle",
      compose: "idle",
      keys: defaultKeys("linux"),
      keysHealth: HEALTHY,
      meeting: { state: "idle" },
      update: {
        current: "0.1.11",
        latest: null,
        available: false,
        tooOld: false,
        checks: false,
        canUpdate: false,
        phase: "idle",
      },
    };
    expect(trayStatus(state)).toBe("Atlas · Connected");
  });
});
