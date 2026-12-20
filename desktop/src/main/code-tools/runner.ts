// Atlas Code sandboxed workspace tool runner composing file, search, shell, git, script, and
// skill handlers for all 15 `code.*` device methods.
import type { JobBox } from "../coding-jobs/job-box";
import { type DeviceHandlers, DeviceRefused } from "../device/asks";
import { createFileOps } from "./file-ops";
import { createGitOps } from "./git-ops";
import { createScriptOps } from "./script-ops";
import { createSearchOps } from "./search-ops";
import { createShellOps } from "./shell-ops";
import { preloadShellAstParser } from "./shell-policy";
import { createSkillsOps } from "./skills-ops";
import { DEFAULT_MAX_INLINE_CHARS } from "./workspace";

export type CodeToolHandlers = Pick<
  DeviceHandlers,
  | "code.read"
  | "code.edit"
  | "code.write"
  | "code.grep"
  | "code.glob"
  | "code.shell"
  | "code.shell_check"
  | "code.shell_stop"
  | "code.git_context"
  | "code.git_status"
  | "code.git_diff"
  | "code.git_worktrees"
  | "code.git_action"
  | "code.script"
  | "code.skills"
  | "code.checkpoint_snapshot"
  | "code.checkpoint_restore"
  | "code.diff_snapshot"
  | "code.archive_segment"
  | "code.worktree_create"
  | "code.worktree_finalize"
>;

export interface CodeToolsOptions {
  maxInlineChars?: number;
  rgBinary?: string | null;
  tempsDir?: string;
}

export interface CodeToolsPorts {
  home: string;
  env: Record<string, string | undefined>;
  shell: (command: string) => { program: string; args: string[] };
  boxShell: (command: string) => { program: string; args: string[] };
  box?: JobBox;
  offLimits?: (real: string) => boolean;
  stop?: (pid: number) => Promise<void>;
  killNow?: (pid: number) => void;
  options?: CodeToolsOptions;
}

export interface LocalCodeTools {
  handlers: CodeToolHandlers;
  busy(): boolean;
  stopAll(): void;
}

/** Creates the 15 sandboxed workspace `code.*` handlers and their background-job lifecycle
 * hooks. */
export function localCodeTools(ports: CodeToolsPorts): LocalCodeTools {
  void preloadShellAstParser();
  const maxInlineChars = ports.options?.maxInlineChars ?? DEFAULT_MAX_INLINE_CHARS;
  const fileHandlers = createFileOps({
    env: ports.env,
    offLimits: ports.offLimits,
    maxInlineChars,
  });
  const searchHandlers = createSearchOps({
    offLimits: ports.offLimits,
    maxInlineChars,
    rgBinary: ports.options?.rgBinary,
  });
  const shellOps = createShellOps({
    env: ports.env,
    shell: ports.shell,
    boxShell: ports.boxShell,
    box: ports.box,
    offLimits: ports.offLimits,
    stop: ports.stop,
    killNow: ports.killNow,
    maxInlineChars,
    tempsDir: ports.options?.tempsDir,
  });

  const gitHandlers = createGitOps({ env: ports.env, offLimits: ports.offLimits });
  const skillsHandlers = createSkillsOps({ offLimits: ports.offLimits });
  const scriptOps = createScriptOps({
    env: ports.env,
    shell: ports.shell,
    boxShell: ports.boxShell,
    box: ports.box,
    offLimits: ports.offLimits,
    stop: ports.stop,
    killNow: ports.killNow,
    rgBinary: ports.options?.rgBinary,
    tempsDir: ports.options?.tempsDir,
    maxInlineChars,
  });

  return {
    handlers: {
      ...fileHandlers,
      ...searchHandlers,
      ...shellOps.handlers,
      ...gitHandlers,
      ...skillsHandlers,
      ...scriptOps.handlers,
      "code.checkpoint_snapshot": async () => ({ tree_sha: null }),
      "code.checkpoint_restore": async () => {
        throw new DeviceRefused("failed", "Checkpoint restore not yet wired on desktop.");
      },
      "code.diff_snapshot": async () => ({
        branch: "",
        status_short: "",
        diff: "",
        truncated: false,
      }),
      "code.archive_segment": async () => ({ path: null }),
      "code.worktree_create": async () => {
        throw new DeviceRefused("failed", "Isolated worktree creation not yet wired on desktop.");
      },
      "code.worktree_finalize": async () => {
        throw new DeviceRefused(
          "failed",
          "Isolated worktree finalization not yet wired on desktop.",
        );
      },
    },
    busy: () => shellOps.busy() || scriptOps.busy(),
    stopAll: () => {
      shellOps.stopAll();
      scriptOps.stopAll();
    },
  };
}
