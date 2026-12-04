// The helper's key tap, shared by Dictate and Compose: watched once onboarding finished (armed on
// the rep's keys, checked again every few seconds, so a helper that dies or a permission the rep
// turns on is noticed by itself), each key event sent to its key's gesture, and a click to
// Compose, whose answer a click elsewhere closes. While the tap can't hear fn, Dictate is on a
// backup chord a system shortcut holds (old Atlas main/hotkey.ts's ladder), pressed as a tap; it
// goes back to fn once the tap arms. Every reason it can't is logged and told to every window
// (src/shared/key-health.ts has the words); Settings › Keys and the menu bar say it, and its line is
// logged once a launch (the capsule never opens unasked, FIX-SPEC-PILL P13).
import type { PixelPoints } from "./helper/commands";
import { keysEdge } from "../preload/edges/keys";
import { answer } from "./answer";
import type { KeyGesture } from "./hotkeys";
import type { HelperReply, KeyEvent } from "./helper/protocol";
import { type KeyChoices, type KeyName, keysHold } from "../shared/keys";
import {
  type KeyTrouble,
  type KeyWords,
  type KeysHealth,
  BACKUP_DICTATE,
  HEALTHY,
  chordWord,
  globeCapsuleLine,
  globeKeyUse,
  isPermission,
  keysCapsuleLine,
  pickBackup,
  troubleOf,
} from "../shared/key-health";

const CHECK_MS = 5_000;
/** How often a check asks which running apps share Talk to Atlas's key: each ask lists every
 * process, too much for every check. */
const ALSO_EVERY_MS = 60_000;

export interface KeyWatchPorts {
  helper: { armKeys(keys?: KeyChoices): Promise<HelperReply>; readonly keysArmed: boolean };
  /** The chosen keys on this platform; undefined keeps the helper's defaults. */
  keys(): KeyChoices | undefined;
  /** Dictate's backup chord: a system shortcut that, held, presses Dictate as a tap. */
  backup: { rebind(accelerator: string): boolean; unregister(): void };
  /** The Compose key's accelerator now, which a backup must never take. */
  composeAccelerator(): string;
  /** `AppleFnUsageType` (null when unset), read again on a retry; null off a Mac. */
  globeKeyAlso(): Promise<number | null>;
  /** A running app that also opens on Talk to Atlas's key now; null for none. */
  composeAlso(): Promise<string | null>;
  /** The app macOS lists in Privacy settings for the keys. */
  app: string;
  words(): KeyWords;
  /** Every window hears the new health. */
  changed(health: KeysHealth): void;
  log(line: string): void;
}

/** Keeps the tap armed, and says why not while it isn't. */
export class KeyWatch {
  private health: KeysHealth;
  private lastError: string | null = null;
  private told = false;
  private strikes = 0;
  private capturingNow = false;
  private checking: Promise<KeysHealth> | null = null;
  private timer: ReturnType<typeof setTimeout> | undefined;
  private globeValue: number | null = 0;
  /** The chosen keys another app holds, as `setTaken` was last told. */
  private chosenTaken: KeyName[] = [];
  /** Where fn is never heard (Linux), the backups are Dictate's only keys: another app holds them all. */
  private backupsTaken = false;
  /** When the apps sharing Talk to Atlas's key were last asked for (`ALSO_EVERY_MS`). */
  private alsoAt = Number.NEGATIVE_INFINITY;

  constructor(private readonly ports: KeyWatchPorts) {
    this.health = { ...HEALTHY, app: ports.app };
  }

  get now(): KeysHealth {
    return this.health;
  }

  /** Checks now and every few seconds after, until `stop`; a globe key macOS also acts on is
   * logged once, when nothing worse is wrong. */
  async start(): Promise<void> {
    await Promise.all([this.readGlobeKey(), this.readComposeAlso()]);
    await this.check();
    // Said in Settings › Keys and the menu bar, never by opening the capsule unasked (P13).
    const globe = this.told ? null : globeCapsuleLine(this.health);
    if (globe) this.ports.log(globe);
    this.schedule();
  }

  stop(): void {
    clearTimeout(this.timer);
    this.release();
  }

  /** Arms the tap if it isn't; the health after. One check runs at a time. */
  check(): Promise<KeysHealth> {
    this.checking ??= this.checkOnce().finally(() => {
      this.checking = null;
    });
    return this.checking;
  }

  /** The rep asked to try again: the globe key is read anew too. */
  async retry(): Promise<KeysHealth> {
    await Promise.all([this.readGlobeKey(), this.readComposeAlso()]);
    return this.check();
  }

  /** The chords another app holds, as `KeyChoicesRunner.hold` found them. */
  setTaken(taken: KeyName[]): void {
    this.chosenTaken = taken;
    this.update({ taken: this.taken() });
  }

  private taken(): KeyName[] {
    return this.backupsTaken && !this.chosenTaken.includes("dictate")
      ? [...this.chosenTaken, "dictate"]
      : this.chosenTaken;
  }

  /** The rep is pressing a new chord in Settings: the backup lets go, so the press reaches it. */
  capturing(on: boolean): void {
    this.capturingNow = on;
    if (on) this.release();
    else void this.check();
  }

  private schedule(): void {
    this.timer = setTimeout(() => {
      void this.check().finally(() => this.schedule());
    }, CHECK_MS);
  }

  private async checkOnce(): Promise<KeysHealth> {
    // Asked beside the check, never before it: arming the keys doesn't wait on the process list.
    if (Date.now() - this.alsoAt >= ALSO_EVERY_MS) void this.readComposeAlso();
    const chosen = this.ports.keys();
    if (this.ports.helper.keysArmed) return this.heard(chosen);
    const reply = await this.ports.helper.armKeys(chosen);
    if (reply.ok) return this.heard(chosen);
    // The keys as they are once the helper answers: Settings may have chosen others meanwhile.
    return this.unheard(this.ports.keys(), reply.error);
  }

  private heard(chosen: KeyChoices | undefined): KeysHealth {
    if (this.lastError !== null) this.ports.log("Atlas's keys are armed again.");
    this.lastError = null;
    this.strikes = 0;
    this.release();
    this.update({ trouble: null, globeKeyAlso: this.globeWords(chosen) });
    return this.health;
  }

  private unheard(chosen: KeyChoices | undefined, error: string): KeysHealth {
    if (error !== this.lastError) this.ports.log(`Atlas's keys aren't armed: ${error}`);
    this.lastError = error;
    this.strikes += 1;
    const trouble = troubleOf(error);
    const onFn = chosen === undefined || chosen.dictate === "fn";
    if (!onFn) this.release();
    else if (!this.health.backup && !this.capturingNow) this.hold();
    this.update({ trouble, globeKeyAlso: this.globeWords(chosen) });
    this.tell(trouble);
    return this.health;
  }

  /** Logged once a launch: a permission at once, a helper that may only be
   * restarting on the second check that finds it. */
  private tell(trouble: KeyTrouble): void {
    if (this.told || (!isPermission(trouble) && this.strikes < 2)) return;
    const line = keysCapsuleLine(this.health, this.ports.words());
    if (!line) return;
    this.told = true;
    // Said in Settings › Keys and the menu bar, never by opening the capsule unasked (P13).
    this.ports.log(line);
  }

  private hold(): void {
    const chord = pickBackup(this.ports.composeAccelerator(), (each) =>
      this.ports.backup.rebind(each),
    );
    if (chord) this.ports.log(`Dictate is on its backup key while fn can't be heard.`);
    const { platform } = this.ports.words();
    const allTaken = chord === null && !keysHold(platform);
    if (allTaken && !this.backupsTaken) {
      const names = BACKUP_DICTATE.map((each) => chordWord(each, platform)).join(", ");
      this.ports.log(`Dictate has no key: another app holds each of ${names}.`);
    }
    this.backupsTaken = allTaken;
    this.update({ backup: chord, taken: this.taken() });
  }

  private release(): void {
    if (!this.health.backup && !this.backupsTaken) return;
    this.ports.backup.unregister();
    this.backupsTaken = false;
    this.update({ backup: null, taken: this.taken() });
  }

  private async readComposeAlso(): Promise<void> {
    this.alsoAt = Date.now();
    this.update({ composeAlso: await this.ports.composeAlso().catch(() => null) });
  }

  private async readGlobeKey(): Promise<void> {
    this.globeValue = await this.ports.globeKeyAlso().catch(() => 0);
  }

  /** The globe key's other job, while Dictate is on fn on a Mac. */
  private globeWords(chosen: KeyChoices | undefined): string | null {
    return chosen?.dictate === "fn" ? globeKeyUse(this.globeValue) : null;
  }

  private update(change: Partial<KeysHealth>): void {
    const next = { ...this.health, ...change };
    if (JSON.stringify(next) === JSON.stringify(this.health)) return;
    this.health = next;
    this.ports.changed(next);
  }
}

/** Each key event to its key's gesture, and a click to Compose, in Electron's points (`points`
 * turns a Windows helper's pixels into them); a key's own time goes with it on main's clock
 * (`clock`, the helper's `keyTime`). */
export function routeKeyEvent(
  event: KeyEvent,
  to: { dictate: KeyGesture; compose: KeyGesture; click(x: number, y: number): void },
  points: PixelPoints | null = null,
  clock: { keyTime(atNs: number): number | undefined } | null = null,
): void {
  if (event.event === "click") {
    const at = points ? points.point(event) : event;
    to.click(at.x, at.y);
    return;
  }
  const at = "atNs" in event && event.atNs !== undefined ? clock?.keyTime(event.atNs) : undefined;
  if (event.event.startsWith("compose.")) to.compose.handle(event, at);
  else to.dictate.handle(event, at);
}

/** window.atlas.keys' health (preload/edges/keys.ts): as `watch` has it, tried again, and the
 * globe key set to Do Nothing by `fixGlobeKey` before a try. */
export function answerKeyWatch(watch: KeyWatch, fixGlobeKey: () => Promise<void>): void {
  answer(keysEdge, {
    health: () => watch.now,
    retry: () => watch.retry(),
    fixGlobeKey: async () => {
      await fixGlobeKey().catch((error: unknown) =>
        console.warn(`[keys] couldn't set the globe key to Do Nothing: ${String(error)}`),
      );
      return watch.retry();
    },
  });
}
