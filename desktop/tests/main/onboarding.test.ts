// What main tells the window about onboarding and permissions, over this computer's remembered
// state.
import { describe, expect, it, vi } from "vitest";
import type { GrantStates } from "../../src/preload/bridge";
import type { DesktopState } from "../../src/main/desktop-state";
import type { GrantPorts } from "../../src/main/grants";
import {
  createOnboarding,
  initialLapseDelayMs,
  LAPSE_CHECK_MS,
  LOGIN_LAPSE_CHECK_MS,
} from "../../src/main/onboarding";

vi.mock("electron", () => ({ app: { on: () => undefined }, ipcMain: { handle: () => undefined } }));
vi.mock("../../src/main/windows", () => ({ showLostGrants: () => undefined }));

function computer(remembered: DesktopState, now: GrantStates) {
  let state = remembered;
  const shown: string[] = [];
  const onboarded = vi.fn();
  const grants: GrantPorts = {
    platform: "darwin",
    micStatus: () => (now.mic === "prompt" ? "not-determined" : now.mic),
    askMic: async () => undefined,
    helper: { grants: async () => null, restart: () => undefined },
    grantsNow: async () => ({
      accessibility: now.accessibility === "granted",
      input_monitoring: now.input_monitoring === "granted",
      screen_recording: now.screen_recording === "granted",
      meeting_audio: now.meeting_audio === "granted" ? "granted" : "not_asked",
      automation: {
        "com.apple.systemevents": now.browser_calls === "granted" ? "granted" : "not_asked",
      },
    }),
    openExternal: async () => undefined,
    clearSwitch: async () => undefined,
    fullDiskAccess: () => (now.full_disk_access === "granted" ? "granted" : "prompt"),
    folders: { state: async () => now.folders, ask: async () => undefined },
    wait: async () => undefined,
    startSystemEvents: async () => undefined,
    askAutomation: async () => undefined,
    readOff: new Set(),
  };
  const onboarding = createOnboarding({
    grants,
    state: { read: () => state, write: (next) => (state = next) },
    onOnboarded: onboarded,
    showLostGrants: () => shown.push("Let Atlas back in"),
  });
  return { onboarding, ports: grants, state: () => state, shown, onboarded };
}

const ALLOWED: GrantStates = {
  mic: "granted",
  accessibility: "granted",
  input_monitoring: "granted",
  screen_recording: "granted",
  meeting_audio: "granted",
  browser_calls: "granted",
  folders: "granted",
  full_disk_access: "granted",
};

describe("onboarding, on main", () => {
  it("keeps a confirmed Screen Recording denial when a fresh read cannot answer", async () => {
    const mac = computer({ onboarded: true, grantsSeen: ["screen_recording"] }, ALLOWED);
    const restored = mac.ports.grantsNow;
    mac.ports.grantsNow = async () => null;
    mac.onboarding.observeScreenRecording({ allowed: false, source: "capture" });

    await mac.onboarding.checkForLost();
    expect(mac.onboarding.lost()).toEqual(["screen_recording"]);
    expect((await mac.onboarding.grants(["screen_recording"])).screen_recording).toBe("prompt");
    expect(mac.shown).toHaveLength(1);

    mac.ports.grantsNow = restored;
    await mac.onboarding.checkForLost();
    expect(mac.onboarding.lost()).toEqual([]);
  });

  it.each([true, false])("keeps the newer fresh Screen Recording answer %s", async (allowed) => {
    const mac = computer({ onboarded: true, grantsSeen: ["screen_recording"] }, ALLOWED);
    const now = await mac.ports.grantsNow([]);
    if (!now) throw new Error("Fixture permissions must be known");
    let finish: (allowed: boolean) => void = () => undefined;
    const first = new Promise<Awaited<ReturnType<GrantPorts["grantsNow"]>>>((resolve) => {
      finish = (allowed) => resolve({ ...now, screen_recording: allowed });
    });
    mac.ports.grantsNow = vi
      .fn<GrantPorts["grantsNow"]>()
      .mockReturnValueOnce(first)
      .mockResolvedValue({ ...now, screen_recording: allowed });

    const older = mac.onboarding.checkForLost();
    await mac.onboarding.checkForLost();
    expect(mac.onboarding.lost()).toEqual(allowed ? [] : ["screen_recording"]);
    finish(!allowed);
    await older;
    expect(mac.onboarding.lost()).toEqual(allowed ? [] : ["screen_recording"]);
  });

  it("Not now dismisses a confirmed denial even while the fresh helper is unavailable", async () => {
    const mac = computer({ onboarded: true, grantsSeen: ["screen_recording"] }, ALLOWED);
    mac.ports.grantsNow = async () => null;
    mac.onboarding.observeScreenRecording({ allowed: false, source: "capture" });
    await mac.onboarding.letLostGo();
    await mac.onboarding.checkForLost();
    mac.onboarding.observeScreenRecording({ allowed: false, source: "capture" });

    expect(mac.onboarding.lost()).toEqual([]);
    expect(mac.state().grantsSeen).not.toContain("screen_recording");
    expect(mac.shown).toHaveLength(1);
  });

  it("a permissions read already in flight cannot overwrite a newer capture observation", async () => {
    const mac = computer({ onboarded: true, grantsSeen: ["screen_recording"] }, ALLOWED);
    const staleAllowed = mac.onboarding.checkForLost();
    mac.onboarding.observeScreenRecording({ allowed: false, source: "capture" });
    await staleAllowed;
    expect(mac.onboarding.lost()).toEqual(["screen_recording"]);
    expect(mac.shown).toHaveLength(1);
    const denied = computer(
      { onboarded: true, grantsSeen: ["screen_recording"] },
      { ...ALLOWED, screen_recording: "prompt" },
    );
    const staleDenied = denied.onboarding.checkForLost();
    denied.onboarding.observeScreenRecording({ allowed: true, source: "capture" });
    await staleDenied;
    expect(denied.onboarding.lost()).toEqual([]);
    expect(denied.shown).toHaveLength(0);
  });

  it("notices a key-down lapse once, lets Not now go, and notices a later revocation", async () => {
    const now = { ...ALLOWED, screen_recording: "prompt" as const };
    const mac = computer({ onboarded: true, grantsSeen: ["screen_recording"] }, now);
    mac.onboarding.observeScreenRecording({ allowed: false, source: "preflight" });
    mac.onboarding.observeScreenRecording({ allowed: false, source: "preflight" });
    expect(mac.shown).toHaveLength(1);
    expect(mac.onboarding.lost()).toEqual(["screen_recording"]);
    await mac.onboarding.letLostGo();
    mac.onboarding.observeScreenRecording({ allowed: false, source: "preflight" });
    expect(mac.shown).toHaveLength(1);
    mac.onboarding.observeScreenRecording({ allowed: true, source: "capture" });
    mac.onboarding.observeScreenRecording({ allowed: false, source: "capture" });
    expect(mac.shown).toHaveLength(2);
  });

  it("a failed capture wins over cached true preflights until a capture succeeds", () => {
    const mac = computer({ onboarded: true, grantsSeen: ["screen_recording"] }, ALLOWED);
    mac.onboarding.observeScreenRecording({ allowed: false, source: "capture" });
    mac.onboarding.observeScreenRecording({ allowed: false, source: "preflight" });
    mac.onboarding.observeScreenRecording({ allowed: true, source: "preflight" });
    expect(mac.onboarding.lost()).toEqual(["screen_recording"]);
    expect(mac.shown).toHaveLength(1);
    mac.onboarding.observeScreenRecording({ allowed: true, source: "capture" });
    expect(mac.onboarding.lost()).toEqual([]);
    mac.onboarding.observeScreenRecording({ allowed: false, source: "preflight" });
    expect(mac.shown).toHaveLength(2);
  });

  it("remembers each permission it reads allowed", async () => {
    const mac = computer(
      { onboarded: false, grantsSeen: [] },
      { ...ALLOWED, accessibility: "prompt", screen_recording: "prompt" },
    );
    await mac.onboarding.grants();
    expect(mac.state().grantsSeen).toEqual([
      "mic",
      "input_monitoring",
      "meeting_audio",
      "browser_calls",
      "folders",
      "full_disk_access",
    ]);
  });

  it("finishes once: remembered, and Dictate started the one time", () => {
    const mac = computer({ onboarded: false, grantsSeen: [] }, ALLOWED);
    mac.onboarding.finish();
    mac.onboarding.finish();
    expect(mac.state().onboarded).toBe(true);
    expect(mac.onboarding.isFinished()).toBe(true);
    expect(mac.onboarded).toHaveBeenCalledOnce();
  });

  it("at launch, opens Let Atlas back in for a permission macOS took away", async () => {
    const mac = computer(
      { onboarded: true, grantsSeen: ["mic", "accessibility", "input_monitoring"] },
      { ...ALLOWED, accessibility: "prompt", screen_recording: "prompt" },
    );
    await mac.onboarding.checkForLost();
    expect(mac.shown).toEqual(["Let Atlas back in"]);
    expect(mac.onboarding.lost()).toEqual(["accessibility"]);
  });

  it("a lost permission stays lost, launch after launch, until it is back on", async () => {
    const now: GrantStates = { ...ALLOWED, accessibility: "prompt", screen_recording: "prompt" };
    const remembered: DesktopState = {
      onboarded: true,
      grantsSeen: ["mic", "accessibility", "screen_recording"],
    };
    const first = computer(remembered, now);
    await first.onboarding.checkForLost();

    const reopened = computer(first.state(), { ...now, accessibility: "granted" });
    await reopened.onboarding.checkForLost();

    expect(reopened.onboarding.lost()).toEqual(["screen_recording"]);
    expect(reopened.shown).toEqual(["Let Atlas back in"]);
  });

  it("Not now lets the ones still off go: they aren't brought up again", async () => {
    const mac = computer(
      { onboarded: true, grantsSeen: ["mic", "accessibility"] },
      { ...ALLOWED, accessibility: "prompt", screen_recording: "prompt" },
    );
    await mac.onboarding.checkForLost();

    await mac.onboarding.letLostGo();

    expect(mac.onboarding.lost()).toEqual([]);
    expect(mac.state().grantsSeen).not.toContain("accessibility");
    const next = computer(mac.state(), { ...ALLOWED, accessibility: "prompt" });
    await next.onboarding.checkForLost();
    expect(next.shown).toEqual([]);
  });

  it("a state this computer can't save never stops a read or a finish", async () => {
    const mac = computer({ onboarded: false, grantsSeen: [] }, ALLOWED);
    const broken = createOnboarding({
      grants: mac.ports,
      state: {
        read: () => ({ onboarded: false, grantsSeen: [] }),
        write: () => {
          throw new Error("disk full");
        },
      },
      onOnboarded: mac.onboarded,
      showLostGrants: () => undefined,
    });

    expect(await broken.grants()).toEqual(ALLOWED);
    broken.finish();
    expect(broken.isFinished()).toBe(true);
    expect(mac.onboarded).toHaveBeenCalledOnce();
  });

  it("ignores a transient single-read lapse of Accessibility and Input Monitoring that recovers on confirmation", async () => {
    const mac = computer(
      { onboarded: true, grantsSeen: ["mic", "accessibility", "input_monitoring"] },
      ALLOWED,
    );
    const waits: number[] = [];
    mac.ports.wait = async (ms) => {
      waits.push(ms);
    };
    const helperRestarts = vi.fn();
    mac.ports.helper.restart = helperRestarts;
    const base = await mac.ports.grantsNow([]);
    if (!base) throw new Error("Fixture permissions must be known");
    mac.ports.grantsNow = vi
      .fn<GrantPorts["grantsNow"]>()
      .mockResolvedValueOnce({ ...base, accessibility: false, input_monitoring: false })
      .mockResolvedValueOnce({ ...base, accessibility: true, input_monitoring: true });

    await mac.onboarding.checkForLost();

    expect(waits).toHaveLength(1);
    expect(mac.shown).toEqual([]);
    expect(mac.onboarding.lost()).toEqual([]);
    expect(helperRestarts).toHaveBeenCalledOnce();
  });

  it("confirms a persistent lapse across two reads before opening Let Atlas back in", async () => {
    const mac = computer(
      { onboarded: true, grantsSeen: ["mic", "accessibility", "input_monitoring"] },
      { ...ALLOWED, accessibility: "prompt", input_monitoring: "prompt" },
    );
    const waits: number[] = [];
    mac.ports.wait = async (ms) => {
      waits.push(ms);
    };

    await mac.onboarding.checkForLost();

    expect(waits).toHaveLength(1);
    expect(mac.shown).toEqual(["Let Atlas back in"]);
    expect(mac.onboarding.lost()).toEqual(["accessibility", "input_monitoring"]);
  });

  it("defers the first lapse check longer when Atlas opened at Mac login", () => {
    expect(initialLapseDelayMs(false)).toBe(LAPSE_CHECK_MS);
    expect(initialLapseDelayMs(true)).toBe(LOGIN_LAPSE_CHECK_MS);
    expect(LOGIN_LAPSE_CHECK_MS).toBeGreaterThan(LAPSE_CHECK_MS);
  });

  it("checks nothing before onboarding finished", async () => {
    const mac = computer({ onboarded: false, grantsSeen: ["mic"] }, { ...ALLOWED, mic: "denied" });
    await mac.onboarding.checkForLost();
    expect(mac.shown).toEqual([]);
  });

  it("restarts the helper without alerting when a live Accessibility denial contradicts a fresh granted read", async () => {
    const mac = computer({ onboarded: true, grantsSeen: ["accessibility"] }, ALLOWED);
    const restarted = vi.fn();
    mac.ports.helper.restart = restarted;

    await mac.onboarding.observeAccessibilityDenied();

    expect(restarted).toHaveBeenCalledOnce();
    expect(mac.onboarding.lost()).toEqual([]);
    expect(mac.shown).toEqual([]);
  });

  it("alerts Let Atlas back in when a live Accessibility denial is confirmed by a fresh read", async () => {
    const mac = computer(
      { onboarded: true, grantsSeen: ["accessibility"] },
      { ...ALLOWED, accessibility: "prompt" },
    );
    const restarted = vi.fn();
    mac.ports.helper.restart = restarted;

    const fresh = vi.spyOn(mac.ports, "grantsNow");
    const ask = vi.spyOn(mac.ports.helper, "grants");
    const settings = vi.spyOn(mac.ports, "openExternal");
    const reset = vi.spyOn(mac.ports, "clearSwitch");
    await mac.onboarding.observeAccessibilityDenied();

    expect(fresh).toHaveBeenCalledTimes(2);
    expect(ask).not.toHaveBeenCalled();
    expect(settings).not.toHaveBeenCalled();
    expect(reset).not.toHaveBeenCalled();
    expect(restarted).not.toHaveBeenCalled();
    expect(mac.onboarding.lost()).toEqual(["accessibility"]);
    expect(mac.shown).toEqual(["Let Atlas back in"]);
  });

  it("does not open Let Atlas back in when the user opens a second browser never asked during onboarding", async () => {
    const mac = computer({ onboarded: true, grantsSeen: ["browser_calls"] }, ALLOWED);
    const base = await mac.ports.grantsNow([]);
    if (!base) throw new Error("Fixture permissions must be known");
    mac.ports.grantsNow = async () => ({
      ...base,
      automation: {
        "com.apple.systemevents": "granted",
        "com.google.Chrome": "granted",
        "com.apple.Safari": "not_asked",
      },
    });

    await mac.onboarding.checkForLost();

    expect(mac.shown).toEqual([]);
    expect(mac.onboarding.lost()).toEqual([]);
    expect(mac.state().automationSeen).toEqual(["com.apple.systemevents", "com.google.Chrome"]);
  });

  it("opens Let Atlas back in when a previously granted browser loses Automation, and Not now lets only that browser go", async () => {
    const mac = computer(
      {
        onboarded: true,
        grantsSeen: ["browser_calls"],
        automationSeen: ["com.apple.systemevents", "com.google.Chrome"],
      },
      ALLOWED,
    );
    const waits: number[] = [];
    mac.ports.wait = async (ms) => {
      waits.push(ms);
    };
    const base = await mac.ports.grantsNow([]);
    if (!base) throw new Error("Fixture permissions must be known");
    mac.ports.grantsNow = async () => ({
      ...base,
      automation: {
        "com.apple.systemevents": "granted",
        "com.google.Chrome": "denied",
      },
    });

    await mac.onboarding.checkForLost();

    expect(waits).toHaveLength(1);
    expect(mac.shown).toEqual(["Let Atlas back in"]);
    expect(mac.onboarding.lost()).toEqual(["browser_calls"]);

    await mac.onboarding.letLostGo();
    expect(mac.onboarding.lost()).toEqual([]);
    expect(mac.state().grantsSeen).toContain("browser_calls");
    expect(mac.state().automationSeen).toEqual(["com.apple.systemevents"]);

    await mac.onboarding.checkForLost();
    expect(mac.shown).toEqual(["Let Atlas back in"]);
  });

  it("ignores a transient single-read lapse of System Events that recovers on confirmation", async () => {
    const mac = computer({ onboarded: true, grantsSeen: ["browser_calls"] }, ALLOWED);
    const waits: number[] = [];
    mac.ports.wait = async (ms) => {
      waits.push(ms);
    };
    const base = await mac.ports.grantsNow([]);
    if (!base) throw new Error("Fixture permissions must be known");
    mac.ports.grantsNow = vi
      .fn<GrantPorts["grantsNow"]>()
      .mockResolvedValueOnce({
        ...base,
        automation: { "com.apple.systemevents": "not_asked" },
      })
      .mockResolvedValueOnce({
        ...base,
        automation: { "com.apple.systemevents": "granted" },
      });

    await mac.onboarding.checkForLost();

    expect(waits).toHaveLength(1);
    expect(mac.shown).toEqual([]);
    expect(mac.onboarding.lost()).toEqual([]);
  });
});
