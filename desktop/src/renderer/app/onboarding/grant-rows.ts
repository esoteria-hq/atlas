// The permissions Atlas asks for, as rows (old Atlas apps/desktop/src/renderer/lib/setup-grants.ts).
// Onboarding's rows (`onboardingRows`): the four that talking to Atlas needs, which hold Open
// Atlas until allowed (the microphone, and on a Mac Accessibility, Input Monitoring and Screen
// Recording), then two the user may allow now or later: their calls (meeting audio and calls in
// the browser, one row) and their files (Files' folders, each with macOS's own prompt)
// (docs/adr/2026-11-13-onboarding-asks-for-folders-and-requires-four.md). Settings › This Mac
// and Let Atlas back in list every permission on its own (`rowsFor`), Full Disk Access among
// them. Each row says why in one short line and how it is asked ("Allow" shows a prompt; "Turn
// on" is a switch in System Settings). A row this computer can't read never holds the user.
import type { GrantKey, GrantState, GrantStates } from "../../../preload/bridge";
import type { IconName } from "../../components/icon";
import { composeKeyOf, composeKeyWords } from "../../lib/compose-key";
import { dictateKeyName } from "../../lib/platform";

export interface GrantRow {
  key: GrantKey;
  /** Permissions asked and read with `key`, as one row: the two a recorded call needs. */
  with?: readonly GrantKey[];
  /** Its row in Settings › This Mac, as the app map (`atlas/ui_map.json`) names it. */
  anchor: string;
  title: string;
  body: string;
  /** A prompt the system shows, or a switch the rep turns on in System Settings. */
  kind: "prompt" | "switch";
  icon: IconName;
  /** The user may go on while it is off: the website's microphone, as they can type there, and
   * onboarding's calls and files, asked again where each is switched on. */
  optional?: true;
}

/** Every row; Screen Recording names the rep's own Compose key as it is now. */
const allRows = (): readonly GrantRow[] => [
  {
    key: "mic",
    anchor: "permission-mic",
    title: "Microphone",
    body:
      window.atlas.platform === "web"
        ? "So Atlas can hear you when you talk to it here."
        : `Hears you when you hold ${dictateKeyName()} to dictate, or ${composeKeyWords(composeKeyOf(window.atlas.keys.now()))} to talk to Atlas.`,
    kind: "prompt",
    icon: "mic",
  },
  {
    key: "accessibility",
    anchor: "permission-accessibility",
    title: "Accessibility",
    body: "Writes drafts where your cursor is, and reads the window you're using.",
    kind: "switch",
    icon: "hand",
  },
  {
    key: "input_monitoring",
    anchor: "permission-input-monitoring",
    title: "Input Monitoring",
    body: `Notices ${dictateKeyName()} in any app, not just inside Atlas.`,
    kind: "switch",
    icon: "key",
  },
  {
    key: "screen_recording",
    anchor: "permission-screen-recording",
    title: "Screen Recording",
    // What the look is for (P19), with the user's own key: only what Compose does with it.
    body: `When you ${composeKeyWords(composeKeyOf(window.atlas.keys.now()))}, Atlas looks at the window you're in, so you can ask about what's on your screen.`,
    kind: "switch",
    icon: "eye",
  },
  {
    key: "meeting_audio",
    anchor: "permission-meeting-audio",
    title: "Meeting audio",
    body: "Hears the other people on a call you record. Your microphone hears only you.",
    kind: "prompt",
    icon: "wave",
  },
  {
    key: "browser_calls",
    anchor: "permission-browser-calls",
    title: "Calls in your browser",
    body: "Notices when you join a Meet, Zoom or Teams call in your browser, so Atlas can offer to record it.",
    kind: "prompt",
    icon: "globe",
  },
  {
    key: "folders",
    anchor: "permission-folders",
    title: "Files and folders",
    body: FOLDERS_SAY,
    kind: "prompt",
    icon: "folder",
  },
  {
    key: "full_disk_access",
    anchor: "permission-full-disk-access",
    title: "Full Disk Access",
    body: "Lets Atlas read your texts and look things up in your other apps.",
    kind: "switch",
    icon: "lock",
  },
];

const FOLDERS_SAY = "Desktop, Documents and Downloads. macOS asks once for each.";

/** Talking to Atlas needs these; Open Atlas waits for each. */
const NEEDED: readonly GrantKey[] = [
  "mic",
  "accessibility",
  "input_monitoring",
  "screen_recording",
];

/** Onboarding's two rows the user may allow now or later. */
const laterRows = (): readonly GrantRow[] => [
  {
    key: "meeting_audio",
    with: ["browser_calls"],
    anchor: "permission-meeting-audio",
    title: "Your calls",
    body: "Records both sides of a Meet, Zoom or Teams call.",
    kind: "prompt",
    icon: "wave",
    optional: true,
  },
  {
    key: "folders",
    anchor: "permission-folders",
    title: "Your files",
    body: FOLDERS_SAY,
    kind: "prompt",
    icon: "folder",
    optional: true,
  },
];

/** Onboarding's rows: the needed ones, then on a Mac the two for later. Windows and the website
 * ask only for the microphone. */
export function onboardingRows(windows: boolean): readonly GrantRow[] {
  const needed = rowsFor(windows).filter((row) => NEEDED.includes(row.key));
  return windows || window.atlas.platform === "web" ? needed : [...needed, ...laterRows()];
}

/** Every permission a row asks for and reads. */
export const rowKeys = (row: GrantRow): readonly GrantKey[] => [row.key, ...(row.with ?? [])];

/** A row's state over its permissions: refused when any is, not asked when any is, allowed when
 * the rest are; one this computer can't read doesn't count unless none can be read. */
export function rowState(row: GrantRow, states: GrantStates | null): GrantState | undefined {
  if (!states) return undefined;
  const read = rowKeys(row)
    .map((key) => states[key])
    .filter((state) => state !== "unknown");
  if (read.length === 0) return "unknown";
  if (read.includes("denied")) return "denied";
  return read.includes("prompt") ? "prompt" : "granted";
}

/** Windows and the website ask only for the microphone; neither has a switch to turn on. At the
 * website the rep can type instead, so the microphone never holds them. */
export const rowsFor = (windows: boolean): readonly GrantRow[] =>
  window.atlas.platform === "web"
    ? allRows()
        .filter((row) => row.key === "mic")
        .map((row) => ({ ...row, optional: true as const }))
    : windows
      ? allRows().filter((row) => row.key === "mic")
      : allRows();

/** The rows this computer has: meeting audio on its own only where macOS can say it (14.2 or
 * newer, where meetings record), so not before the first read is in. */
export const shownRows = (rows: readonly GrantRow[], states: GrantStates | null): GrantRow[] =>
  rows.filter(
    (row) =>
      row.key !== "meeting_audio" ||
      row.with !== undefined ||
      (states !== null && states.meeting_audio !== "unknown"),
  );

/** The rows for the permissions macOS took away, or every row when none is named. */
export function lostRows(windows: boolean, lost: readonly GrantKey[]): readonly GrantRow[] {
  const rows = rowsFor(windows).filter((row) => lost.includes(row.key));
  return rows.length ? rows : rowsFor(windows);
}

export const askWord = (row: GrantRow): string => (row.kind === "prompt" ? "Allow" : "Turn on");

/** What Full Disk Access, still off after its ask, says under its row: macOS takes it in only when
 * Atlas opens again, and may not list Atlas until it is added. Every other row says nothing: its
 * one key asks again (Turn on clears an old switch first), and the row turns to Allowed by itself
 * once macOS says so. */
export function stuckSwitch(row: GrantRow): { says: string; reopen: boolean } | null {
  if (row.key !== "full_disk_access") return null;
  return {
    says: "Switch Atlas on in System Settings, then reopen Atlas. Atlas not in the list? Press + and choose Atlas in Applications.",
    reopen: true,
  };
}

/** Nothing left to ask: Done, and "All set." Nothing until the first read is in. */
export const allAllowed = (rows: readonly GrantRow[], states: GrantStates | null): boolean =>
  !!states && rows.every((row) => rowState(row, states) === "granted");

/** A switch still off, so the rep is pointed at System Settings. */
export const switchStillOff = (rows: readonly GrantRow[], states: GrantStates | null): boolean =>
  rows.some((row) => row.kind === "switch" && rowState(row, states) !== "granted");

/** The rep may go on: every row allowed, or one this computer can't read. Nothing until the first
 * read is in. */
export const readyToGoOn = (rows: readonly GrantRow[], states: GrantStates | null): boolean =>
  !!states &&
  rows.every((row) => row.optional || ["granted", "unknown"].includes(rowState(row, states) ?? ""));

/** How many of the rows that hold Open Atlas are allowed, or can't be read, of how many. */
export function neededProgress(
  rows: readonly GrantRow[],
  states: GrantStates | null,
): { allowed: number; of: number } {
  const needed = rows.filter((row) => !row.optional);
  const allowed = needed.filter((row) =>
    ["granted", "unknown"].includes(rowState(row, states) ?? ""),
  ).length;
  return { allowed, of: needed.length };
}

const COUNT = ["no", "one", "two", "three"];

/** Let Atlas back in's lead, for how many permissions macOS turned off. */
export function lostLead(lost: number): string {
  if (lost === 0) return "Here is every permission Atlas uses. Turn on any that are off.";
  const it = lost === 1 ? "it" : "them";
  return `Your Mac turned ${COUNT[lost] ?? lost} of Atlas's permissions off. This usually happens when Atlas updates. Turn ${it} back on and everything works as before.`;
}

export const ALL_SET = "All set. Atlas can hear you and work in any app.";
