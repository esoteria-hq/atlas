// Applies and persists voice keys, with rollback on registration, helper or storage failure.
import {
  type KeyChoices,
  type KeyName,
  chordName,
  keptKeyChoices,
  keyChoicesOf,
  refusal,
  systemAccelerator,
} from "../shared/keys";
import type { KeyShortcut } from "./key-shortcut";
import { keysEdge } from "../preload/edges/keys";
import { answer } from "./answer";
import type { HelperReply } from "./helper/protocol";
import type { KeyGesture } from "./hotkeys";

export interface KeyChoicePorts {
  platform: string;
  read(): KeyChoices;
  write(choices: KeyChoices): void;
  compose: { shortcut: KeyShortcut; gesture: KeyGesture };
  dictate: { shortcut: KeyShortcut; gesture: KeyGesture };
  /** Arms the helper's tap on these keys. */
  arm(choices: KeyChoices): Promise<HelperReply>;
  /** Whether the tap is armed now; one that isn't arms on the current keys when it does. */
  tapArmed(): boolean;
  /** Every window hears the new keys. */
  changed(choices: KeyChoices): void;
  /** Settings started (true) or stopped listening for a new chord: Dictate's backup lets go of
   * its chord meanwhile (keys.ts `KeyWatch`). */
  capturing?(on: boolean): void;
}

export class KeyChoicesRunner {
  private current: KeyChoices;
  private holding = false;
  private capturingNow = false;
  private choosing = false;

  constructor(private readonly ports: KeyChoicePorts) {
    this.current = ports.read();
    this.setModes(this.current);
  }

  get choices(): KeyChoices {
    return this.current;
  }

  /** The rep is pressing a new chord in Settings: key events then start nothing. */
  get capturing(): boolean {
    return this.capturingNow;
  }

  /** Holds the chords from other apps (once onboarding finished); returns the keys another app
   * holds. */
  hold(): KeyName[] {
    this.holding = true;
    const taken: KeyName[] = [];
    if (!this.bind({ which: "compose", chord: this.current.compose })) taken.push("compose");
    if (
      this.current.dictate !== "fn" &&
      !this.bind({ which: "dictate", chord: this.current.dictate })
    )
      taken.push("dictate");
    return taken;
  }

  /** Applies `next`; resolves null once it is held and saved, else with why nothing changed. */
  async choose(next: KeyChoices): Promise<string | null> {
    if (this.choosing) return "Wait for the current shortcut to finish saving, then try again.";
    this.choosing = true;
    try {
      return await this.apply(next);
    } finally {
      this.choosing = false;
    }
  }

  private async apply(next: KeyChoices): Promise<string | null> {
    const why =
      refusal({
        chord: next.compose,
        which: "compose",
        other: next.dictate,
        platform: this.ports.platform,
      }) ??
      (next.dictate === "fn"
        ? null
        : refusal({
            chord: next.dictate,
            which: "dictate",
            other: next.compose,
            platform: this.ports.platform,
          }));
    if (why) return why;
    if (
      !this.ports.tapArmed() &&
      (systemAccelerator({ chord: next.compose }) === null ||
        (next.dictate !== "fn" && systemAccelerator({ chord: next.dictate }) === null))
    )
      return this.ports.platform === "win32"
        ? "This shortcut needs Atlas's keyboard helper. Restart Atlas, then try again."
        : "This shortcut needs Atlas's keyboard helper. Allow its keyboard permissions, then try again.";
    // A chord pressed in Settings: the current keys are held again first, so the new one is
    // really tried; the picker listens on when another app has it.
    const wasCapturing = this.capturingNow;
    this.capture(false);
    if (this.holding) {
      const taken = this.rebind(next);
      if (taken) {
        if (wasCapturing) this.capture(true);
        return `Another app holds ${taken}. Kept the current keys.`;
      }
    }
    const previous = this.current;
    try {
      if (this.ports.tapArmed()) {
        const reply = await this.ports.arm(next);
        if (!reply.ok) {
          this.rebind(previous);
          await this.ports.arm(previous).catch(() => undefined);
          if (wasCapturing) this.capture(true);
          return "Couldn't apply that shortcut in the keyboard helper. Kept the current keys.";
        }
      }
      this.ports.write(next);
    } catch {
      this.rebind(previous);
      await this.ports.arm(previous).catch(() => undefined);
      if (wasCapturing) this.capture(true);
      return "Couldn't save your keys. Kept the current keys.";
    }
    this.current = next;
    this.setModes(next);
    this.ports.changed(next);
    return null;
  }

  capture(on: boolean): void {
    if (on === this.capturingNow) return;
    this.capturingNow = on;
    if (on) {
      this.ports.compose.gesture.interrupt();
      this.ports.dictate.gesture.interrupt();
    }
    this.ports.capturing?.(on);
    if (on) {
      this.ports.compose.shortcut.unregister();
      this.ports.dictate.shortcut.unregister();
    } else if (this.holding) {
      this.hold();
    }
  }

  /** Moves the held chords to `next`'s; the name of one another app holds, with every chord put
   * back, or null. */
  private rebind(next: KeyChoices): string | null {
    const { dictate } = this.ports;
    const was = this.current;
    if (!this.bind({ which: "compose", chord: next.compose })) return chordName(next.compose);
    if (next.dictate === "fn") {
      dictate.shortcut.unregister();
      return null;
    }
    if (this.bind({ which: "dictate", chord: next.dictate })) return null;
    this.bind({ which: "compose", chord: was.compose });
    return chordName(next.dictate);
  }

  private bind({ which, chord }: { which: KeyName; chord: KeyChoices["compose"] }): boolean {
    const accelerator = systemAccelerator({ chord: chord, platform: this.ports.platform });
    if (accelerator === null) {
      this.ports[which].shortcut.unregister();
      return true;
    }
    return this.ports[which].shortcut.rebind(accelerator);
  }

  private setModes(choices: KeyChoices): void {
    this.ports.compose.gesture.mode = choices.composeMode;
    this.ports.dictate.gesture.mode = choices.dictateMode;
  }
}

/** window.atlas.keys' choices (preload/edges/keys.ts): read in the form they are kept in, chosen,
 * and pressed anew in Settings while the keys start nothing. */
export function answerKeyChoices(runner: KeyChoicesRunner): void {
  answer(keysEdge, {
    now: () => keptKeyChoices(runner.choices),
    choose: (_event, kept: unknown) => runner.choose(keyChoicesOf(kept, process.platform)),
    capture: (event, on: unknown) => {
      runner.capture(on === true);
      if (on !== true) return;
      // A window that goes or reloads mid-capture never says it stopped: the keys come back.
      const release = () => runner.capture(false);
      event.sender.once("destroyed", release);
      event.sender.once("did-start-loading", release);
      event.sender.once("render-process-gone", release);
    },
  });
}
