// The whisper-quiet 44px top bar for an Atlas Code thread: thread title on the left, window drag
// and health notice in the middle, and Changes, Terminal, and Browser toggles on the right.
import type { CodeSessionView } from "../../../contract/generated";
import { useCodeGitStatus } from "../../api/code-sessions";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { useModKey } from "../../lib/use-window-key";
import { cn } from "../../lib/utils";
import type { CodeWorkspaceTab } from "../../store/side-pane";
import { BarLine } from "../shell/TopBar";

const baseName = (path: string): string => path.replace(/\/+$/, "").split("/").pop() || path;

/** Canonical short repository name (e.g. `atlas` from `esoteria-hq/atlas`), or folder basename. */
export function repoShortName(codeSession: CodeSessionView): string {
  const repo = codeSession.repo?.trim();
  if (repo) return repo.replace(/\/+$/, "").split("/").pop() || repo;
  return baseName(codeSession.workspace_root);
}

export function CodeWorktreeBar({
  sessionId,
  title,
  lined,
  paneTab,
  browserLive = false,
  onToggleTab,
}: {
  sessionId: string;
  title: string;
  lined: boolean;
  paneTab: CodeWorkspaceTab | null;
  browserLive?: boolean;
  onToggleTab: (tab: CodeWorkspaceTab) => void;
}) {
  useModKey("j", () => onToggleTab("terminal"));
  const files = useCodeGitStatus(sessionId).data?.files ?? [];
  const added = files.reduce((sum, file) => sum + (file.added ?? 0), 0);
  const removed = files.reduce((sum, file) => sum + (file.removed ?? 0), 0);
  const hasTitle = title.trim().length > 0;
  const heading = hasTitle ? title.trim() : "New thread";

  return (
    <header
      data-code-worktree-bar=""
      className={cn(
        "flex h-11 flex-none items-center justify-between gap-2 bg-paper px-3.5",
        lined && "border-b border-hair",
      )}
    >
      <h1
        tabIndex={-1}
        title={heading}
        className={cn(
          "m-0 min-w-0 max-w-[260px] truncate text-meta outline-none",
          hasTitle ? "font-medium text-ink" : "font-normal text-ink-3",
        )}
      >
        {heading}
      </h1>
      <div aria-hidden="true" className="drag mx-2 min-w-[16px] flex-1 self-stretch" />
      <BarLine />
      <div className="flex flex-none items-center gap-1">
        <Button
          type="button"
          variant={paneTab === "changes" ? "quiet" : "faint"}
          size="sm"
          aria-label="Changes"
          aria-pressed={paneTab === "changes"}
          onClick={() => onToggleTab("changes")}
        >
          <Icon name="layers" size="xs" />
          {added > 0 || removed > 0 ? (
            <span className="flex items-center gap-1 font-mono text-faint tabular-nums">
              <span className="text-done">+{added}</span>
              <span className="text-ink-3">-{removed}</span>
            </span>
          ) : (
            <span>Changes</span>
          )}
        </Button>
        <Button
          type="button"
          variant={paneTab === "terminal" ? "quiet" : "faint"}
          size="sm"
          aria-label="Terminal"
          aria-pressed={paneTab === "terminal"}
          onClick={() => onToggleTab("terminal")}
        >
          <Icon name="term" size="xs" />
        </Button>
        <Button
          type="button"
          variant={paneTab === "browser" ? "quiet" : "faint"}
          size="sm"
          aria-label="Browser"
          aria-pressed={paneTab === "browser"}
          onClick={() => onToggleTab("browser")}
        >
          {browserLive && <span aria-hidden="true" className="h-1.5 w-1.5 rounded-full bg-done" />}
          <Icon name="eye" size="xs" />
          <span>Browser</span>
        </Button>
      </div>
    </header>
  );
}
