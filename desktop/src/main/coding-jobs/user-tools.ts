// The user's own programs a coding job uses outside its box, found by their login shell: their
// coding agent, git, which every job works with, and gh, which opens its pull request at its end
// (`push.ts`).
import { computerWordOf } from "../../shared/computer-word";
import { DeviceRefused } from "../device/asks";
import type { Run } from "./push";
import { onGitHub, type SideCopy } from "./side-copy";

const COMPUTER = computerWordOf(process.platform);

/** Where the user's shell finds `command`; null where it finds none. */
export async function foundBy(run: Run, home: string, command: string): Promise<string | null> {
  const said = await run(`command -v ${command}`, home);
  return (said.code === 0 && said.output.trim().split("\n")[0]) || null;
}

/** Refuses a start (`DeviceRefused`) where git isn't installed. */
export async function refuseWithoutGit(run: Run, home: string): Promise<void> {
  if (await foundBy(run, home, "git")) return;
  throw new DeviceRefused(
    "not_found",
    `git isn't installed on this ${COMPUTER}, so the job didn't start: Atlas works in the repository with the user's own git. Once they install it, the job can start.`,
  );
}

/** What a start says up front while gh is missing: its end pushes the branch but opens no pull
 * request. Null where gh is there, or the job opens none anyway (a new project, a Project folder
 * whose origin isn't GitHub). The job still runs: only its pull request waits on gh. */
export async function withoutGh(
  run: Run,
  home: string,
  repo: string | null,
  side: SideCopy | null,
): Promise<string | null> {
  const opensPullRequest = repo !== null || (side !== null && (await onGitHub(run, side)));
  if (!opensPullRequest || (await foundBy(run, home, "gh"))) return null;
  return `GitHub's command-line tool (gh) isn't installed on this ${COMPUTER}, so unless the user installs it and signs in before the job ends, Atlas pushes its branch but opens no pull request.`;
}
