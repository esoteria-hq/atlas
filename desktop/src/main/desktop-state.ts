// What this computer remembers about itself, beside client.json: whether onboarding finished, which
// permissions were last seen allowed (to notice one macOS takes away), the folders the user was
// asked for (`folders_asked`), and the keys the user chose
// here (`src/shared/keys.ts`; keys depend on this computer's keyboard), where the main window
// was (`window-bounds.ts`), and whether Atlas already set itself to open at login once
// (`open-at-login.ts`). Kept in
// ~/.atlas/desktop-state.json; a missing or unreadable file is a computer that hasn't onboarded,
// and a key it can't read is the default key. Each write keeps what it doesn't own and swaps a
// whole new file in, and never replaces a file it can't read.
import { mkdirSync, readFileSync, renameSync, rmSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { GRANT_KEYS, type GrantKey, MAC_FOLDERS, type MacFolder } from "../preload/bridge";
import { type KeyChoices, keyChoicesOf, keptKeyChoices } from "../shared/keys";
import { errorCode, isFiniteNumber, isRecord, readJson } from "../shared/narrow";
import {
  audioPreferences,
  DEFAULT_AUDIO,
  type AudioPreferences,
} from "../shared/audio-preferences";
import { atlasHome } from "./atlas-home";
import type { WindowBounds } from "./window-bounds";

export interface DesktopState {
  onboarded: boolean;
  grantsSeen: GrantKey[];
}

const PATH = join(atlasHome(), "desktop-state.json");
const KEYS = new Set<string>(GRANT_KEYS);

function readRaw(path: string): Record<string, unknown> {
  let raw: unknown;
  try {
    raw = readJson(readFileSync(path, "utf8"));
  } catch {
    return {};
  }
  return isRecord(raw) ? raw : {};
}

/** The fields a save keeps: none when there is no file or it holds no fields, and a throw when the
 * file is there but can't be read, so a save never writes over what it couldn't read. */
function fieldsToKeep(path: string): Record<string, unknown> {
  let text: string;
  try {
    text = readFileSync(path, "utf8");
  } catch (error) {
    if (errorCode(error) === "ENOENT") return {};
    throw error;
  }
  let raw: unknown;
  try {
    raw = readJson(text);
  } catch {
    return {};
  }
  return isRecord(raw) ? raw : {};
}

/** Saves by swapping a whole new file in, never rewriting it in place: a reader meanwhile (a
 * relaunch while the closing app saves its window, live 2026-11-06) sees the old file or the new
 * one, never an empty one it would take for a computer that hasn't onboarded. A save that fails
 * leaves the file as it was and says so in the log. */
function writeRaw(path: string, change: Record<string, unknown>): void {
  mkdirSync(dirname(path), { recursive: true });
  const next = `${path}.${process.pid}.tmp`;
  try {
    whileHeld(() => {
      writeFileSync(next, JSON.stringify({ ...fieldsToKeep(path), ...change }, null, 2));
      renameSync(next, path);
    });
  } catch (error) {
    rmSync(next, { force: true });
    console.warn(
      `[desktop-state] couldn't save ${Object.keys(change).join(", ")}; the file is unchanged: ${String(error)}`,
    );
    throw error;
  }
}

/** How long a save waits for another program to let go of the file, and between tries. */
const HELD_GIVE_UP_MS = 500;
const HELD_TRY_MS = 50;
const PAUSE = new Int32Array(new SharedArrayBuffer(4));

/** Windows refuses to read or replace a file another program has open, even for a moment (Atlas
 * relaunching and reading it, a virus scanner), where a Mac or Linux reads it and swaps a new one
 * in under the reader: there the save is tried again until the program lets go, for half a second
 * at most, which the main process waits out. */
function whileHeld(save: () => void): void {
  const giveUp = Date.now() + HELD_GIVE_UP_MS;
  for (;;) {
    try {
      save();
      return;
    } catch (error) {
      const held = ["EPERM", "EACCES", "EBUSY"].includes(String(errorCode(error)));
      if (process.platform !== "win32" || !held || Date.now() >= giveUp) throw error;
      Atomics.wait(PAUSE, 0, 0, HELD_TRY_MS);
    }
  }
}

export function readDesktopState(path = PATH): DesktopState {
  const raw = readRaw(path);
  const seen = Array.isArray(raw["grants_seen"]) ? raw["grants_seen"] : [];
  return {
    onboarded: raw["onboarded"] === true,
    grantsSeen: seen.filter((key): key is GrantKey => typeof key === "string" && KEYS.has(key)),
  };
}

export function writeDesktopState(state: DesktopState, path = PATH): void {
  writeRaw(path, { onboarded: state.onboarded, grants_seen: state.grantsSeen });
}

/** The folders the user's own press asked macOS for: macOS prompts once a folder, so one asked
 * before opens, or refuses, without a prompt ever after. */
export function readFoldersAsked(path = PATH): MacFolder[] {
  const asked = readRaw(path)["folders_asked"];
  return MAC_FOLDERS.filter((folder) => Array.isArray(asked) && asked.includes(folder));
}

export function writeFoldersAsked(folders: readonly MacFolder[], path = PATH): void {
  writeRaw(path, { folders_asked: MAC_FOLDERS.filter((folder) => folders.includes(folder)) });
}

export const readKeyChoices = (path = PATH): KeyChoices =>
  keyChoicesOf(readRaw(path)["keys"], process.platform);

export function writeKeyChoices(choices: KeyChoices, path = PATH): void {
  writeRaw(path, { keys: keptKeyChoices(choices) });
}

/** Whether a press makes its sounds (FIX-SPEC-PILL P14): on unless the user switched them off. */
export const readSounds = (path = PATH): boolean => readRaw(path)["sounds"] !== false;

export function writeSounds(on: boolean, path = PATH): void {
  writeRaw(path, { sounds: on });
}

/** Whether screen recordings show the capsule: off unless the user switched it on. */
export const readCapsuleInRecordings = (path = PATH): boolean =>
  readRaw(path)["capsule_in_recordings"] === true;

export function writeCapsuleInRecordings(on: boolean, path = PATH): void {
  writeRaw(path, { capsule_in_recordings: on });
}

/** How many presses the capsule has taught the gesture on (FIX-SPEC-PILL P11): it teaches the
 * first three that heard words. */
export const readPressesTaught = (path = PATH): number => {
  const taught = readRaw(path)["presses_taught"];
  return isFiniteNumber(taught) && taught > 0 ? Math.floor(taught) : 0;
};

export function writePressesTaught(count: number, path = PATH): void {
  writeRaw(path, { presses_taught: count });
}

/** The presses taught as each press asks as its key goes down: read from the file once, then kept
 * here, and written only when a press counts (the first three). */
export function pressesTaught(path = PATH): { taught(): number; count(): void } {
  let taught: number | null = null;
  const now = (): number => (taught ??= readPressesTaught(path));
  return {
    taught: now,
    count: () => {
      taught = now() + 1;
      writePressesTaught(taught, path);
    },
  };
}

/** How many answers have said how to ask more (FIX-SPEC-PILL P22): the first three do. */
export const readAnswersTaught = (path = PATH): number => {
  const taught = readRaw(path)["answers_taught"];
  return isFiniteNumber(taught) && taught > 0 ? Math.floor(taught) : 0;
};

export function writeAnswersTaught(count: number, path = PATH): void {
  writeRaw(path, { answers_taught: count });
}

/** The answers taught how to ask more, as each answer asks: read once, kept here, written only
 * when one counts (the pattern of `pressesTaught`). */
export function answersTaught(path = PATH): { taught(): number; count(): void } {
  let taught: number | null = null;
  const now = (): number => (taught ??= readAnswersTaught(path));
  return {
    taught: now,
    count: () => {
      taught = now() + 1;
      writeAnswersTaught(taught, path);
    },
  };
}

/** Whether Atlas already switched open at login on here, the once it does it by itself. */
export const readOpenAtLoginSet = (path = PATH): boolean =>
  readRaw(path)["open_at_login_set"] === true;

export function writeOpenAtLoginSet(path = PATH): void {
  writeRaw(path, { open_at_login_set: true });
}

/** The main window's last size and place, or null when none was saved or it can't be read. */
export function readWindowBounds(path = PATH): WindowBounds | null {
  const saved = readRaw(path)["window"];
  if (!isRecord(saved)) return null;
  const { x, y, width, height, maximized, full_screen } = saved;
  if (!isFiniteNumber(x) || !isFiniteNumber(y)) return null;
  if (!isFiniteNumber(width) || !isFiniteNumber(height)) return null;
  if (width <= 0 || height <= 0) return null;
  return { x, y, width, height, maximized: maximized === true, fullScreen: full_screen === true };
}

export function writeWindowBounds(bounds: WindowBounds, path = PATH): void {
  const { x, y, width, height, maximized, fullScreen } = bounds;
  writeRaw(path, { window: { x, y, width, height, maximized, full_screen: fullScreen } });
}

export const readAudioPreferences = (path = PATH): AudioPreferences =>
  audioPreferences(readRaw(path)["audio"]) ?? DEFAULT_AUDIO;

export function writeAudioPreferences({
  preferences,
  path = PATH,
}: {
  preferences: AudioPreferences;
  path?: string;
}): void {
  writeRaw(path, { audio: preferences });
}
