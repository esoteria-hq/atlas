// Atlas Code's seamless composer: the model, reviewer, and context controls inside the box, the
// workspace strip under it (machine, repo, branch, approval), the header's Code pills, and the
// quiet Attach repo key that turns any chat into a code session. Nothing here draws in a normal
// chat: a chat without a workspace only gets Attach repo.
import { useQuery } from "@tanstack/react-query";
import { type KeyboardEvent, type ReactNode, useState } from "react";
import type {
  CodeApprovalMode,
  CodeEffort,
  CodeSessionUpdateParams,
  CodeSessionView,
} from "../../../contract/generated";
import { reason } from "../../api";
import {
  useCodeGitRepos,
  useCodeGitStatus,
  useCodeGitWorktrees,
  useCodeGitAction,
  useCodeSessionUpdate,
} from "../../api/code-sessions";
import { useEngine } from "../../api/engine-context";
import { modelKeyQuery } from "../../api/model-key";
import { Icon, type IconName } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "../../components/ui/dropdown-menu";
import { cn } from "../../lib/utils";

type CodeSessionPatch = Omit<CodeSessionUpdateParams, "request_key" | "session_id">;

type Approval = { mode: CodeApprovalMode; label: string; says: string };
const ASK: Approval = { mode: "ask", label: "Ask", says: "Ask: approve edits & mutating commands" };
const APPROVALS: readonly Approval[] = [
  { mode: "plan", label: "Plan", says: "Plan: read-only" },
  ASK,
  { mode: "auto", label: "Auto", says: "Auto: run sandboxed edits & commands" },
];

const EFFORTS: readonly { effort: CodeEffort; label: string }[] = [
  { effort: "low", label: "Low" },
  { effort: "medium", label: "Medium" },
  { effort: "high", label: "High" },
];

const baseName = (path: string): string => path.replace(/\/+$/, "").split("/").pop() || path;

/** What the code controls do to the engine: the one place the update and git actions are called,
 * so the box and the strip only say what the user picked. */
export function useCodeSessionControls(
  codeSession: CodeSessionView | null | undefined,
  onDetachRepo?: (() => void) | undefined,
) {
  const update = useCodeSessionUpdate();
  const git = useCodeGitAction();
  const id = codeSession?.session_id ?? null;
  return {
    onUpdate: (patch: CodeSessionPatch) => {
      if (!id) return;
      update.mutate(
        { session_id: id, ...patch },
        { onError: (error) => toast(`Atlas couldn't change that: ${reason(error)}`) },
      );
    },
    onSwitchBranch: (branch: string, create = false) => {
      if (!id) return;
      git.mutate(
        { session_id: id, action: create ? "create_branch" : "checkout", branch },
        { onError: (error) => toast(`Atlas couldn't switch the branch: ${reason(error)}`) },
      );
    },
    onDetach: () => onDetachRepo?.(),
  };
}

function MenuShell({
  label,
  trigger,
  align = "start",
  className,
  children,
}: {
  label: string;
  trigger: ReactNode;
  align?: "start" | "end";
  className?: string;
  children: (close: () => void) => ReactNode;
}) {
  const [open, setOpen] = useState(false);
  return (
    <DropdownMenu open={open} onOpenChange={setOpen}>
      <DropdownMenuTrigger asChild>
        <Button type="button" variant="picker" aria-label={label} className={className}>
          {trigger}
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent aria-label={label} align={align} className="min-w-[240px] max-w-[320px]">
        {children(() => setOpen(false))}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

/** A line to type into inside a menu: Enter or the key takes it. Typing never reaches the menu's
 * own letter search. */
function MenuField({
  label,
  placeholder,
  action,
  onTake,
}: {
  label: string;
  placeholder: string;
  action: string;
  onTake: (value: string) => void;
}) {
  const [value, setValue] = useState("");
  const take = () => {
    const taken = value.trim();
    if (!taken) return;
    setValue("");
    onTake(taken);
  };
  return (
    <div className="flex items-center gap-1 p-1">
      <input
        aria-label={label}
        placeholder={placeholder}
        value={value}
        spellCheck={false}
        autoComplete="off"
        onChange={(event) => setValue(event.target.value)}
        onKeyDown={(event: KeyboardEvent<HTMLInputElement>) => {
          event.stopPropagation();
          if (event.key !== "Enter") return;
          event.preventDefault();
          take();
        }}
        className="h-8 min-w-0 flex-1 rounded-[6px] bg-well px-2 text-meta text-ink outline-none placeholder:text-ink-3"
      />
      <Button type="button" variant="quiet" size="sm" onClick={take}>
        {action}
      </Button>
    </div>
  );
}

function Check({ on }: { on: boolean }) {
  return on ? <Icon name="check" size="xs" /> : <span className="w-[13px]" aria-hidden />;
}

/** A tiny ring of how much of the model's context the chat has used. */
function UsageRing({ percent }: { percent: number }) {
  const shown = Math.max(0, Math.min(99, Math.round(percent)));
  const radius = 5.5;
  const length = 2 * Math.PI * radius;
  return (
    <span
      title="Estimated context window usage"
      className="flex items-center gap-1 text-faint text-ink-3 tabular-nums"
    >
      <svg width={14} height={14} viewBox="0 0 14 14" role="img" aria-label="Context used">
        <circle
          cx={7}
          cy={7}
          r={radius}
          fill="none"
          stroke="currentColor"
          strokeWidth={1.5}
          className="text-ink-4"
        />
        <circle
          cx={7}
          cy={7}
          r={radius}
          fill="none"
          stroke="currentColor"
          strokeWidth={1.5}
          strokeLinecap="round"
          strokeDasharray={length}
          strokeDashoffset={length * (1 - shown / 100)}
          transform="rotate(-90 7 7)"
          className="text-ink"
        />
      </svg>
      <span>{shown}%</span>
    </span>
  );
}

function ModelPicker({
  codeSession,
  onUpdate,
}: {
  codeSession: CodeSessionView;
  onUpdate: (patch: CodeSessionPatch) => void;
}) {
  const key = useQuery(modelKeyQuery(useEngine())).data;
  const fallback = key?.model ?? "Default model";
  const override = codeSession.model_override || null;
  return (
    <MenuShell
      label="Model"
      trigger={
        <>
          <Icon name="spark" size="xs" />
          <span className="truncate">{override ?? fallback}</span>
          <Icon name="down" size="xs" />
        </>
      }
      className="max-w-[200px]"
    >
      {(close) => (
        <>
          <DropdownMenuItem
            onSelect={() => {
              onUpdate({ clear_model_override: true });
              close();
            }}
          >
            <Check on={override === null} />
            <span className="truncate">Default: {fallback}</span>
          </DropdownMenuItem>
          {override && (
            <DropdownMenuItem variant="quiet" disabled>
              <Check on />
              <span className="truncate">{override}</span>
            </DropdownMenuItem>
          )}
          <DropdownMenuSeparator />
          <MenuField
            label="Model name"
            placeholder="Use another model"
            action="Use"
            onTake={(model) => {
              onUpdate({ model_override: model });
              close();
            }}
          />
        </>
      )}
    </MenuShell>
  );
}

/** How hard the model thinks on each turn: the profile's default, or one the user picked here. */
function EffortPicker({
  codeSession,
  onUpdate,
}: {
  codeSession: CodeSessionView;
  onUpdate: (patch: CodeSessionPatch) => void;
}) {
  const effort = codeSession.effort_override ?? null;
  const shown = EFFORTS.find((item) => item.effort === effort)?.label ?? "Default";
  return (
    <MenuShell
      label="Effort"
      trigger={
        <>
          <Icon name="bolt" size="xs" />
          <span className="truncate">Effort: {shown}</span>
          <Icon name="down" size="xs" />
        </>
      }
    >
      {(close) => (
        <>
          <DropdownMenuItem
            onSelect={() => {
              onUpdate({ clear_effort_override: true });
              close();
            }}
          >
            <Check on={effort === null} />
            Profile default
          </DropdownMenuItem>
          <DropdownMenuSeparator />
          {EFFORTS.map((item) => (
            <DropdownMenuItem
              key={item.effort}
              onSelect={() => {
                onUpdate({ effort_override: item.effort });
                close();
              }}
            >
              <Check on={effort === item.effort} />
              {item.label}
            </DropdownMenuItem>
          ))}
        </>
      )}
    </MenuShell>
  );
}

function ReviewerPicker({
  codeSession,
  onUpdate,
}: {
  codeSession: CodeSessionView;
  onUpdate: (patch: CodeSessionPatch) => void;
}) {
  const fallback = useQuery(modelKeyQuery(useEngine())).data?.model ?? null;
  const advisor = codeSession.advisor_model || null;
  return (
    <MenuShell
      label="Reviewer"
      trigger={
        <>
          <Icon name="eye" size="xs" />
          <span className="truncate">Reviewer: {advisor ? "On" : "Off"}</span>
        </>
      }
    >
      {(close) => (
        <>
          <DropdownMenuItem
            onSelect={() => {
              onUpdate({ clear_advisor_model: true });
              close();
            }}
          >
            <Check on={advisor === null} />
            Off
          </DropdownMenuItem>
          <DropdownMenuItem
            disabled={fallback === null}
            onSelect={() => {
              if (fallback) onUpdate({ advisor_model: fallback });
              close();
            }}
          >
            <Check on={advisor !== null && advisor === fallback} />
            <span className="truncate">On{fallback ? `: ${fallback}` : ""}</span>
          </DropdownMenuItem>
          {advisor && advisor !== fallback && (
            <DropdownMenuItem variant="quiet" disabled>
              <Check on />
              <span className="truncate">{advisor}</span>
            </DropdownMenuItem>
          )}
          <DropdownMenuSeparator />
          <MenuField
            label="Reviewer model"
            placeholder="Review with another model"
            action="Use"
            onTake={(model) => {
              onUpdate({ advisor_model: model });
              close();
            }}
          />
        </>
      )}
    </MenuShell>
  );
}

/** The box's bottom row in a code session: what the user brings (`leading`) and the model,
 * effort, and reviewer on the left; the context ring and the voice and send keys (`trailing`) on
 * the right. */
export function CodeComposerInnerControls({
  codeSession,
  usagePercent = 0,
  onUpdate,
  leading,
  trailing,
}: {
  codeSession: CodeSessionView;
  usagePercent?: number | undefined;
  onUpdate: (patch: CodeSessionPatch) => void;
  leading?: ReactNode;
  trailing?: ReactNode;
}) {
  return (
    <div className="flex min-w-0 flex-wrap items-center gap-1 px-1.5 pb-1.5 text-ink-3">
      <div className="flex min-w-0 flex-wrap items-center gap-1">
        {leading}
        <ModelPicker codeSession={codeSession} onUpdate={onUpdate} />
        <EffortPicker codeSession={codeSession} onUpdate={onUpdate} />
        <ReviewerPicker codeSession={codeSession} onUpdate={onUpdate} />
      </div>
      <div className="ml-auto flex flex-none items-center gap-1">
        <UsageRing percent={usagePercent} />
        {trailing}
      </div>
    </div>
  );
}

function RepoMenu({
  codeSession,
  onUpdate,
  onDetach,
}: {
  codeSession: CodeSessionView;
  onUpdate: (patch: CodeSessionPatch) => void;
  onDetach: () => void;
}) {
  const repos = useCodeGitRepos(null).data ?? [];
  const root = codeSession.workspace_root;
  return (
    <MenuShell
      label="Workspace"
      trigger={
        <>
          <Icon name="folder" size="xs" />
          <span className="truncate" title={root}>
            {codeSession.repo || baseName(root)}
          </span>
          <Icon name="down" size="xs" />
        </>
      }
      className="max-w-[200px]"
    >
      {(close) => (
        <>
          {repos.map((repo) => (
            <DropdownMenuItem
              key={repo.path}
              onSelect={() => {
                onUpdate({ workspace_root: repo.path });
                close();
              }}
            >
              <Check on={repo.path === root} />
              <span className="min-w-0 flex-1 truncate" title={repo.path}>
                {repo.name}
              </span>
              {repo.branch && <span className="text-faint text-ink-3">{repo.branch}</span>}
            </DropdownMenuItem>
          ))}
          {repos.length > 0 && <DropdownMenuSeparator />}
          <MenuField
            label="Workspace path"
            placeholder="/path/to/repo"
            action="Switch"
            onTake={(path) => {
              onUpdate({ workspace_root: path });
              close();
            }}
          />
          <DropdownMenuSeparator />
          <DropdownMenuItem variant="quiet" onSelect={onDetach}>
            Detach repo
          </DropdownMenuItem>
        </>
      )}
    </MenuShell>
  );
}

function BranchMenu({
  codeSession,
  sessionId,
  onUpdate,
  onSwitchBranch,
}: {
  codeSession: CodeSessionView;
  sessionId: string;
  onUpdate: (patch: CodeSessionPatch) => void;
  onSwitchBranch: (branch: string, create?: boolean) => void;
}) {
  const [open, setOpen] = useState(false);
  const trees = useCodeGitWorktrees(sessionId, open).data;
  const branch = codeSession.branch || "detached";
  const worktrees = (trees?.worktrees ?? []).filter((tree) => !tree.is_bare);
  const branches = trees?.branches ?? [];
  return (
    <DropdownMenu open={open} onOpenChange={setOpen}>
      <DropdownMenuTrigger asChild>
        <Button type="button" variant="picker" aria-label="Branch" className="max-w-[200px]">
          <Icon name="layers" size="xs" />
          <span className="max-w-[160px] truncate">{branch}</span>
          <Icon name="down" size="xs" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent
        aria-label="Branch"
        align="start"
        className="min-w-[240px] max-w-[320px]"
      >
        {worktrees.length > 1 && (
          <>
            <DropdownMenuItem variant="quiet" disabled>
              Worktrees
            </DropdownMenuItem>
            {worktrees.map((tree) => (
              <DropdownMenuItem
                key={tree.path}
                onSelect={() => onUpdate({ workspace_root: tree.path })}
              >
                <Check on={tree.path === codeSession.workspace_root} />
                <span className="min-w-0 flex-1 truncate" title={tree.path}>
                  {baseName(tree.path)}
                </span>
                {tree.branch && <span className="text-faint text-ink-3">{tree.branch}</span>}
              </DropdownMenuItem>
            ))}
            <DropdownMenuSeparator />
          </>
        )}
        {branches.length > 0 && (
          <>
            <DropdownMenuItem variant="quiet" disabled>
              Branches
            </DropdownMenuItem>
            {branches.map((name) => (
              <DropdownMenuItem key={name} onSelect={() => onSwitchBranch(name)}>
                <Check on={name === codeSession.branch} />
                <span className="truncate">{name}</span>
              </DropdownMenuItem>
            ))}
            <DropdownMenuSeparator />
          </>
        )}
        <MenuField
          label="New branch name"
          placeholder="New branch..."
          action="Create"
          onTake={(name) => {
            onSwitchBranch(name, true);
            setOpen(false);
          }}
        />
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

function ApprovalMenu({
  codeSession,
  onUpdate,
}: {
  codeSession: CodeSessionView;
  onUpdate: (patch: CodeSessionPatch) => void;
}) {
  const current = APPROVALS.find((item) => item.mode === codeSession.approval_mode) ?? ASK;
  return (
    <MenuShell
      label="Approval"
      align="end"
      trigger={
        <>
          <Icon name="shield" size="xs" />
          <span>{current.label}</span>
          <Icon name="down" size="xs" />
        </>
      }
    >
      {() => (
        <DropdownMenuRadioGroup
          value={current.mode}
          onValueChange={(mode) => {
            const picked = APPROVALS.find((item) => item.mode === mode);
            if (picked) onUpdate({ approval_mode: picked.mode });
          }}
        >
          {APPROVALS.map((item) => (
            <DropdownMenuRadioItem key={item.mode} value={item.mode}>
              {item.says}
            </DropdownMenuRadioItem>
          ))}
        </DropdownMenuRadioGroup>
      )}
    </MenuShell>
  );
}

/** The slim line under the box in a code session: where Atlas works (machine, repo, branch) on the
 * left, and how freely it may act on the right. */
export function CodeWorkspaceStrip({
  codeSession,
  sessionId,
  onUpdate,
  onSwitchBranch,
  onDetach,
}: {
  codeSession: CodeSessionView | null | undefined;
  sessionId: string;
  onUpdate: (patch: CodeSessionPatch) => void;
  onSwitchBranch: (branch: string, create?: boolean) => void;
  onDetach: () => void;
}) {
  if (!codeSession) return null;
  return (
    <div
      aria-label="Code workspace"
      className="mt-1.5 flex min-w-0 flex-wrap items-center gap-x-1 gap-y-0.5 px-1 text-ink-3"
    >
      <span className="flex h-7 items-center gap-1 px-2 text-faint text-ink-3">
        <Icon name="computer" size="xs" />
        {codeSession.device_id ? "Connected Mac" : "This computer"}
      </span>
      <RepoMenu codeSession={codeSession} onUpdate={onUpdate} onDetach={onDetach} />
      <BranchMenu
        codeSession={codeSession}
        sessionId={sessionId}
        onUpdate={onUpdate}
        onSwitchBranch={onSwitchBranch}
      />
      <span className="flex-1" />
      <ApprovalMenu codeSession={codeSession} onUpdate={onUpdate} />
      <span className="rounded-full bg-paper-3 px-2 py-0.5 text-faint text-ink-3">Atlas Code</span>
    </div>
  );
}

/** Attach a repo from any chat: a recent one, or a typed path. */
export function AttachRepoButton({
  onAttach,
  compact = false,
}: {
  onAttach: (workspaceRoot: string) => void;
  compact?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const repos = useCodeGitRepos(null, open).data ?? [];
  const attach = (path: string) => {
    setOpen(false);
    onAttach(path);
  };
  return (
    <span className="shrink-0 text-ink-3">
      <DropdownMenu open={open} onOpenChange={setOpen}>
        <DropdownMenuTrigger asChild>
          <Button
            type="button"
            variant="picker"
            aria-label="Attach repo"
            className={cn("shrink-0", !compact && "max-w-[240px]")}
          >
            <Icon name="folder" size="xs" />
            Attach repo
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent
          aria-label="Attach repo"
          align="end"
          className="min-w-[260px] max-w-[320px]"
        >
          {repos.map((repo) => (
            <DropdownMenuItem key={repo.path} onSelect={() => attach(repo.path)}>
              <Icon name="folder" size="s" />
              <span className="min-w-0 flex-1 truncate" title={repo.path}>
                {repo.name}
              </span>
              {repo.branch && <span className="text-faint text-ink-3">{repo.branch}</span>}
            </DropdownMenuItem>
          ))}
          {repos.length > 0 && <DropdownMenuSeparator />}
          <MenuField
            label="Repo path"
            placeholder="/path/to/repo"
            action="Attach"
            onTake={attach}
          />
        </DropdownMenuContent>
      </DropdownMenu>
    </span>
  );
}

function HeaderKey({
  icon,
  pressed,
  onClick,
  children,
}: {
  icon: IconName;
  pressed: boolean;
  onClick: () => void;
  children: ReactNode;
}) {
  return (
    <Button type="button" variant="faint" size="sm" aria-pressed={pressed} onClick={onClick}>
      <Icon name={icon} size="xs" />
      {children}
    </Button>
  );
}

/** The header's Code pills: the repo and branch, the changes so far, and the terminal. */
export function CodeSessionHeaderBar({
  codeSession,
  sessionId,
  onOpenPane,
  paneTab = null,
}: {
  codeSession: CodeSessionView;
  sessionId: string;
  onOpenPane: (tab: "changes" | "terminal") => void;
  paneTab?: "changes" | "terminal" | null;
}) {
  const files = useCodeGitStatus(sessionId).data?.files ?? [];
  const added = files.reduce((sum, file) => sum + (file.added ?? 0), 0);
  const removed = files.reduce((sum, file) => sum + (file.removed ?? 0), 0);
  const where = [codeSession.repo || baseName(codeSession.workspace_root), codeSession.branch]
    .filter(Boolean)
    .join(" · ");
  return (
    <div className="flex min-w-0 shrink-0 items-center gap-1 text-ink-3">
      <span className="flex h-7 items-center gap-1 rounded-full bg-paper-3 px-2 text-faint text-ink-3">
        <Icon name="eng" size="xs" />
        Code
      </span>
      <span className="hidden max-w-[220px] truncate font-mono text-faint text-ink-3 min-[900px]:inline">
        {where}
      </span>
      <HeaderKey
        icon="layers"
        pressed={paneTab === "changes"}
        onClick={() => onOpenPane("changes")}
      >
        Changes
        {(added > 0 || removed > 0) && (
          <span className="tabular-nums">
            +{added} -{removed}
          </span>
        )}
      </HeaderKey>
      <HeaderKey
        icon="term"
        pressed={paneTab === "terminal"}
        onClick={() => onOpenPane("terminal")}
      >
        Terminal
      </HeaderKey>
    </div>
  );
}
