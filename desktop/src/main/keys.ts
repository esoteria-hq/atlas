// The helper's key tap, shared by Dictate and Compose: watched once onboarding finished, each key
// event sent to its key's gesture; while the tap can't hear fn, Dictate is on a backup chord.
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
const ALSO_EVERY_MS = 60_000;
/** Minimum gap between fresh permission probes triggered by a helper permission denial. */
const REFRESH_PERMISSIONS_MS = 15_000;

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
  app: string;
  words(): KeyWords;
  changed(health: KeysHealth): void;
  log(line: string): void;
  /** Called when arming fails with a permission denial, so main can check fresh OS grants and
   * restart a stale helper that cached false on cold boot or update relaunch. */
  refreshPermissions?: ((error: string) => void) | undefined;
}

/** Keeps the tap armed, and says why not while it isn't. */
export class KeyWatch {
  private health: KeysHealth;
  private lastError: string | null = null;
  private told = false;
  private strikes = 0;
  private capturingNow = false;
  private stopped = false;
  private checking: Promise<KeysHealth> | null = null;
  private timer: ReturnType<typeof setTimeout> | undefined;
  private globeValue: number | null = 0;
  private chosenTaken: KeyName[] = [];
  private backupsTaken = false;
  private alsoAt = Number.NEGATIVE_INFINITY;
  private refreshedAt = Number.NEGATIVE_INFINITY;

  constructor(private readonly ports: KeyWatchPorts) {
    this.health = { ...HEALTHY, app: ports.app };
  }

  get now(): KeysHealth {
    return this.health;
  }

  /** Checks now and every few seconds after, until `stop`; a globe key macOS also acts on is
   * logged once, when nothing worse is wrong. */
  async start(): Promise<void> {
    this.stopped = false;
    await Promise.all([this.readGlobeKey(), this.readComposeAlso()]);
    if (this.stopped) return;
    await this.check();
    if (this.stopped) return;
    const globe = this.told ? null : globeCapsuleLine(this.health);
    if (globe) this.ports.log(globe);
    this.schedule();
  }

  stop(): void {
    this.stopped = true;
    clearTimeout(this.timer);
    this.timer = undefined;
    this.release();
  }

  /** Arms the tap if it isn't; the health after. One check runs at a time. */
  check(): Promise<KeysHealth> {
    this.checking ??= this.checkOnce().finally(() => {
      this.checking = null;
    });
    return this.checking;
  }

  /** The user asked to try again: the globe key is read anew too. */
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

  /** The user is pressing a new chord in Settings: the backup lets go, so the press reaches it. */
  capturing(on: boolean): void {
    this.capturingNow = on;
    if (on) this.release();
    else void this.check();
  }

  private schedule(): void {
    if (this.stopped) return;
    clearTimeout(this.timer);
    this.timer = setTimeout(() => {
      void this.check().finally(() => this.schedule());
    }, CHECK_MS);
  }

  private async checkOnce(): Promise<KeysHealth> {
    if (this.stopped) return this.health;
    if (Date.now() - this.alsoAt >= ALSO_EVERY_MS) void this.readComposeAlso();
    const chosen = this.ports.keys();
    if (this.ports.helper.keysArmed) return this.heard(chosen);
    const reply = await this.ports.helper.armKeys(chosen);
    if (this.stopped) return this.health;
    if (reply.ok) return this.heard(chosen);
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
    if (
      isPermission(trouble) &&
      this.ports.refreshPermissions &&
      Date.now() - this.refreshedAt >= REFRESH_PERMISSIONS_MS
    ) {
      this.refreshedAt = Date.now();
      this.ports.refreshPermissions(error);
    }
    const onFn = chosen === undefined || chosen.dictate === "fn";
    if (!onFn) this.release();
    else if (!this.health.backup && !this.capturingNow) this.hold();
    this.update({ trouble, globeKeyAlso: this.globeWords(chosen) });
    this.tell(trouble);
    return this.health;
  }

  private tell(trouble: KeyTrouble): void {
    if (this.told || (!isPermission(trouble) && this.strikes < 2)) return;
    const line = keysCapsuleLine(this.health, this.ports.words());
    if (!line) return;
    this.told = true;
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
