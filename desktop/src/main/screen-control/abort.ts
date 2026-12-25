// Instant physical abort watcher for foreground screen control: arms a dedicated GlobalKey chord
// (CommandOrControl+Shift+Escape, NEVER bare Escape) and handles physical user mouse/keyboard
// input from atlas-helper (ignoring synthetic events and pointer jitter below 24 px).
import type { HelperReply } from "../helper/protocol";
import type { KeyPort } from "../global-key";

export const ABORT_CHORD = "CommandOrControl+Shift+Escape";
const WINDOWS_ABORT_CHORD = "Control+Alt+Escape";
export const PHYSICAL_MOVE_THRESHOLD_PX = 24;

/** Global emergency-stop chord: Windows reserves Ctrl+Shift+Esc for Task Manager. */
export function abortChordFor(platform: string): string {
  return platform === "win32" ? WINDOWS_ABORT_CHORD : ABORT_CHORD;
}

export type PhysicalInputEvent =
  | { kind: "move"; x: number; y: number; synthetic?: boolean }
  | { kind: "click"; x: number; y: number; synthetic?: boolean }
  | { kind: "drag"; x?: number; y?: number; synthetic?: boolean }
  | { kind: "scroll"; synthetic?: boolean }
  | { kind: "watch_lost" }
  | { kind: "key"; key?: string; synthetic?: boolean };

interface ScreenAbortWatcherPorts {
  chord: KeyPort;
  onAbort: (reason: "hotkey" | "physical_input" | "disconnect") => void;
  setPhysicalWatch: (on: boolean) => Promise<HelperReply>;
}

export class ScreenAbortWatcher {
  private chordArmed = false;
  private physical: Promise<HelperReply> | null = null;
  private anchor: { x: number; y: number } | null = null;

  constructor(private readonly ports: ScreenAbortWatcherPorts) {}

  get armed(): boolean {
    return this.chordArmed;
  }

  get watching(): Promise<HelperReply> | null {
    return this.physical;
  }

  /** Arm the global abort chord and optionally watch physical mouse/keyboard input. */
  arm(options: { physical: boolean; anchor?: { x: number; y: number } | null }): void {
    if (!this.chordArmed) {
      this.chordArmed = true;
      this.ports.chord.arm(() => this.ports.onAbort("hotkey"));
    }
    this.anchor = options.anchor ? { x: options.anchor.x, y: options.anchor.y } : null;
    if (options.physical) {
      this.physical ??= this.ports.setPhysicalWatch(true);
    } else this.stopWatching();
  }

  private stopWatching(): void {
    if (!this.physical) return;
    this.physical = null;
    void this.ports.setPhysicalWatch(false);
  }

  disarm(): void {
    if (this.chordArmed) {
      this.chordArmed = false;
      this.ports.chord.disarm();
    }
    this.stopWatching();
    this.anchor = null;
  }

  /** Update pointer baseline after Atlas itself moves or clicks synthetically. */
  noteSyntheticPointer(x: number, y: number): void {
    this.anchor = { x, y };
  }

  /** Inspect an input event reported by atlas-helper; returns true if it triggered an abort. */
  handleInput(event: PhysicalInputEvent): boolean {
    if (!this.physical) return false;
    if (event.kind === "watch_lost") {
      this.ports.onAbort("disconnect");
      return true;
    }
    if (event.synthetic === true) {
      if (event.kind === "move" || event.kind === "click" || event.kind === "drag") {
        const { x, y } = event;
        if (x !== undefined && y !== undefined) this.anchor = { x, y };
      }
      return false;
    }
    if (event.kind !== "move") {
      this.ports.onAbort("physical_input");
      return true;
    }
    if (this.anchor === null) {
      this.anchor = { x: event.x, y: event.y };
      return false;
    }
    const distance = Math.hypot(event.x - this.anchor.x, event.y - this.anchor.y);
    if (distance < PHYSICAL_MOVE_THRESHOLD_PX) return false;
    this.ports.onAbort("physical_input");
    return true;
  }
}
