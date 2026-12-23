// The whisper-quiet 44px top bar for an Atlas Code thread: thread title on the left, window drag
// and health notice in the middle, and one quiet workspace diff-stat toggle on the right.
import type { ReactNode } from "react";
import { useStore } from "@nanostores/react";
import { atom } from "nanostores";
import { use } from "react";
import type { CodeSessionView } from "../../../contract/generated";
import { useCodeGitStatus } from "../../api/code-sessions";
import { useTeammates } from "../../api/teammates";
import { Icon } from "../../components/icon";
import { useModKey } from "../../lib/use-window-key";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";
import { type CodeWorkspaceTab, SidePaneContext, type SidePaneState } from "../../store/side-pane";
import { BarLine } from "../shell/TopBar";
import { MergeWorktreeControl } from "./CodeWorkspaceActions";

const NO_PANE = atom<SidePaneState>({ bySession: {} });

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
  teammateId = null,
  teammateName = null,
  lined,
  paneTab,
  lastTab,
  browserLive = false,
  onToggleTab,
  end,
}: {
  /** What the bar ends with: the page's orb. */
  end?: ReactNode;
  sessionId: string;
  title: string;
  teammateId?: string | null | undefined;
  teammateName?: string | null | undefined;
  lined: boolean;
  paneTab: CodeWorkspaceTab | null;
  lastTab?: CodeWorkspaceTab | undefined;
  browserLive?: boolean;
  onToggleTab: (tab: CodeWorkspaceTab) => void;
}) {
  useModKey("j", () => onToggleTab("terminal"));
  const navigator = useNavigator();
  const roster = useTeammates({ includeHidden: true }).data ?? [];
  const owner = teammateId ? (roster.find((member) => member.id === teammateId) ?? null) : null;
  const ownerLabel = teammateName?.trim() || owner?.name || null;
  const sidePane = use(SidePaneContext);
  const paneState = useStore(sidePane?.$pane ?? NO_PANE);
  const rememberedTab =
    lastTab ?? (sidePane ? sidePane.of(paneState, sessionId).lastCodeTab : undefined) ?? "changes";
  const files = useCodeGitStatus(sessionId).data?.files ?? [];
  const added = files.reduce((sum, file) => sum + (file.added ?? 0), 0);
  const removed = files.reduce((sum, file) => sum + (file.removed ?? 0), 0);
  const hasTitle = title.trim().length > 0;
  const heading = hasTitle ? title.trim() : "New thread";
  const open = paneTab !== null;

  return (
    <header
      data-code-worktree-bar=""
      className={cn(
        "flex h-11 flex-none items-center justify-between gap-2 bg-paper-2 px-3.5",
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
      {ownerLabel && (
        <button
          type="button"
          data-raw="chip"
          data-code-teammate-link=""
          disabled={!owner}
          title={owner ? `Open ${ownerLabel}` : `Started by ${ownerLabel}`}
          onClick={() => {
            if (owner) navigator.go("session", { id: owner.session_id });
          }}
          className={cn(
            "inline-flex flex-none items-center rounded-[6px] border border-hair bg-paper px-2 py-0.5 text-faint text-ink-3 transition-colors outline-none focus-visible:ring-2 focus-visible:ring-ink",
            owner && "hover:bg-paper-3 hover:text-ink",
          )}
        >
          From {ownerLabel}
        </button>
      )}
      <div aria-hidden="true" className="drag mx-2 min-w-[16px] flex-1 self-stretch" />
      <BarLine />
      <MergeWorktreeControl sessionId={sessionId} />
      <button
        type="button"
        data-raw="tile"
        data-code-workspace-toggle=""
        aria-label="Toggle workspace panel"
        aria-pressed={open}
        title={open ? "Hide workspace panel" : "Show workspace panel"}
        onClick={() => onToggleTab(paneTab ?? rememberedTab)}
        className={cn(
          "inline-flex flex-none items-center gap-1.5 rounded-[6px] px-2 py-1 text-meta transition-colors outline-none hover:bg-paper-3 hover:text-ink focus-visible:ring-2 focus-visible:ring-ink",
          open || browserLive ? "text-ink" : "text-ink-3",
          open && "bg-paper-3",
        )}
      >
        <Icon name="panel" size="s" />
        {added > 0 || removed > 0 ? (
          <span className="flex items-center gap-1 font-mono text-faint">
            <span className="text-done">+{added}</span>
            <span className="text-ink-3">-{removed}</span>
          </span>
        ) : (
          <span>Workspace</span>
        )}
        {browserLive && <span aria-hidden="true" className="h-1.5 w-1.5 rounded-full bg-done" />}
      </button>
      {end}
    </header>
  );
}
