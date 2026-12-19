// Atlas Code's calm composer controls: model/effort, approval, reviewer, context usage ring,
// and the quiet under-composer line with branch and workspace pickers.
import { useQuery } from "@tanstack/react-query";
import { type KeyboardEvent, memo, type ReactNode, useState } from "react";
import type {
  CodeApprovalMode,
  CodeEffort,
  CodeHarnessChoice,
  CodeSessionUpdateParams,
  CodeSessionView,
} from "../../../contract/generated";
import { reason } from "../../api";
import {
  useCodeGitAction,
  useCodeGitRepos,
  useCodeGitWorktrees,
  useCodeHarnesses,
  useCodeSessionUpdate,
} from "../../api/code-sessions";
import { useEngine } from "../../api/engine-context";
import { modelKeyQuery } from "../../api/model-key";
import { Icon } from "../../components/icon";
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

const DEFAULT_VALUE = "__default__";

const HARNESS_NAMES: Record<string, string> = {
  atlas: "Atlas Code",
  claude_code: "Claude Code",
  codex: "Codex",
  pi: "Pi",
  "acp:opencode": "OpenCode",
};

const harnessLabel = (harnessId: string, choices: readonly CodeHarnessChoice[]): string => {
  const found = choices.find((item) => item.id === harnessId);
  if (found) return found.name;
  const known = HARNESS_NAMES[harnessId];
  if (known) return known;
  return harnessId.startsWith("acp:") ? harnessId.slice(4) : harnessId;
};

const installHint = (entry: CodeHarnessChoice): string | undefined => {
  if (entry.installed !== false) return undefined;
  const cmd = entry.command?.trim() || entry.id;
  return `Install \`${cmd}\` to use ${entry.name}`;
};

const baseName = (path: string): string => path.replace(/\/+$/, "").split("/").pop() || path;

const shortRepoName = (codeSession: CodeSessionView): string => {
  const clean = (codeSession.repo ?? "").trim().replace(/\.git$/, "");
  if (clean) {
    const parts = clean.split("/").filter(Boolean);
    return parts.at(-1) ?? clean;
  }
  return baseName(codeSession.workspace_root);
};

/** What the code controls do to the engine: the one place update and git actions are called. */
export function useCodeSessionControls(
  sessionId: string | null,
  onDetach?: () => void,
): {
  onUpdate: (patch: CodeSessionPatch) => void;
  onSwitchBranch: (branch: string, create?: boolean) => void;
  onDetach: () => void;
} {
  const update = useCodeSessionUpdate();
  const git = useCodeGitAction();
  return {
    onUpdate: (patch: CodeSessionPatch) => {
      if (!sessionId) return;
      update.mutate(
        { session_id: sessionId, ...patch },
        { onError: (error) => toast(`Atlas couldn't change that: ${reason(error)}`) },
      );
    },
    onSwitchBranch: (branch: string, create = false) => {
      if (!sessionId) return;
      git.mutate(
        { session_id: sessionId, action: create ? "create_branch" : "checkout", branch },
        { onError: (error) => toast(`Atlas couldn't switch the branch: ${reason(error)}`) },
      );
    },
    onDetach: () => onDetach?.(),
  };
}

function MenuShell({
  label,
  trigger,
  align = "start",
  className,
  onOpenChange,
  children,
}: {
  label: string;
  trigger: ReactNode;
  align?: "start" | "end";
  className?: string;
  onOpenChange?: (open: boolean) => void;
  children: (close: () => void) => ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const toggle = (next: boolean) => {
    setOpen(next);
    onOpenChange?.(next);
  };
  return (
    <DropdownMenu open={open} onOpenChange={toggle}>
      <DropdownMenuTrigger asChild>
        <Button type="button" variant="picker" aria-label={label} className={className}>
          {trigger}
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent aria-label={label} align={align} className="min-w-[240px] max-w-[320px]">
        {children(() => toggle(false))}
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
          className="text-ink-3"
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

/** Combined model and effort picker: single compact trigger with radio groups for both. */
function ModelEffortPicker({
  codeSession,
  onUpdate,
}: {
  codeSession: CodeSessionView;
  onUpdate: (patch: CodeSessionPatch) => void;
}) {
  const key = useQuery(modelKeyQuery(useEngine())).data;
  const fallback = key?.model ?? "Profile default";
  const override = codeSession.model_override || null;
  const effort = codeSession.effort_override ?? null;
  const effortLabel = EFFORTS.find((item) => item.effort === effort)?.label ?? null;
  const modelLabel = override ?? "Default";
  const triggerText = effortLabel ? `${modelLabel} · ${effortLabel}` : modelLabel;

  return (
    <MenuShell
      label="Model and effort"
      trigger={
        <>
          <Icon name="spark" size="xs" />
          <span className="truncate">{triggerText}</span>
          <Icon name="down" size="xs" />
        </>
      }
      className="max-w-[220px]"
    >
      {(close) => (
        <>
          <DropdownMenuItem variant="quiet" disabled>
            Model
          </DropdownMenuItem>
          <DropdownMenuRadioGroup
            value={override ?? DEFAULT_VALUE}
            onValueChange={(value) => {
              if (value === DEFAULT_VALUE) onUpdate({ clear_model_override: true });
              else onUpdate({ model_override: value });
              close();
            }}
          >
            <DropdownMenuRadioItem value={DEFAULT_VALUE}>
              <span className="truncate">Default: {fallback}</span>
            </DropdownMenuRadioItem>
            {override && (
              <DropdownMenuRadioItem value={override}>
                <span className="truncate">{override}</span>
              </DropdownMenuRadioItem>
            )}
          </DropdownMenuRadioGroup>
          <MenuField
            label="Model name"
            placeholder="Use another model"
            action="Use"
            onTake={(model) => {
              onUpdate({ model_override: model });
              close();
            }}
          />
          <DropdownMenuSeparator />
          <DropdownMenuItem variant="quiet" disabled>
            Effort
          </DropdownMenuItem>
          <DropdownMenuRadioGroup
            value={effort ?? DEFAULT_VALUE}
            onValueChange={(value) => {
              if (value === DEFAULT_VALUE) {
                onUpdate({ clear_effort_override: true });
              } else {
                const picked = EFFORTS.find((item) => item.effort === value);
                if (picked) onUpdate({ effort_override: picked.effort });
              }
              close();
            }}
          >
            <DropdownMenuRadioItem value={DEFAULT_VALUE}>Default</DropdownMenuRadioItem>
            {EFFORTS.map((item) => (
              <DropdownMenuRadioItem key={item.effort} value={item.effort}>
                {item.label}
              </DropdownMenuRadioItem>
            ))}
          </DropdownMenuRadioGroup>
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
      align="end"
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

/** The box's single bottom row in a code session: attach, model/effort, and approval on the
 * left; reviewer, context ring, and voice/send keys on the right. */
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
}): ReactNode {
  const isAtlasHarness = (codeSession.harness || "atlas") === "atlas";
  return (
    <div className="flex min-w-0 flex-wrap items-center gap-1 px-1.5 pb-1.5 text-ink-3">
      <div className="flex min-w-0 flex-wrap items-center gap-1">
        {leading}
        <ModelEffortPicker codeSession={codeSession} onUpdate={onUpdate} />
        <ApprovalMenu codeSession={codeSession} onUpdate={onUpdate} />
      </div>
      <div className="ml-auto flex flex-none items-center gap-1">
        {isAtlasHarness && <ReviewerPicker codeSession={codeSession} onUpdate={onUpdate} />}
        <UsageRing percent={usagePercent} />
        {trailing}
      </div>
    </div>
  );
}

/** Quiet borderless line directly beneath the code composer: branch and repo pickers on the left,
 * coding harness picker on the right. */
export function CodeUnderComposerLine({
  codeSession,
  sessionId,
  onUpdate,
  onSwitchBranch,
  onDetach,
}: {
  codeSession: CodeSessionView;
  sessionId: string;
  onUpdate: (patch: CodeSessionPatch) => void;
  onSwitchBranch: (branch: string, create?: boolean) => void;
  onDetach: () => void;
}): ReactNode {
  return (
    <div
      data-code-under-line=""
      className="mt-2 flex items-center justify-between gap-2 px-1.5 text-faint text-ink-3"
    >
      <div className="flex min-w-0 items-center gap-1">
        <BranchMenu
          codeSession={codeSession}
          sessionId={sessionId}
          onUpdate={onUpdate}
          onSwitchBranch={onSwitchBranch}
        />
        <RepoMenu codeSession={codeSession} onUpdate={onUpdate} onDetach={onDetach} />
      </div>
      <HarnessMenu codeSession={codeSession} sessionId={sessionId} onUpdate={onUpdate} />
    </div>
  );
}

function HarnessStatus({ ready }: { ready: boolean }) {
  return (
    <span className="flex shrink-0 items-center gap-1 text-faint text-ink-3">
      <span
        aria-hidden="true"
        className={cn("h-1.5 w-1.5 rounded-full", ready ? "bg-done" : "bg-ink-4")}
      />
      {ready ? "Ready" : "Not installed"}
    </span>
  );
}

function HarnessMenu({
  codeSession,
  sessionId,
  onUpdate,
}: {
  codeSession: CodeSessionView;
  sessionId: string;
  onUpdate: (patch: CodeSessionPatch) => void;
}): ReactNode {
  const [open, setOpen] = useState(false);
  const choices = useCodeHarnesses(sessionId, open).data ?? [];
  const active = codeSession.harness || "atlas";
  const label = harnessLabel(active, choices);
  const external = choices.filter((entry) => entry.id !== "atlas");
  const select = (harnessId: string, close: () => void) => {
    if (harnessId !== active) onUpdate({ harness: harnessId });
    close();
  };

  return (
    <MenuShell
      label="Harness"
      align="end"
      onOpenChange={setOpen}
      className="max-w-[180px] shrink-0"
      trigger={
        <>
          <Icon name="term" size="xs" />
          <span className="truncate">{label}</span>
          <Icon name="down" size="xs" />
        </>
      }
    >
      {(close) => (
        <>
          <DropdownMenuItem onSelect={() => select("atlas", close)}>
            <Check on={active === "atlas"} />
            <span className="min-w-0 flex-1 truncate">Atlas Code</span>
            <HarnessStatus ready />
          </DropdownMenuItem>
          {external.length > 0 && (
            <>
              <DropdownMenuSeparator />
              <DropdownMenuItem variant="quiet" disabled>
                External harnesses
              </DropdownMenuItem>
              {external.map((entry) => {
                const ready = entry.installed !== false;
                return (
                  <DropdownMenuItem
                    key={entry.id}
                    disabled={!ready}
                    title={installHint(entry)}
                    onSelect={() => {
                      if (ready) select(entry.id, close);
                    }}
                  >
                    <Check on={active === entry.id} />
                    <span className="min-w-0 flex-1 truncate">{entry.name}</span>
                    <HarnessStatus ready={ready} />
                  </DropdownMenuItem>
                );
              })}
            </>
          )}
        </>
      )}
    </MenuShell>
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
}): ReactNode {
  const repos = useCodeGitRepos(null).data ?? [];
  const root = codeSession.workspace_root;
  return (
    <MenuShell
      label="Workspace"
      trigger={
        <>
          <Icon name="folder" size="xs" />
          <span className="truncate" title={root}>
            {shortRepoName(codeSession)}
          </span>
          <Icon name="down" size="xs" />
        </>
      }
      className="max-w-[180px]"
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
}): ReactNode {
  const [open, setOpen] = useState(false);
  const trees = useCodeGitWorktrees(sessionId, open).data;
  const branch = codeSession.branch || "detached";
  const displayBranch =
    branch.length > 20 && branch.includes("/") ? branch.slice(branch.indexOf("/") + 1) : branch;
  const worktree = baseName(codeSession.workspace_root);
  const fullLabel = worktree ? `${worktree} · ${branch}` : branch;
  const worktrees = (trees?.worktrees ?? []).filter((tree) => !tree.is_bare);
  const branches = trees?.branches ?? [];
  return (
    <DropdownMenu open={open} onOpenChange={setOpen}>
      <DropdownMenuTrigger asChild>
        <Button type="button" variant="picker" aria-label="Branch" className="max-w-[180px]">
          <Icon name="layers" size="xs" />
          <span title={fullLabel} className="max-w-[140px] truncate">
            {displayBranch}
          </span>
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
          placeholder="New branch…"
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

/** Attach a repo from any chat: a recent one, or a typed path. */
export const AttachRepoButton = memo(function AttachRepoButton({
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
});
