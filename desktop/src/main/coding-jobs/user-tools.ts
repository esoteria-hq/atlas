// The user's own programs a coding job uses outside its box, found by their login shell: their
// coding agent, git, which every job works with, and gh, which opens its pull request at its end
// (`push.ts`).
import type { CodingHarnessSpec, MacCodingAgent } from "../../contract/generated";
import { COMPUTER } from "../computer-word";
import { DeviceRefused } from "../device/asks";
import { PROGRAMS, quoted } from "./programs";
import type { Run } from "./push";
import { onGitHub, type SideCopy } from "./side-copy";

const SIMPLE_COMMAND = /^[A-Za-z0-9._+-]+$/;

/** Where the user's shell finds `command`; null where it finds none. */
export async function foundBy(run: Run, home: string, command: string): Promise<string | null> {
  const probe = command.includes("/")
    ? `[ -x ${quoted(command)} ] && printf '%s\\n' ${quoted(command)}`
    : SIMPLE_COMMAND.test(command)
      ? `command -v ${command}`
      : `command -v -- ${quoted(command)}`;
  const said = await run(probe, home);
  if (said.code !== 0) return null;
  return (
    said.output
      .trim()
      .split("\n")
      .map((line) => line.trim())
      .filter(Boolean)
      .at(-1) ?? null
  );
}

const ATLAS_NAME = "Atlas's coding agent";

/** Display name for a local coding job's agent. */
export function agentNameOf(agent: MacCodingAgent, harness?: CodingHarnessSpec | null): string {
  if (agent === "atlas") return ATLAS_NAME;
  if (agent === "acp" && harness) return harness.name;
  return PROGRAMS[agent].name;
}

/** Resolves the coding agent executable for `agent` (OpenCode, managed Pi, or user-installed
 * harness). */
export async function resolveAgentBinary(
  run: Run,
  home: string,
  openCode: () => Promise<string>,
  agent: MacCodingAgent,
  harness?: CodingHarnessSpec | null,
  pi?: () => Promise<string>,
): Promise<string | null> {
  if (agent === "atlas") return openCode();
  const cmd = agent === "acp" ? harness?.command : PROGRAMS[agent].command;
  if (!cmd) return null;
  const found = await foundBy(run, home, cmd);
  if (found) return found;
  if (agent === "pi" && pi) return pi();
  return null;
}

/** Probes a bounded list of coding harness executables on PATH or by absolute path. */
export async function checkCommands(
  run: Run,
  home: string,
  commands: readonly string[],
): Promise<Record<string, boolean>> {
  const installed: Record<string, boolean> = {};
  const valid = /^[A-Za-z0-9._/@+:-]{1,200}$/;
  for (const cmd of commands) {
    if (!valid.test(cmd) || cmd.split("/").includes("..")) {
      installed[cmd] = false;
      continue;
    }
    installed[cmd] = (await foundBy(run, home, cmd)) !== null;
  }
  return installed;
}

/** Refuses a start (`DeviceRefused`) where git isn't installed. */
export async function refuseWithoutGit(run: Run, home: string): Promise<void> {
  if (await foundBy(run, home, "git")) return;
  throw new DeviceRefused(
    "not_found",
    `git isn't installed on this ${COMPUTER}, so the job didn't start: Atlas works in the repository with this ${COMPUTER}'s own git. Once git is installed, the job can start.`,
  );
}

/** What a start says up front while gh is missing or signed out: its end pushes the branch but
 * opens no pull request. Null where gh is there and signed in, or the job opens none anyway (a
 * new project, a Project folder whose origin isn't GitHub). The sign-in is read from gh's own
 * settings and keyring, never asked of GitHub, and its token never leaves gh. The job still runs:
 * only its pull request waits on gh. */
export async function withoutGh(
  run: Run,
  home: string,
  repo: string | null,
  side: SideCopy | null,
): Promise<string | null> {
  const opensPullRequest = repo !== null || (side !== null && (await onGitHub(run, side)));
  if (!opensPullRequest) return null;
  if (!(await foundBy(run, home, "gh"))) {
    return `GitHub's command-line tool (gh) isn't installed on this ${COMPUTER}, so unless the user installs it and signs in before the job ends, Atlas pushes its branch but opens no pull request.`;
  }
  const signedIn = await run("gh auth token --hostname github.com >/dev/null", home);
  if (signedIn.code === 0) return null;
  return `GitHub's command-line tool (gh) isn't signed in on this ${COMPUTER}, so unless the user signs in with \`gh auth login\` before the job ends, Atlas pushes its branch but opens no pull request.`;
}
