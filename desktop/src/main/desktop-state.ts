// What this computer remembers about itself, beside client.json: whether onboarding finished, which
// permissions were last seen allowed (to notice one macOS takes away), the folders the user was
// asked for (`folders_asked`), and the keys the user chose
// here (`src/shared/keys.ts`; keys depend on this computer's keyboard), where the main window
// was (`window-bounds.ts`), and whether Atlas already set itself to open at login once
// (`open-at-login.ts`). Kept in
// ~/.atlas/desktop-state.json; a missing file is a computer that hasn't onboarded, and a key it
// can't read is the default key. A file that is there but can't be read answers what this launch
// last read or saved; before that, a read waits up to 5 s for another program holding it on
// Windows to let go, and otherwise reads each setting as its default. Each write keeps what it
// doesn't own and swaps a whole new file in, and never replaces a file it can't read. A save of
// those defaults never takes back a finished onboarding or a folder already asked for.
import { mkdirSync, readFileSync, renameSync, rmSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { GRANT_KEYS, type GrantKey, MAC_FOLDERS, type MacFolder } from "../preload/bridge";
import { type KeyChoices, keyChoicesOf, keptKeyChoices } from "../shared/keys";
import { isReleaseChannel, type ReleaseChannel } from "../shared/client-version";
import { errorCode, isFiniteNumber, isRecord, readJson } from "../shared/narrow";
import {
  audioPreferences,
  DEFAULT_AUDIO,
  type AudioPreferences,
} from "../shared/audio-preferences";
import { atlasHome } from "./atlas-home";
import type { WritingDraft } from "../shared/writing-preferences";
import type { WindowBounds } from "./window-bounds";

export interface DesktopState {
  onboarded: boolean;
  grantsSeen: GrantKey[];
  /** Specific macOS Automation bundle ids seen granted for `browser_calls`. */
  automationSeen?: string[];
}

const PATH = join(atlasHome(), "desktop-state.json");
const KEYS = new Set<string>(GRANT_KEYS);

/** The fields a save keeps: none when there is no file or it holds no fields, and a throw when the
 * file is there but can't be read, so a save never writes over what it couldn't read. */
function fieldsToKeep(path: string): Record<string, unknown> {
  let text: string;
  try {
    text = readFileSync(path, "utf8");
  } catch (error) {
    if (["ENOENT", "ENOTDIR"].includes(String(errorCode(error)))) return {};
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

/** Each file's fields as this launch last read or saved them. */
const lastKnown = new Map<string, Record<string, unknown>>();

type Known =
  { kind: "fields"; fields: Record<string, unknown> } | { kind: "unreadable"; code: string };

/** The file's fields: read now, else as this launch last read or saved them, else the code of
 * the error that kept the file from being read. */
function known(path: string): Known {
  try {
    const fields = fieldsToKeep(path);
    lastKnown.set(path, fields);
    return { kind: "fields", fields };
  } catch (error) {
    const last = lastKnown.get(path);
    return last
      ? { kind: "fields", fields: last }
      : { kind: "unreadable", code: String(errorCode(error)) };
  }
}

/** The file's fields, or null while it has been there but unreadable since launch. What a
 * caller keeps for the whole launch is read again later, never taken from the defaults it would
 * read as. */
function knownFields(path: string): Record<string, unknown> | null {
  const read = known(path);
  return read.kind === "fields" ? read.fields : null;
}

/** The code Windows gives a read while another program holds the file (opened with no sharing,
 * or its bytes locked), measured on the Windows dev VM; a permission that keeps the user out
 * gives EPERM there. Any other error is no hold, and waiting for it would leave a blank window
 * for good. */
const HELD = "EBUSY";
/** How long a read waits for another program to let go, and how often it tries again. */
const HOLD_GIVE_UP_MS = 5_000;
const UNREAD_TRY_MS = 250;

/** The file's fields once known: at once, or when another program lets go of a file this launch
 * hasn't read yet. A file that can't be read for any other reason, or is held past 5 s, gives no
 * fields, so each setting reads as its default. */
async function savedFields(path: string): Promise<Record<string, unknown>> {
  const giveUp = Date.now() + HOLD_GIVE_UP_MS;
  for (let tries = 0; ; tries++) {
    const read = known(path);
    if (read.kind === "fields") return read.fields;
    const held = process.platform === "win32" && read.code === HELD;
    if (!held || Date.now() >= giveUp) {
      console.warn(
        `[desktop-state] can't read ${path} (${read.code}); its settings read as their defaults`,
      );
      return {};
    }
    if (tries === 0) console.warn(`[desktop-state] waiting for ${path}, which can't be read now`);
    await new Promise((resolve) => setTimeout(resolve, UNREAD_TRY_MS));
  }
}

/** Saves by swapping a whole new file in, never rewriting it in place: a reader meanwhile (a
 * relaunch while the closing app saves its window) sees the old file or the new
 * one, never an empty one it would take for a computer that hasn't onboarded. A save that fails
 * leaves the file as it was and says so in the log. A change given as a function is made from the
 * fields the file keeps as the save reads them. */
function writeRaw(
  path: string,
  change:
    Record<string, unknown> | ((kept: Record<string, unknown>) => Record<string, unknown> | null),
): void {
  const changeOf = typeof change === "function" ? change : () => change;
  const next = `${path}.${process.pid}.tmp`;
  try {
    whileHeld(() => {
      const kept = fieldsToKeep(path);
      const patch = changeOf(kept);
      if (patch === null) return;
      mkdirSync(dirname(path), { recursive: true });
      const fields = { ...kept, ...patch };
      writeFileSync(next, JSON.stringify(fields, null, 2), { mode: 0o600 });
      renameSync(next, path);
      lastKnown.set(path, fields);
    });
  } catch (error) {
    rmSync(next, { force: true });
    const attempted = changeOf({});
    console.warn(
      `[desktop-state] couldn't save ${attempted ? Object.keys(attempted).join(", ") : "state"}; the file is unchanged: ${String(error)}`,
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

function cleanBundleIds(raw: unknown): string[] {
  if (!Array.isArray(raw)) return [];
  const seen = new Set<string>();
  const out: string[] = [];
  for (const item of raw) {
    if (typeof item !== "string" || !item || seen.has(item)) continue;
    seen.add(item);
    out.push(item);
  }
  return out;
}

export async function readDesktopState(path = PATH): Promise<DesktopState> {
  const raw = await savedFields(path);
  const seen = Array.isArray(raw["grants_seen"]) ? raw["grants_seen"] : [];
  const state: DesktopState = {
    onboarded: raw["onboarded"] === true,
    grantsSeen: seen.filter((key): key is GrantKey => typeof key === "string" && KEYS.has(key)),
  };
  if (Array.isArray(raw["automation_seen"])) {
    state.automationSeen = cleanBundleIds(raw["automation_seen"]);
  }
  return state;
}

/** Onboarding, once finished, stays finished: a launch whose read gave up on a held file starts
 * from the defaults, and its save once the file can be read again never undoes it. Nothing in
 * Atlas starts onboarding over. */
export function writeDesktopState(state: DesktopState, path = PATH): void {
  writeRaw(path, (kept) => ({
    onboarded: state.onboarded || kept["onboarded"] === true,
    grants_seen: state.grantsSeen,
    ...(state.automationSeen !== undefined
      ? { automation_seen: cleanBundleIds(state.automationSeen) }
      : {}),
  }));
}

const foldersIn = (asked: unknown): MacFolder[] =>
  MAC_FOLDERS.filter((folder) => Array.isArray(asked) && asked.includes(folder));

/** The folders the user's own press asked macOS for: macOS prompts once a folder, so one asked
 * before opens, or refuses, without a prompt ever after. */
export const readFoldersAsked = (path = PATH): MacFolder[] =>
  foldersIn(knownFields(path)?.["folders_asked"]);

/** Adds `folders` to those the file says were asked for; none is ever taken back. */
export function writeFoldersAsked(folders: readonly MacFolder[], path = PATH): void {
  writeRaw(path, (kept) => ({
    folders_asked: foldersIn([...foldersIn(kept["folders_asked"]), ...folders]),
  }));
}

/** The keys the user chose, or null when the file can't be read now. */
export function readKeyChoices(path = PATH): KeyChoices | null {
  const fields = knownFields(path);
  return fields && keyChoicesOf(fields["keys"], process.platform);
}

export function writeKeyChoices(choices: KeyChoices, path = PATH): void {
  writeRaw(path, { keys: keptKeyChoices(choices) });
}

/** Whether a press makes its sounds: on unless the user switched them off. */
export const readSounds = async (path = PATH): Promise<boolean> =>
  (await savedFields(path))["sounds"] !== false;

export function writeSounds(on: boolean, path = PATH): void {
  writeRaw(path, { sounds: on });
}

/** Whether screen recordings show the capsule: off unless the user switched it on. */
export const readCapsuleInRecordings = async (path = PATH): Promise<boolean> =>
  (await savedFields(path))["capsule_in_recordings"] === true;

export function writeCapsuleInRecordings(on: boolean, path = PATH): void {
  writeRaw(path, { capsule_in_recordings: on });
}

const countOf = (taught: unknown): number =>
  isFiniteNumber(taught) && taught > 0 ? Math.floor(taught) : 0;

/** How many presses the capsule has taught the gesture on: it teaches the
 * first three that heard words. */
export const readPressesTaught = (path = PATH): number =>
  countOf(knownFields(path)?.["presses_taught"]);

export function writePressesTaught(count: number, path = PATH): void {
  writeRaw(path, { presses_taught: count });
}

/** A count of what was taught, as each press or answer asks: read from the file once, then kept
 * here, and written only as one counts. A count the file couldn't give is read again at the next
 * count, never counted on from nothing, and one that can't be saved stands for this launch. */
function taughtCount(path: string, field: string): { taught(): number; count(): void } {
  let taught: number | null = null;
  const now = (): number | null => {
    if (taught !== null) return taught;
    const fields = knownFields(path);
    return fields && (taught = countOf(fields[field]));
  };
  return {
    taught: () => now() ?? 0,
    count: () => {
      const was = now();
      if (was === null) return;
      taught = was + 1;
      try {
        writeRaw(path, { [field]: taught });
      } catch {
        // Said in the log.
      }
    },
  };
}

/** The presses taught as each press asks as its key goes down (the first three that heard words
 * count). */
export const pressesTaught = (path = PATH) => taughtCount(path, "presses_taught");

/** The answers that said how to ask more: the first three do. */
export const answersTaught = (path = PATH) => taughtCount(path, "answers_taught");

/** Whether Atlas already switched open at login on here, the once it does it by itself. */
export const readOpenAtLoginSet = async (path = PATH): Promise<boolean> =>
  (await savedFields(path))["open_at_login_set"] === true;

export function writeOpenAtLoginSet(path = PATH): void {
  writeRaw(path, { open_at_login_set: true });
}

/** The main window's last size and place, or null when none was saved or it can't be read: the
 * window opens now, in its default place, rather than wait for the file. */
export function readWindowBounds(path = PATH): WindowBounds | null {
  const saved = knownFields(path)?.["window"];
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

export const readAudioPreferences = async (path = PATH): Promise<AudioPreferences> =>
  audioPreferences((await savedFields(path))["audio"]) ?? DEFAULT_AUDIO;

export function writeAudioPreferences({
  preferences,
  path = PATH,
}: {
  preferences: AudioPreferences;
  path?: string;
}): void {
  writeRaw(path, { audio: preferences });
}

export interface GlancePrivacyState {
  apps: string[];
  hosts: string[];
  pausedUntil: number | null;
}

function cleanBlockedList(raw: unknown): string[] {
  if (!Array.isArray(raw)) return [];
  const seen = new Set<string>();
  const out: string[] = [];
  for (const item of raw) {
    if (typeof item !== "string") continue;
    const cleaned = item.trim().toLowerCase();
    if (!cleaned || seen.has(cleaned)) continue;
    seen.add(cleaned);
    out.push(cleaned);
  }
  return out;
}

export function readGlancePrivacy(path = PATH): GlancePrivacyState {
  const fields = knownFields(path);
  const blocked = fields?.["glances_blocked"];
  const paused = fields?.["glances_paused_until"];
  const apps = isRecord(blocked) ? cleanBlockedList(blocked["apps"]) : [];
  const hosts = isRecord(blocked) ? cleanBlockedList(blocked["hosts"]) : [];
  const pausedUntil = isFiniteNumber(paused) && paused > 0 ? paused : null;
  return { apps, hosts, pausedUntil };
}

export function writeGlanceBlocked(
  blocked: { apps: string[]; hosts: string[] },
  path = PATH,
): GlancePrivacyState {
  const apps = cleanBlockedList(blocked.apps);
  const hosts = cleanBlockedList(blocked.hosts);
  writeRaw(path, { glances_blocked: { apps, hosts } });
  return readGlancePrivacy(path);
}

export function writeGlancePausedUntil(
  pausedUntil: number | null,
  path = PATH,
): GlancePrivacyState {
  const value =
    pausedUntil !== null && isFiniteNumber(pausedUntil) && pausedUntil > 0 ? pausedUntil : null;
  writeRaw(path, { glances_paused_until: value });
  return readGlancePrivacy(path);
}

export function readUpdateChannel(path = PATH): ReleaseChannel {
  const raw = knownFields(path)?.["update_channel"];
  if (raw === "canary") return "nightly";
  return isReleaseChannel(raw) ? raw : "stable";
}

export function writeUpdateChannel(channel: ReleaseChannel, path = PATH): ReleaseChannel {
  writeRaw(path, { update_channel: channel });
  return readUpdateChannel(path);
}

/** Spellings belong to one sign-in. An unreadable file leaves Dictate literal. */
export function readWriting(owner: string, path = PATH): unknown {
  const saved = knownFields(path)?.["writing"];
  return isRecord(saved) && saved.owner === owner ? saved.draft : undefined;
}

export function writeWriting(owner: string, draft: WritingDraft, path = PATH): void {
  writeRaw(path, { writing: { owner, draft } });
}

export function forgetWriting(path = PATH): void {
  writeRaw(path, (kept) => (kept["writing"] ? { writing: null } : null));
}
