// The unified 44px top bar for an Atlas Code worktree session: thread title, branch and repo
// controls on the left, window drag and health notice in the middle, and Changes, Terminal, and
// Commit actions on the right.
import type { CodeSessionView } from "../../../contract/generated";
import { useCodeGitStatus } from "../../api/code-sessions";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { BarLine } from "../shell/TopBar";
import { BranchMenu, RepoMenu, useCodeSessionControls } from "./CodeComposerControls";

const baseName = (path: string): string => path.replace(/\/+$/, "").split("/").pop() || path;

/** Canonical short repository name (e.g. `atlas` from `esoteria-hq/atlas`), or folder basename. */
export function repoShortName(codeSession: CodeSessionView): string {
  const repo = codeSession.repo?.trim();
  if (repo) return repo.replace(/\/+$/, "").split("/").pop() || repo;
  return baseName(codeSession.workspace_root);
}

export function CodeWorktreeBar({
  codeSession,
  sessionId,
  title,
  changesOpen,
  terminalOpen,
  onToggleChanges,
  onToggleTerminal,
  onCommit,
  onDetachRepo,
}: {
  codeSession: CodeSessionView;
  sessionId: string;
  title: string;
  changesOpen: boolean;
  terminalOpen: boolean;
  onToggleChanges: () => void;
  onToggleTerminal: () => void;
  onCommit: () => void;
  onDetachRepo: () => void;
}) {
  const controls = useCodeSessionControls(sessionId, onDetachRepo);
  const files = useCodeGitStatus(sessionId).data?.files ?? [];
  const added = files.reduce((sum, file) => sum + (file.added ?? 0), 0);
  const removed = files.reduce((sum, file) => sum + (file.removed ?? 0), 0);
  const worktreeBase = baseName(codeSession.workspace_root);
  const hasTitle = title.trim().length > 0;
  const heading = title.trim() || repoShortName(codeSession);

  return (
    <header
      data-code-worktree-bar=""
      className="flex h-11 flex-none items-center justify-between gap-2 border-b border-hair bg-paper px-3.5"
    >
      <div className="flex min-w-0 items-center gap-1.5">
        <h1
          tabIndex={-1}
          title={heading}
          className={
            hasTitle
              ? "m-0 min-w-0 max-w-[220px] truncate text-meta font-semibold text-ink outline-none"
              : "sr-only"
          }
        >
          {heading}
        </h1>
        <RepoMenu
          codeSession={codeSession}
          onUpdate={controls.onUpdate}
          onDetach={controls.onDetach}
        />
        <BranchMenu
          codeSession={codeSession}
          sessionId={sessionId}
          worktreeLabel={worktreeBase}
          onUpdate={controls.onUpdate}
          onSwitchBranch={controls.onSwitchBranch}
        />
        <span className="hidden rounded-[6px] bg-paper-2 px-1.5 py-0.5 text-faint text-ink-3 min-[980px]:inline">
          {codeSession.device_id ? "Connected Mac" : "Local"}
        </span>
      </div>
      <div aria-hidden="true" className="drag mx-1 min-w-[16px] flex-1 self-stretch" />
      <BarLine />
      <div className="flex flex-none items-center gap-1.5">
        <Button
          type="button"
          variant={changesOpen ? "quiet" : "faint"}
          size="sm"
          aria-pressed={changesOpen}
          onClick={onToggleChanges}
        >
          <Icon name="layers" size="xs" />
          <span>Changes{files.length > 0 ? ` (${files.length})` : ""}</span>
          {(added > 0 || removed > 0) && (
            <span className="flex items-center gap-1 font-mono text-faint tabular-nums">
              <span className="text-done">+{added}</span>
              <span className="text-ink-3">-{removed}</span>
            </span>
          )}
        </Button>
        <Button
          type="button"
          variant={terminalOpen ? "quiet" : "faint"}
          size="sm"
          aria-pressed={terminalOpen}
          onClick={onToggleTerminal}
        >
          <Icon name="term" size="xs" />
          Terminal
        </Button>
        {files.length > 0 && (
          <Button type="button" variant="primary" size="sm" onClick={onCommit}>
            Commit
          </Button>
        )}
      </div>
    </header>
  );
}
