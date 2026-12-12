// Tests for the floating macOS drag-to-allow permission coach controller, window anchoring,
// and direct integration with grants.askGrant.
import { describe, expect, it, vi } from "vitest";
import { askGrant, type GrantPorts } from "../../src/main/grants";
import {
  computeCoachBounds,
  createPermissionCoach,
  type PermissionCoachPorts,
} from "../../src/main/permission-coach/controller";
import type { CoachView } from "../../src/preload/permission-coach";
import type { GrantKey, GrantState, GrantStates } from "../../src/preload/bridge";

function makeStates(overrides: Partial<GrantStates> = {}): GrantStates {
  return {
    mic: "granted",
    accessibility: "prompt",
    input_monitoring: "prompt",
    screen_recording: "prompt",
    meeting_audio: "prompt",
    browser_calls: "prompt",
    folders: "prompt",
    full_disk_access: "prompt",
    ...overrides,
  };
}

function makePorts(initial: Partial<GrantStates> = {}) {
  let states = makeStates(initial);
  const views: CoachView[] = [];
  const opened: GrantKey[] = [];
  let hidden = 0;
  let focused = 0;
  let reopened = 0;
  let positioned = 0;
  const timers: { fn: () => void; ms: number; active: boolean }[] = [];

  const ports: PermissionCoachPorts = {
    platform: "darwin",
    appName: "Atlas",
    canDrag: () => true,
    readGrants: async (keys) => {
      const next = { ...states };
      for (const k of Object.keys(next) as GrantKey[]) {
        if (!keys.includes(k)) next[k] = "unknown";
      }
      return next;
    },
    openPane: async (key) => {
      opened.push(key);
    },
    show: (view) => {
      views.push(structuredClone(view));
    },
    hide: () => {
      hidden += 1;
    },
    position: async () => {
      positioned += 1;
    },
    focusMainWindow: () => {
      focused += 1;
    },
    reopen: () => {
      reopened += 1;
    },
    setTimeout: (fn, ms) => {
      const entry = { fn, ms, active: true };
      timers.push(entry);
      return () => {
        entry.active = false;
      };
    },
  };

  const flushNextTimer = async () => {
    const next = timers.find((t) => t.active);
    if (!next) return false;
    next.active = false;
    next.fn();
    await Promise.resolve();
    await Promise.resolve();
    return true;
  };

  return {
    ports,
    setState: (key: GrantKey, value: GrantState) => {
      states = { ...states, [key]: value };
    },
    views,
    opened,
    get hidden() {
      return hidden;
    },
    get focused() {
      return focused;
    },
    get reopened() {
      return reopened;
    },
    get positioned() {
      return positioned;
    },
    activeTimers: () => timers.filter((t) => t.active).length,
    flushNextTimer,
  };
}

describe("permission coach controller", () => {
  it("walks through ungranted switch permissions, auto-advances on grant, and focuses Atlas when done", async () => {
    const env = makePorts({
      accessibility: "prompt",
      input_monitoring: "granted",
      screen_recording: "prompt",
    });
    const coach = createPermissionCoach(env.ports);

    await coach.start(["accessibility", "input_monitoring", "screen_recording"]);

    expect(env.opened).toEqual(["accessibility"]);
    expect(env.views.at(-1)).toMatchObject({
      visible: true,
      index: 0,
      completed: false,
      justGranted: null,
      canDrag: true,
    });
    expect(env.views.at(-1)?.steps.map((s) => s.key)).toEqual([
      "accessibility",
      "screen_recording",
    ]);

    // User drags Atlas into Accessibility list.
    env.setState("accessibility", "granted");
    await env.flushNextTimer(); // poll detects grant
    expect(env.views.at(-1)?.justGranted).toBe("accessibility");

    await env.flushNextTimer(); // advance timer moves to screen_recording
    expect(env.opened).toEqual(["accessibility", "screen_recording"]);
    expect(env.views.at(-1)).toMatchObject({
      visible: true,
      index: 1,
      justGranted: null,
      completed: false,
    });

    // User drags Atlas into Screen Recording list.
    env.setState("screen_recording", "granted");
    await env.flushNextTimer(); // poll detects final grant
    expect(env.views.at(-1)?.completed).toBe(true);

    await env.flushNextTimer(); // finish timer hides pill and focuses Atlas
    expect(env.hidden).toBe(1);
    expect(env.focused).toBe(1);
    expect(env.activeTimers()).toBe(0);
  });

  it("supports skipping a step, dismissing cleanly, and reopening for Full Disk Access", async () => {
    const env = makePorts();
    const coach = createPermissionCoach(env.ports);

    await coach.start(["accessibility", "full_disk_access"]);
    expect(env.opened).toEqual(["accessibility"]);

    await coach.act({ kind: "next" });
    expect(env.opened).toEqual(["accessibility", "full_disk_access"]);
    const latest = env.views.at(-1);
    expect(latest?.steps[latest.index]?.reopens).toBe(true);

    await coach.act({ kind: "reopen" });
    expect(env.reopened).toBe(1);

    await coach.act({ kind: "dismiss" });
    expect(env.hidden).toBe(1);
    expect(env.activeTimers()).toBe(0);
  });

  it("anchors centered over System Settings' right-hand list pane near its bottom edge", () => {
    const placed = computeCoachBounds(
      { x: 100, y: 80, width: 720, height: 640 },
      { x: 0, y: 25, width: 1440, height: 875 },
      { width: 344, height: 156 },
    );
    // Sidebar is ~215px wide; right pane starts at x=315, width=505, center=567.5 -> left=396.
    expect(placed.x).toBeGreaterThanOrEqual(360);
    expect(placed.x).toBeLessThanOrEqual(430);
    // Near bottom of System Settings (y=80+640=720 -> pill bottom near 704 -> y near 548).
    expect(placed.y).toBeGreaterThanOrEqual(520);
    expect(placed.y).toBeLessThanOrEqual(570);

    const fallback = computeCoachBounds(
      null,
      { x: 0, y: 25, width: 1440, height: 875 },
      { width: 344, height: 156 },
    );
    expect(fallback.x).toBe(Math.round((1440 - 344) / 2));
    expect(fallback.y).toBe(25 + 875 - 156 - 32);
  });

  it("opens the floating coach directly from askGrant on macOS switch permissions", async () => {
    const coached: GrantKey[] = [];
    const openedExternal: string[] = [];
    const helperGrants = vi.fn(async () => null);
    const ports: GrantPorts = {
      platform: "darwin",
      micStatus: () => "granted",
      askMic: async () => undefined,
      helper: { grants: helperGrants, restart: () => undefined },
      grantsNow: async () => ({
        accessibility: false,
        input_monitoring: false,
        screen_recording: false,
        meeting_audio: "not_asked",
        automation: {},
      }),
      openExternal: async (url) => {
        openedExternal.push(url);
      },
      clearSwitch: async () => undefined,
      fullDiskAccess: () => "prompt",
      folders: { state: async () => "granted", ask: async () => undefined },
      wait: async () => undefined,
      startSystemEvents: async () => undefined,
      askAutomation: async () => undefined,
      readOff: new Set(),
      coach: async (key) => {
        coached.push(key);
      },
    };

    const result = await askGrant(ports, "accessibility");
    expect(result).toBe("prompt");
    expect(coached).toEqual(["accessibility"]);
    expect(helperGrants).not.toHaveBeenCalled();
    expect(openedExternal).toEqual([]);
  });
});
