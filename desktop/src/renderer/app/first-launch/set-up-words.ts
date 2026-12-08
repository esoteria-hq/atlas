// What setting Atlas up on this computer, or updating it, says: the checklist's rows, each started
// by a step of the installer (scripts/install.sh, its `--machine` step ids, in the order it runs
// them), and plain words for each way it can fail, by its exit code; the installer's own words go
// to the log.
import type { CantRunHere, EngineUpdate, SetUp } from "../../../shared/self-hosting";
import type { ComputerWord } from "../../lib/platform";

export const setUpRows = (computer: ComputerWord) =>
  [
    "Getting what Atlas runs on",
    "Getting Atlas",
    "Starting Atlas",
    `Keeping it running when your ${computer} starts`,
  ] as const;

const ROW_COUNT = setUpRows("Mac").length;

const STEP_ROW: Readonly<Record<string, number>> = {
  uv: 0,
  code: 1,
  packages: 1,
  profile: 2,
  chrome: 2,
  service: 3,
};

export type RowState = "done" | "now" | "later";

export function rowStates(setUp: SetUp): RowState[] {
  const at =
    setUp.phase === "done"
      ? ROW_COUNT
      : setUp.phase === "running"
        ? (STEP_ROW[setUp.step ?? ""] ?? 0)
        : setUp.phase === "idle"
          ? 0
          : -1;
  return Array.from({ length: ROW_COUNT }, (_, row) =>
    row < at ? "done" : row === at ? "now" : "later",
  );
}

export function downloadedWords(setUp: SetUp): string | undefined {
  return setUp.phase === "running" && setUp.downloaded !== undefined
    ? `${setUp.downloaded} MB downloaded`
    : undefined;
}

export interface Failure {
  readonly says: string;
  readonly appleTools?: true;
}

/** Why Atlas can't run on a PC, in the user's words (install.ps1's exit 4 and its reason). */
const CANT_RUN_ON_A_PC: Readonly<Record<CantRunHere, string>> = {
  administrator:
    "Atlas can't set itself up with administrator rights. If you opened Atlas with Run as administrator, close it and open it the usual way, then Try again.",
  "windows-10-on-arm":
    "Atlas needs Windows 11 on a PC with an ARM processor. Update this PC to Windows 11, then Try again.",
  "not-64-bit":
    "Atlas needs 64-bit Windows, and this PC runs 32-bit Windows, so Atlas can't run on it.",
  "old-powershell":
    "Atlas needs Windows PowerShell 5.1, which comes with Windows 10 and 11. Update Windows, then Try again.",
  "no-user-folder":
    "Windows didn't tell Atlas where your user folder is, so nothing was installed. Restart your PC, then Try again.",
};

/** The installer's exit codes (scripts/install.sh's head, which install.ps1 keeps) in the user's
 * words, on each computer that sets Atlas up on itself; a PC's exit 4 by its reason. */
export function failureOf(
  { code, reason, unstamped }: Extract<SetUp, { phase: "failed" }>,
  computer: ComputerWord,
): Failure {
  if (unstamped)
    return {
      says: "This copy of the Atlas app doesn't say which version of Atlas it was built with, so nothing was installed. Download the Atlas app again, then open it.",
    };
  switch (code) {
    case 3:
      return computer === "Mac"
        ? {
            says: "Atlas needs Apple's command line tools, which this Mac doesn't have yet. Get them, and once macOS has installed them, Try again.",
            appleTools: true,
          }
        : { says: "This computer is missing a program Atlas needs, so nothing was installed." };
    case 4:
      if (computer !== "PC") return { says: "Atlas couldn't finish setting up. Try again." };
      return {
        says: reason
          ? CANT_RUN_ON_A_PC[reason]
          : "Atlas can't run on this PC, so nothing was installed.",
      };
    case 5:
      return {
        says: `Atlas is already being set up on this ${computer}. Try again in a minute.`,
      };
    case 6:
      return { says: "Atlas couldn't download its code. Check you're online, then Try again." };
    case 7:
      return {
        says: "Atlas couldn't download what it runs on. Check you're online, then Try again.",
      };
    case 8:
      return { says: "Atlas was set up but didn't start. Try again." };
    case null:
    default:
      return { says: "Atlas couldn't finish setting up. Try again." };
  }
}

export function updateFailureOf(
  { code, unstamped }: Extract<EngineUpdate, { phase: "failed" }>,
  computer: ComputerWord,
): string {
  if (unstamped)
    return `This copy of the Atlas app doesn't say which version of Atlas it was built with, so Atlas on this ${computer} stays on the version from before. Download the Atlas app again to update it.`;
  switch (code) {
    case 5:
      return `Atlas on this ${computer} is already being updated. Try again in a minute.`;
    case 6:
    case 7:
      return `Atlas on this ${computer} couldn't download its update, so it stays on the version from before. Check you're online, then Try again.`;
    case 8:
      return `Atlas on this ${computer} didn't start again during its update, so it isn't running. Try again.`;
    case null:
    default:
      return `Atlas on this ${computer} couldn't update, so it stays on the version from before. Try again.`;
  }
}
