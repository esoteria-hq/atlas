// What setting Atlas up on this computer, or updating it, says: the checklist's rows, each started
// by a step of the installer (scripts/install.sh, its `--machine` step ids, in the order it runs
// them), and plain words for each way it can fail, by its exit code; the installer's own words go
// to the log.
import type { SetUp } from "../../../shared/self-hosting";
import type { ComputerWord } from "../../lib/platform";

/** The checklist, in order, with this computer as the copy calls it. */
export const setUpRows = (computer: ComputerWord) =>
  [
    "Getting what Atlas runs on",
    "Getting Atlas",
    "Starting Atlas",
    `Keeping it running when your ${computer} starts`,
  ] as const;

const ROW_COUNT = setUpRows("Mac").length;

/** Which row each of the installer's steps is part of: Python and Atlas's packages are part of
 * getting Atlas, its code's own; Atlas's Chrome starts with Atlas; the service both starts the
 * engine and keeps it running. */
const STEP_ROW: Readonly<Record<string, number>> = {
  uv: 0,
  code: 1,
  packages: 1,
  profile: 2,
  chrome: 2,
  service: 3,
};

export type RowState = "done" | "now" | "later";

/** Each row's state, from how far setting up got: rows before the installer's step are done. Not
 * started yet reads as its first moment: the screen shows only once a press started it, and main's
 * first word may come after the screen's first frame. */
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

/** What a failure says: what went wrong, and what the user does next. `appleTools` when the fix
 * is Apple's command line tools, which macOS installs when asked. */
export interface Failure {
  readonly says: string;
  readonly appleTools?: true;
}

/** The installer's exit codes (scripts/install.sh's head, which install.ps1 keeps) in the user's
 * words, on each computer that sets Atlas up on itself. */
export function failureOf(code: number | null, computer: ComputerWord): Failure {
  switch (code) {
    case 3:
      return computer === "Mac"
        ? {
            says: "Atlas needs Apple's command line tools, which this Mac doesn't have yet. Get them, and once macOS has installed them, Try again.",
            appleTools: true,
          }
        : { says: "This computer is missing a program Atlas needs, so nothing was installed." };
    // install.ps1 can't tell the app which: an app opened as administrator, or an ARM PC on
    // Windows 10, which can't run the x64 engine.
    case 4:
      return computer === "PC"
        ? {
            says: "Atlas can't set itself up with administrator rights. If you opened Atlas with Run as administrator, close it and open it the usual way, then Try again. On a PC with an ARM processor, Atlas needs Windows 11.",
          }
        : { says: "Atlas couldn't finish setting up. Try again." };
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

/** What a failed update of Atlas on this computer says, by the installer's exit code. Until the
 * engine's restart (exit 8) the version from before still runs. */
export function updateFailureOf(code: number | null, computer: ComputerWord): string {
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
