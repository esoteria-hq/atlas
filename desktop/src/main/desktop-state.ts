// What this computer remembers about itself in ~/.atlas/desktop-state.json: a missing or unreadable
// file is a computer that hasn't onboarded, and a key it can't read is the default.
import { mkdirSync, readFileSync, renameSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { GRANT_KEYS, type GrantKey, MAC_FOLDERS, type MacFolder } from "../preload/bridge";
import { type KeyChoices, keyChoicesOf, keptKeyChoices } from "../shared/keys";
import { isFiniteNumber, isRecord, readJson } from "../shared/narrow";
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

// Swapped in whole: a reader meanwhile sees the old file or the new, never an empty one.
function writeRaw(path: string, change: Record<string, unknown>): void {
  mkdirSync(dirname(path), { recursive: true });
  const next = `${path}.${process.pid}.tmp`;
  writeFileSync(next, JSON.stringify({ ...readRaw(path), ...change }, null, 2));
  renameSync(next, path);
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

/** Whether a press makes its sounds: on unless the user switched them off. */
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

/** How many presses the capsule has taught the gesture on: it teaches the first three that heard
 * words. */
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

/** How many answers have said how to ask more: the first three do. */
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
