// The permissions Atlas asks for, as rows
// (docs/adr/2026-11-13-onboarding-asks-for-folders-and-requires-four.md).
import type { GrantKey, GrantState, GrantStates } from "../../../preload/bridge";
import type { IconName } from "../../components/icon";
import { composeKeyOf, composeKeyWords } from "../../lib/compose-key";
import { dictateKeyName } from "../../lib/platform";

export interface GrantRow {
  key: GrantKey;
  with?: readonly GrantKey[];
  /** Its row's name in the app map (`atlas/ui_map.json`). */
  anchor: string;
  title: string;
  body: string;
  kind: "prompt" | "switch";
  icon: IconName;
  optional?: true;
}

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

const NEEDED: readonly GrantKey[] = [
  "mic",
  "accessibility",
  "input_monitoring",
  "screen_recording",
];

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

export function onboardingRows(windows: boolean): readonly GrantRow[] {
  const needed = rowsFor(windows).filter((row) => NEEDED.includes(row.key));
  return windows || window.atlas.platform === "web" ? needed : [...needed, ...laterRows()];
}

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

export const rowsFor = (windows: boolean): readonly GrantRow[] =>
  window.atlas.platform === "web"
    ? allRows()
        .filter((row) => row.key === "mic")
        .map((row) => ({ ...row, optional: true as const }))
    : windows
      ? allRows().filter((row) => row.key === "mic")
      : allRows();

/** Meeting audio has a row of its own only where macOS can read it (14.2 or newer). */
export const shownRows = (rows: readonly GrantRow[], states: GrantStates | null): GrantRow[] =>
  rows.filter(
    (row) =>
      row.key !== "meeting_audio" ||
      row.with !== undefined ||
      (states !== null && states.meeting_audio !== "unknown"),
  );

export function lostRows(windows: boolean, lost: readonly GrantKey[]): readonly GrantRow[] {
  const rows = rowsFor(windows).filter((row) => lost.includes(row.key));
  return rows.length ? rows : rowsFor(windows);
}

export const askWord = (row: GrantRow): string => (row.kind === "prompt" ? "Allow" : "Turn on");

/** macOS applies Full Disk Access only when Atlas reopens, and may not list Atlas until it is added. */
export function stuckSwitch(row: GrantRow): { says: string; reopen: boolean } | null {
  if (row.key !== "full_disk_access") return null;
  return {
    says: "Switch Atlas on in System Settings, then reopen Atlas. Atlas not in the list? Press + and choose Atlas in Applications.",
    reopen: true,
  };
}

export const allAllowed = (rows: readonly GrantRow[], states: GrantStates | null): boolean =>
  !!states && rows.every((row) => rowState(row, states) === "granted");

export const switchStillOff = (rows: readonly GrantRow[], states: GrantStates | null): boolean =>
  rows.some((row) => row.kind === "switch" && rowState(row, states) !== "granted");

export const readyToGoOn = (rows: readonly GrantRow[], states: GrantStates | null): boolean =>
  !!states &&
  rows.every((row) => row.optional || ["granted", "unknown"].includes(rowState(row, states) ?? ""));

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

export function lostLead(lost: number): string {
  if (lost === 0) return "Here is every permission Atlas uses. Turn on any that are off.";
  const it = lost === 1 ? "it" : "them";
  return `Your Mac turned ${COUNT[lost] ?? lost} of Atlas's permissions off. This usually happens when Atlas updates. Turn ${it} back on and everything works as before.`;
}

export const ALL_SET = "All set. Atlas can hear you and work in any app.";
