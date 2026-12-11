// Foreground full-desktop screen lease lifecycle, active border, resting Capsule Stop pill,
// global abort chord (CommandOrControl+Shift+Escape, never bare Escape), physical input threshold
// (<24px vs >=24px), and suspension on approval card open.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ScreenAbortReason } from "../../src/contract/generated";
import type { CapsuleView } from "../../src/preload/bridge";
import { GlobalKey, type Shortcuts } from "../../src/main/global-key";
import { ScreenControlController } from "../../src/main/screen-control";
import {
  ABORT_CHORD,
  abortChordFor,
  PHYSICAL_MOVE_THRESHOLD_PX,
  ScreenAbortWatcher,
} from "../../src/main/screen-control/abort";
import { type BorderWindow, ScreenControlBorder } from "../../src/main/screen-control/border";
import { DeviceRefused } from "../../src/main/device/asks";

vi.mock("electron", async () => (await import("./fake-capsule-electron")).electron);

function fakeShortcuts(): Shortcuts & {
  registered: Map<string, () => void>;
  trigger(accelerator: string): void;
} {
  const registered = new Map<string, () => void>();
  return {
    registered,
    register: (accelerator, callback) => {
      registered.set(accelerator, callback);
      return true;
    },
    unregister: (accelerator) => {
      registered.delete(accelerator);
    },
    trigger: (accelerator) => {
      registered.get(accelerator)?.();
    },
  };
}

function setup(platform = "darwin") {
  const shortcuts = fakeShortcuts();
  const key = new GlobalKey(abortChordFor(platform), shortcuts);
  const windows: (BorderWindow & { shown: boolean; destroyed: boolean })[] = [];
  const border = new ScreenControlBorder({
    displays: () => [{ x: 0, y: 0, width: 1440, height: 900 }],
    createWindow: () => {
      const win = {
        id: windows.length + 100,
        shown: false,
        destroyed: false,
        showInactive() {
          this.shown = true;
        },
        destroy() {
          this.destroyed = true;
        },
        isDestroyed() {
          return this.destroyed;
        },
      };
      windows.push(win);
      return win;
    },
  });
  const restingHistory: (CapsuleView | null)[] = [];
  const capsule = {
    rest: vi.fn((view: CapsuleView | null) => {
      restingHistory.push(view);
    }),
  };
  const physicalWatches: boolean[] = [];
  const aborted: { leaseId: string; reason: ScreenAbortReason }[] = [];
  let abortRef: (reason: ScreenAbortReason) => void = () => undefined;
  const abortWatcher = new ScreenAbortWatcher({
    chord: key.port(),
    onAbort: (reason) => abortRef(reason),
    setPhysicalWatch: (on) => physicalWatches.push(on),
  });
  let clock = 1_700_000_000_000;
  const controller = new ScreenControlController({
    platform,
    border,
    capsule,
    abortWatcher,
    cursorPoint: () => ({ x: 500, y: 400 }),
    sendAborted: (leaseId, reason) => aborted.push({ leaseId, reason }),
    now: () => clock,
  });
  abortRef = (reason) => {
    controller.abort(reason);
  };
  return {
    controller,
    shortcuts,
    border,
    windows,
    capsule,
    restingHistory,
    physicalWatches,
    aborted,
    advanceClock: (ms: number) => {
      clock += ms;
      vi.advanceTimersByTime(ms);
    },
  };
}

describe("foreground screen-control lease, border, Stop pill, and instant abort", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("starts one lease, refuses overlapping leases, shows border and Stop pill, and ends cleanly", () => {
    const { controller, shortcuts, border, restingHistory, physicalWatches } = setup("darwin");

    const started = controller.leases.start({
      lease_id: "lease-1",
      task_id: "task-1",
      ttl_seconds: 300,
    });
    expect(started.active).toBe(true);
    expect(started.suspended).toBe(false);
    expect(controller.leases.isActive()).toBe(true);
    expect(border.shown).toBe(true);
    expect(restingHistory.at(-1)).toEqual({
      kind: "screen-control",
      shortcut: "⌘⇧Esc",
      suspended: false,
    });
    expect(shortcuts.registered.has("CommandOrControl+Shift+Escape")).toBe(true);
    expect(shortcuts.registered.has("Escape")).toBe(false);
    expect(physicalWatches.at(-1)).toBe(true);

    // Overlapping lease is refused while lease-1 is active.
    expect(() =>
      controller.leases.start({ lease_id: "lease-2", task_id: "task-2", ttl_seconds: 300 }),
    ).toThrow(DeviceRefused);

    const ended = controller.leases.end({ lease_id: "lease-1" });
    expect(ended).toEqual({ lease_id: "lease-1", ended: true });
    expect(controller.leases.isActive()).toBe(false);
    expect(controller.leases.currentLease()).toBeNull();
    expect(border.shown).toBe(false);
    expect(restingHistory.at(-1)).toBeNull();
    expect(shortcuts.registered.size).toBe(0);
    expect(physicalWatches.at(-1)).toBe(false);
  });

  it("auto-expires on TTL, clears border and Stop pill, and notifies engine with expired", () => {
    const { controller, border, restingHistory, aborted, advanceClock } = setup();

    controller.leases.start({ lease_id: "lease-ttl", task_id: "task-1", ttl_seconds: 10 });
    expect(controller.leases.isActive()).toBe(true);

    advanceClock(9_000);
    expect(controller.leases.isActive()).toBe(true);
    expect(aborted).toEqual([]);

    advanceClock(1_500);
    expect(controller.leases.isActive()).toBe(false);
    expect(border.shown).toBe(false);
    expect(restingHistory.at(-1)).toBeNull();
    expect(aborted).toEqual([{ leaseId: "lease-ttl", reason: "expired" }]);
  });

  it("aborts immediately on global chord CommandOrControl+Shift+Escape on Linux/macOS and Control+Alt+Escape on Windows (never bare Escape)", () => {
    const linux = setup("linux");

    linux.controller.leases.start({ lease_id: "lease-key", task_id: "task-1", ttl_seconds: 60 });
    expect(linux.restingHistory.at(-1)).toEqual({
      kind: "screen-control",
      shortcut: "Ctrl+Shift+Esc",
      suspended: false,
    });
    expect(linux.shortcuts.registered.has("Escape")).toBe(false);

    linux.shortcuts.trigger("CommandOrControl+Shift+Escape");

    expect(linux.controller.leases.isActive()).toBe(false);
    expect(linux.border.shown).toBe(false);
    expect(linux.restingHistory.at(-1)).toBeNull();
    expect(linux.aborted).toEqual([{ leaseId: "lease-key", reason: "hotkey" }]);

    const win = setup("win32");

    win.controller.leases.start({ lease_id: "lease-win", task_id: "task-2", ttl_seconds: 60 });
    expect(win.restingHistory.at(-1)).toEqual({
      kind: "screen-control",
      shortcut: "Ctrl+Alt+Esc",
      suspended: false,
    });
    expect(win.shortcuts.registered.has("Escape")).toBe(false);
    expect(win.shortcuts.registered.has("CommandOrControl+Shift+Escape")).toBe(false);

    win.shortcuts.trigger("Control+Alt+Escape");

    expect(win.controller.leases.isActive()).toBe(false);
    expect(win.border.shown).toBe(false);
    expect(win.restingHistory.at(-1)).toBeNull();
    expect(win.aborted).toEqual([{ leaseId: "lease-win", reason: "hotkey" }]);
  });

  it("ignores pointer jitter below 24px and synthetic input, but aborts immediately at >=24px or physical key/click", () => {
    const { controller, border, aborted } = setup();
    expect(PHYSICAL_MOVE_THRESHOLD_PX).toBe(24);

    controller.leases.start({ lease_id: "lease-phys", task_id: "task-1", ttl_seconds: 60 });

    // Synthetic movement updates the anchor and never aborts.
    expect(controller.handlePhysicalInput({ kind: "move", x: 600, y: 400, synthetic: true })).toBe(
      false,
    );
    expect(controller.handlePhysicalInput({ kind: "click", x: 600, y: 400, synthetic: true })).toBe(
      false,
    );
    expect(controller.handlePhysicalInput({ kind: "key", key: "a", synthetic: true })).toBe(false);

    // Small physical jitter (< 24 px from anchor 600, 400) is ignored.
    expect(controller.handlePhysicalInput({ kind: "move", x: 615, y: 410 })).toBe(false);
    expect(controller.handlePhysicalInput({ kind: "move", x: 623, y: 400 })).toBe(false);
    expect(controller.leases.isActive()).toBe(true);
    expect(aborted).toEqual([]);

    // Physical movement >= 24 px aborts immediately.
    expect(controller.handlePhysicalInput({ kind: "move", x: 625, y: 400 })).toBe(true);
    expect(controller.leases.isActive()).toBe(false);
    expect(border.shown).toBe(false);
    expect(aborted).toEqual([{ leaseId: "lease-phys", reason: "physical_input" }]);

    // Physical key press also aborts immediately.
    controller.leases.start({ lease_id: "lease-phys-key", task_id: "task-2", ttl_seconds: 60 });
    expect(controller.handlePhysicalInput({ kind: "key", key: "Escape" })).toBe(true);
    expect(aborted.at(-1)).toEqual({ leaseId: "lease-phys-key", reason: "physical_input" });
  });

  it("suspends on approval card open (pausing border and physical abort while keeping Stop/chord) and resumes cleanly", () => {
    const { controller, border, restingHistory, physicalWatches, shortcuts, aborted } = setup();

    controller.leases.start({ lease_id: "lease-susp", task_id: "task-1", ttl_seconds: 60 });
    expect(border.shown).toBe(true);
    expect(physicalWatches.at(-1)).toBe(true);

    const suspended = controller.leases.suspend({
      lease_id: "lease-susp",
      reason: "approval_card",
    });
    expect(suspended.suspended).toBe(true);
    expect(controller.leases.isActive()).toBe(false);
    expect(controller.leases.hasLease()).toBe(true);
    expect(border.shown).toBe(false);
    expect(physicalWatches.at(-1)).toBe(false);
    expect(restingHistory.at(-1)).toEqual({
      kind: "screen-control",
      shortcut: "⌘⇧Esc",
      suspended: true,
    });
    // User moving mouse to click Allow/Deny on the approval card does not abort while suspended.
    expect(controller.handlePhysicalInput({ kind: "move", x: 900, y: 800 })).toBe(false);
    expect(aborted).toEqual([]);
    // Global chord still remains armed while suspended.
    expect(shortcuts.registered.has(ABORT_CHORD)).toBe(true);

    const resumed = controller.leases.resume({ lease_id: "lease-susp" });
    expect(resumed.suspended).toBe(false);
    expect(controller.leases.isActive()).toBe(true);
    expect(border.shown).toBe(true);
    expect(physicalWatches.at(-1)).toBe(true);
  });

  it("aborts on disconnect and refuses subsequent resume with user_aborted", () => {
    const { controller, aborted } = setup();

    controller.leases.start({ lease_id: "lease-disc", task_id: "task-1", ttl_seconds: 60 });
    controller.onDisconnect();

    expect(aborted).toEqual([{ leaseId: "lease-disc", reason: "disconnect" }]);
    expect(() => controller.leases.resume({ lease_id: "lease-disc" })).toThrow(DeviceRefused);
  });

  it("capsule Stop pill is unprompted-exempt only while resting for an active lease", async () => {
    const { CapsuleWindow } = await import("../../src/main/capsule");
    const { made } = await import("./fake-capsule-electron");
    const capsule = new CapsuleWindow({ platform: "darwin" });
    capsule.open();
    capsule.rendererReady();
    const win = made.at(-1);
    if (!win) throw new Error("no capsule window");

    // Without an active resting lease, unprompted screen-control view is dropped.
    capsule.show({ kind: "screen-control", shortcut: "⌘⇧Esc", suspended: false });
    expect(capsule.inspect().view).toBe("hidden");

    // With an active lease resting, it opens unprompted and clears when rest(null) is called.
    capsule.rest({ kind: "screen-control", shortcut: "⌘⇧Esc", suspended: false });
    expect(capsule.inspect().view).toBe("screen-control");

    capsule.rest(null);
    expect(capsule.inspect().view).toBe("hidden");
  });
});
