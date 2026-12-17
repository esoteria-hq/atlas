// What the Code landing's composer starts a job with: where it works, which harness runs it, how
// freely it acts, and whether it edits a worktree or the folder itself.
export type CodingTarget =
  | {
      kind: "folder";
      path: string;
      name: string;
      branch?: string | null | undefined;
      repo?: string | null | undefined;
    }
  | { kind: "repo"; repo: string; name: string }
  | { kind: "new_repo"; name: string };

export type CodingMode = "plan" | "build" | "auto";
type CodingWorkspaceMode = "worktree" | "direct";

export interface CodingComposerConfig {
  target: CodingTarget | null;
  agent: string | null;
  mode: CodingMode;
  workspaceMode: CodingWorkspaceMode;
}

export const INITIAL_CODING_CONFIG: CodingComposerConfig = {
  target: null,
  agent: null,
  mode: "build",
  workspaceMode: "worktree",
};

export function targetKey(target: CodingTarget | null): string {
  if (!target) return "";
  if (target.kind === "folder") return `folder:${target.path}`;
  return target.kind === "repo" ? `repo:${target.repo}` : "new";
}
