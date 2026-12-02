// System registration for ordinary voice chords, with tap fallback while the native helper is unavailable.
import type { Shortcuts } from "./global-key";
import type { HotKey, KeyEvent } from "./helper/protocol";

/** ⌥Space; Alt+Space opens every window's system menu on Windows, so Alt+Shift+Space there. */
export function composeAccelerator(platform: string): string {
  return platform === "win32" ? "Alt+Shift+Space" : "Alt+Space";
}

/** What the capsule says when another app (a launcher, say) already holds a key's chord. */
export function keyTaken(key: "Dictate" | "Compose", keyName: string): string {
  return `Another app uses ${keyName}, so ${key} can't. Change that app's shortcut, or choose another key in Settings`;
}

export interface KeyShortcutPorts {
  key: HotKey;
  shortcuts: Shortcuts;
  accelerator: string;
  /** Whether the helper's tap is hearing the keys now (it then reports the chord itself). */
  tapArmed: () => boolean;
  now: () => number;
  onKeyEvent: (event: KeyEvent) => void;
}

/** The system repeats a held shortcut; presses closer than this are the same press (old Atlas
 * door-router.ts). */
const REPEAT_MS = 350;

export class KeyShortcut {
  private lastPress = Number.NEGATIVE_INFINITY;
  private accelerator: string;
  private registered = false;

  constructor(private readonly ports: KeyShortcutPorts) {
    this.accelerator = ports.accelerator;
  }

  /** Takes the key from every app; false when another app already has it. */
  register(): boolean {
    this.registered = this.ports.shortcuts.register(this.accelerator, () => this.pressed());
    return this.registered;
  }

  unregister(): void {
    if (this.registered) this.ports.shortcuts.unregister(this.accelerator);
    this.registered = false;
  }

  /** Holds `accelerator` instead; false, still holding the old one, when another app has it. */
  rebind(accelerator: string): boolean {
    if (accelerator === this.accelerator && this.registered) return true;
    const was = this.accelerator;
    const held = this.registered;
    this.unregister();
    this.accelerator = accelerator;
    if (this.register()) return true;
    this.accelerator = was;
    if (held) this.register();
    return false;
  }

  private pressed(): void {
    if (this.ports.tapArmed()) return;
    const now = this.ports.now();
    if (now - this.lastPress < REPEAT_MS) return;
    this.lastPress = now;
    this.ports.onKeyEvent({ event: `${this.ports.key}.down` });
    this.ports.onKeyEvent({ event: `${this.ports.key}.up`, clean: true });
  }
}
