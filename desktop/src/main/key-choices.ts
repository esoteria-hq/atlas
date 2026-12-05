// Applies and persists voice keys, with rollback on registration, helper or storage failure.
import {
  defaultKeys,
  type DictateKey,
  type KeyChoices,
  type KeyName,
  keptKeyChoices,
  keyNameFor,
  keyChoicesOf,
  refusal,
  sameChord,
  systemAccelerator,
} from "../shared/keys";

const KEY_NAMES: readonly KeyName[] = ["compose", "dictate"];
/** Why a shortcut no system shortcut can hold (modifiers alone, a mouse button) is refused while
 * the keyboard helper isn't listening, by platform. Linux has no helper: a press there reaches
 * Atlas as a system shortcut only, and one another app grabbed arrives as its modifiers alone. */
const NEEDS_ITS_PERMISSIONS =
  "This shortcut needs Atlas's keyboard helper. Allow its keyboard permissions, then try again.";
const NEEDS_THE_HELPER: Record<string, string> = {
  win32: "This shortcut needs Atlas's keyboard helper. Restart Atlas, then try again.",
  linux:
    "Linux hears a shortcut only with a letter, number, F-key or Space in it. If you pressed" +
    " one, another app holds that shortcut: pick another.",
};
import type { KeyShortcut } from "./key-shortcut";
import { keysEdge } from "../preload/edges/keys";
import { answer } from "./answer";
import type { HelperReply } from "./helper/protocol";
import type { KeyGesture } from "./hotkeys";

export interface KeyChoicePorts {
  platform: string;
  /** The saved keys, or null when the file can't be read now. */
  read(): KeyChoices | null;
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
  /** The keys another app holds, each time the chords are held anew. */
  taken?(keys: KeyName[]): void;
}

export class KeyChoicesRunner {
  private current: KeyChoices;
  /** The saved keys couldn't be read yet (another program held the file at launch, on Windows):
   * the defaults stand in until they can. */
  private unread: boolean;
  private holding = false;
  private capturingNow = false;
  private choosing = false;
  /** The keys whose chord another app held when last tried. */
  private readonly takenKeys = new Set<KeyName>();

  constructor(private readonly ports: KeyChoicePorts) {
    const saved = ports.read();
    this.current = saved ?? defaultKeys(ports.platform);
    this.unread = saved === null;
    this.setModes(this.current);
  }

  get choices(): KeyChoices {
    this.readAgain();
    return this.current;
  }

  /** The rep is pressing a new chord in Settings: key events then start nothing. */
  get capturing(): boolean {
    return this.capturingNow;
  }

  /** Holds the chords from other apps (once onboarding finished); returns the keys another app
   * holds. */
  hold(): KeyName[] {
    this.takeUpSaved();
    this.holding = true;
    this.bind({ which: "compose", chord: this.current.compose });
    this.bind({ which: "dictate", chord: this.current.dictate });
    const taken = this.takenNow();
    this.ports.taken?.(taken);
    return taken;
  }

  /** Applies `next`; resolves null once it is held and saved, else with why nothing changed. */
  async choose(next: KeyChoices): Promise<string | null> {
    if (this.choosing) return "Wait for the current shortcut to finish saving, then try again.";
    this.choosing = true;
    try {
      // `next` was made on the keys Settings showed: when those were the stand-in defaults, only
      // what the user changed goes onto the saved keys.
      const shown = this.current;
      this.readAgain();
      return await this.apply(
        shown === this.current ? next : changedOnto({ saved: this.current, shown, next }),
      );
    } finally {
      this.choosing = false;
    }
  }

  /** Reads the saved keys again while they couldn't be read, and takes them up once they can:
   * held, armed in the helper and told to every window. */
  private readAgain(): void {
    if (this.takeUpSaved() && this.holding && !this.capturingNow) this.hold();
  }

  /** Whether the saved keys, unread till now, could be read and replaced the defaults. */
  private takeUpSaved(): boolean {
    if (!this.unread) return false;
    const saved = this.ports.read();
    if (saved === null) return false;
    this.unread = false;
    this.current = saved;
    this.setModes(saved);
    if (this.ports.tapArmed()) void this.ports.arm(saved).catch(() => undefined);
    this.ports.changed(saved);
    return true;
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
      return NEEDS_THE_HELPER[this.ports.platform] ?? NEEDS_ITS_PERMISSIONS;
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
    if (this.holding) this.ports.taken?.(this.takenNow());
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

  /** Moves the held chords to `next`'s; the name of a newly chosen one another app holds, with
   * every chord put back, or null. A key left as it was stays as it was, though another app holds
   * it. */
  private rebind(next: KeyChoices): string | null {
    const was = this.current;
    if (
      !this.bind({ which: "compose", chord: next.compose }) &&
      !sameChord(next.compose, was.compose)
    ) {
      this.bind({ which: "compose", chord: was.compose });
      return keyNameFor({ key: next.compose, platform: this.ports.platform });
    }
    if (
      this.bind({ which: "dictate", chord: next.dictate }) ||
      sameChord(next.dictate, was.dictate) ||
      next.dictate === "fn"
    )
      return null;
    this.bind({ which: "compose", chord: was.compose });
    this.bind({ which: "dictate", chord: was.dictate });
    return keyNameFor({ key: next.dictate, platform: this.ports.platform });
  }

  /** Holds `chord` for `which` (fn, and a chord only the helper hears, need nothing held); false
   * when another app has it. */
  private bind({ which, chord }: { which: KeyName; chord: DictateKey }): boolean {
    const accelerator =
      chord === "fn" ? null : systemAccelerator({ chord: chord, platform: this.ports.platform });
    const held = accelerator === null || this.ports[which].shortcut.rebind(accelerator);
    if (accelerator === null) this.ports[which].shortcut.unregister();
    if (held) this.takenKeys.delete(which);
    else this.takenKeys.add(which);
    return held;
  }

  private takenNow(): KeyName[] {
    return KEY_NAMES.filter((each) => this.takenKeys.has(each));
  }

  private setModes(choices: KeyChoices): void {
    this.ports.compose.gesture.mode = choices.composeMode;
    this.ports.dictate.gesture.mode = choices.dictateMode;
  }
}

/** `next` as the user changed it from `shown`, made on `saved`: a key or mode left as shown keeps
 * the saved one. */
function changedOnto({
  saved,
  shown,
  next,
}: {
  saved: KeyChoices;
  shown: KeyChoices;
  next: KeyChoices;
}): KeyChoices {
  return {
    dictate: sameChord(next.dictate, shown.dictate) ? saved.dictate : next.dictate,
    compose: sameChord(next.compose, shown.compose) ? saved.compose : next.compose,
    dictateMode: next.dictateMode === shown.dictateMode ? saved.dictateMode : next.dictateMode,
    composeMode: next.composeMode === shown.composeMode ? saved.composeMode : next.composeMode,
  };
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
