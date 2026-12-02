// A listening key's gesture (Dictate's fn, the Compose chord): helper key events in, actions out.
//
// Held 180 ms or longer is push-to-talk (release finishes); released sooner is a tap that latches
// the take hands-free until the next press. A key the rep set to tap (old Atlas ADR-2153) has no
// hold: every clean release toggles, however long the press. `prepare` fires at key-down so the mic
// can open before the gesture is known; a press spoiled by another key (fn+arrow) is abandoned or
// cancelled.
import type { KeyMode } from "../shared/keys";
import type { HotKey, KeyEvent } from "./helper/protocol";

/** `prepare`'s `at`: when the key went down, on main's clock (`performance.now`), when known. */
export type GestureAction =
  | { kind: "prepare"; at?: number }
  | { kind: "abandon" }
  | { kind: "begin"; latched: boolean }
  | { kind: "finish" }
  | { kind: "cancel" };

const SOLO_HOLD_MS = 180;

type Phase = "idle" | "pressing" | "tainted" | "holding" | "latched" | "latched-pressing";

/** One key's gesture; events of any other key, and clicks, pass it by. */
export class KeyGesture {
  private phase: Phase = "idle";
  private holdTimer: ReturnType<typeof setTimeout> | undefined;
  private pressMode: KeyMode = "hold";

  constructor(
    private readonly key: HotKey,
    private readonly onAction: (action: GestureAction) => void,
  ) {}

  get mode(): KeyMode {
    return this.pressMode;
  }

  /** A change while the key is down drops that press; a latched take goes on. */
  set mode(next: KeyMode) {
    if (next === this.pressMode) return;
    this.pressMode = next;
    const was = this.phase;
    if (was !== "pressing" && was !== "holding" && was !== "tainted") return;
    this.reset();
    if (was !== "tainted") this.onAction({ kind: was === "holding" ? "cancel" : "abandon" });
  }

  /** The take ended some other way (Esc, a cap, a failure): forget any hold or latch. */
  reset(): void {
    clearTimeout(this.holdTimer);
    this.phase = "idle";
  }

  /** Input was interrupted: cancel a started take or release its prepared microphone. */
  interrupt(): void {
    const was = this.phase;
    this.reset();
    if (was === "pressing") this.onAction({ kind: "abandon" });
    else if (was === "holding" || was === "latched" || was === "latched-pressing")
      this.onAction({ kind: "cancel" });
  }

  /** Start hands-free after a native menu closes; the next key tap ends the same press. */
  startFromMenu(): void {
    this.reset();
    this.phase = "latched";
    this.onAction({ kind: "prepare" });
    if (this.phase === "latched") this.onAction({ kind: "begin", latched: true });
  }

  /** Finish a menu- or key-started press and forget its latch. */
  finishFromMenu(): void {
    this.reset();
    this.onAction({ kind: "finish" });
  }

  /** `at`: when the key went down, on main's clock, when the helper said. */
  handle(key: KeyEvent, at?: number): void {
    if (key.event === `${this.key}.down`) this.down(at);
    else if (key.event === `${this.key}.taint`) this.taint();
    else if (key.event === `${this.key}.up` && "clean" in key) this.up(key.clean);
  }

  private down(at?: number): void {
    if (this.phase === "latched") {
      this.phase = "latched-pressing";
      return;
    }
    if (this.phase !== "idle") return;
    this.phase = "pressing";
    this.onAction(at === undefined ? { kind: "prepare" } : { kind: "prepare", at });
    if (this.pressMode === "tap") return;
    this.holdTimer = setTimeout(() => {
      this.phase = "holding";
      this.onAction({ kind: "begin", latched: false });
    }, SOLO_HOLD_MS);
  }

  private taint(): void {
    if (this.phase !== "pressing" && this.phase !== "holding") return;
    clearTimeout(this.holdTimer);
    const wasHolding = this.phase === "holding";
    this.phase = "tainted";
    this.onAction({ kind: wasHolding ? "cancel" : "abandon" });
  }

  private up(clean: boolean): void {
    clearTimeout(this.holdTimer);
    if (this.phase === "tainted") {
      this.phase = "idle";
    } else if (this.phase === "pressing") {
      this.phase = clean ? "latched" : "idle";
      this.onAction(clean ? { kind: "begin", latched: true } : { kind: "abandon" });
    } else if (this.phase === "holding") {
      this.phase = "idle";
      this.onAction({ kind: clean ? "finish" : "cancel" });
    } else if (this.phase === "latched-pressing") {
      this.phase = clean ? "idle" : "latched";
      if (clean) this.onAction({ kind: "finish" });
    }
  }
}

/** The Dictate key's gesture. */
export class DictateGesture extends KeyGesture {
  constructor(onAction: (action: GestureAction) => void) {
    super("dictate", onAction);
  }
}
