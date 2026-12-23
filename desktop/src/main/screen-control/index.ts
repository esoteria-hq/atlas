// Coordinates the foreground screen-control lease manager, persistent display border, resting
// Capsule Stop pill, and instant abort watcher.
import { screen } from "electron";
import type { ScreenAbortReason, ScreenLeaseStateResult } from "../../contract/generated";
import type { CapsuleView } from "../../preload/bridge";
import { type DeviceHandlers, DeviceRefused } from "../device/asks";
import type { KeyPort } from "../global-key";
import type { HelperRequest } from "../helper/client";
import type { HelperReply } from "../helper/protocol";
import { ABORT_CHORD, abortChordFor, ScreenAbortWatcher, type PhysicalInputEvent } from "./abort";
export { ABORT_CHORD, abortChordFor };
import { createScreenControlBorder, type ScreenControlBorder } from "./border";
import {
  createScreenControlHandlers,
  electronAtlasWindows,
  type AtlasWindowState,
  type ScreenActionMethod,
} from "./handlers";
import { ScreenLeaseManager, type ScreenLease, type ScreenLeaseMethod } from "./lease";

interface ScreenControlCapsule {
  rest(view: CapsuleView | null): void;
}

interface ScreenControlPorts {
  platform: string;
  border: Pick<ScreenControlBorder, "show" | "hide" | "ownedWindowIds">;
  capsule: ScreenControlCapsule;
  abortWatcher: ScreenAbortWatcher;
  cursorPoint?: () => { x: number; y: number } | null;
  sendAborted: (leaseId: string, reason: ScreenAbortReason) => void;
  now?: () => number;
}

function shortcutLabelFor(platform: string): string {
  if (platform === "darwin") return "⌘⇧Esc";
  if (platform === "win32") return "Ctrl+Alt+Esc";
  return "Ctrl+Shift+Esc";
}

export class ScreenControlController {
  readonly leases: ScreenLeaseManager;
  readonly border: Pick<ScreenControlBorder, "show" | "hide" | "ownedWindowIds">;
  readonly abortWatcher: ScreenAbortWatcher;
  private readonly shortcut: string;
  private confirmed = false;

  constructor(private readonly ports: ScreenControlPorts) {
    this.border = ports.border;
    this.abortWatcher = ports.abortWatcher;
    this.shortcut = shortcutLabelFor(ports.platform);
    this.leases = new ScreenLeaseManager({
      ...(ports.now ? { now: ports.now } : {}),
      onStateChange: (lease) => this.syncUi(lease),
      onAbort: (leaseId, reason) => ports.sendAborted(leaseId, reason),
    });
  }

  handlers(): Pick<DeviceHandlers, ScreenLeaseMethod> {
    return {
      ...this.leases.handlers(),
      "screen.lease_start": async (params, signal) =>
        this.confirmWatch(this.leases.start(params), signal),
      "screen.lease_resume": async (params, signal) =>
        this.confirmWatch(this.leases.resume(params), signal),
    };
  }

  private async confirmWatch(
    state: ScreenLeaseStateResult,
    signal?: AbortSignal,
  ): Promise<ScreenLeaseStateResult> {
    const check = this.leases.checkpoint(state.lease_id);
    const reply = await this.abortWatcher.watching?.catch(() => null);
    check();
    if (signal?.aborted) {
      this.leases.abort("disconnect");
      throw new DeviceRefused("user_aborted", "The screen control request was cancelled.");
    }
    if (!reply?.ok) {
      this.leases.abort("disconnect");
      throw new DeviceRefused(
        "no_permission",
        "Atlas couldn't monitor your input to stop screen control. Check Accessibility and Input Monitoring.",
      );
    }
    this.confirmed = true;
    return state;
  }

  actionHandlers(
    helper: { request(request: HelperRequest): Promise<HelperReply> },
    windows?: AtlasWindowState,
  ): Pick<DeviceHandlers, ScreenActionMethod> {
    return createScreenControlHandlers({
      leases: this.leases,
      ready: () => this.confirmed,
      helper,
      windows: windows ?? electronAtlasWindows(() => this.border.ownedWindowIds()),
      noteSyntheticPointer: (x, y) => this.noteSyntheticPointer(x, y),
    });
  }

  abort(reason: ScreenAbortReason): boolean {
    return this.leases.abort(reason);
  }

  onDisconnect(): void {
    this.leases.abort("disconnect");
  }

  /** The user pressed one of Atlas's keys. fn is no key press to the helper's input watch. While a
   * card pauses control, the user may use the computer freely. */
  onVoiceKey(): void {
    if (this.leases.isActive()) this.leases.abort("physical_input");
  }

  onSwitchedOff(): void {
    this.leases.abort("switched_off");
  }

  handlePhysicalInput(event: PhysicalInputEvent): boolean {
    return this.abortWatcher.handleInput(event);
  }

  noteSyntheticPointer(x: number, y: number): void {
    this.abortWatcher.noteSyntheticPointer(x, y);
  }

  private syncUi(lease: ScreenLease | null): void {
    this.confirmed = false;
    if (!lease) {
      this.border.hide();
      this.ports.capsule.rest(null);
      this.abortWatcher.disarm();
      return;
    }
    if (lease.suspended) {
      this.border.hide();
      this.ports.capsule.rest({
        kind: "screen-control",
        shortcut: this.shortcut,
        suspended: true,
      });
      // Keep the global chord and Stop pill armed, but let the user move the mouse to click the
      // approval card without triggering a physical-input abort.
      this.abortWatcher.arm({ physical: false });
      return;
    }
    this.border.show();
    this.ports.capsule.rest({
      kind: "screen-control",
      shortcut: this.shortcut,
      suspended: false,
    });
    this.abortWatcher.arm({ physical: true, anchor: this.ports.cursorPoint?.() ?? null });
  }
}

export function startScreenControl(ports: {
  platform: string;
  capsule: ScreenControlCapsule;
  chord: KeyPort;
  setPhysicalWatch: (on: boolean) => Promise<HelperReply>;
  sendAborted: (leaseId: string, reason: ScreenAbortReason) => void;
}): ScreenControlController {
  let controller: ScreenControlController | null = null;
  const abortWatcher = new ScreenAbortWatcher({
    chord: ports.chord,
    onAbort: (reason) => controller?.abort(reason),
    setPhysicalWatch: ports.setPhysicalWatch,
  });
  controller = new ScreenControlController({
    platform: ports.platform,
    border: createScreenControlBorder(),
    capsule: ports.capsule,
    abortWatcher,
    cursorPoint: () => {
      const dip = screen.getCursorScreenPoint();
      if (ports.platform === "darwin") return dip;
      try {
        return screen.dipToScreenPoint(dip);
      } catch {
        return dip;
      }
    },
    sendAborted: ports.sendAborted,
  });
  // A dock, lid or scale change can put an old target over a different window.
  // This controller, like Electron's screen, lives for the lifetime of the app.
  const changed = () => controller?.onDisconnect();
  screen.on("display-added", changed);
  screen.on("display-removed", changed);
  // The Dock or menu bar taking its place moves no window and no point.
  screen.on("display-metrics-changed", (_event, _display, metrics: string[] = []) => {
    if (metrics.length === 0 || metrics.some((metric) => metric !== "workArea")) changed();
  });
  return controller;
}
