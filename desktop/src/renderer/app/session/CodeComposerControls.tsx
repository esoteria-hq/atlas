// Atlas Code's calm composer controls: model/effort, approval, reviewer, context usage ring,
// and the quiet under-composer line with branch and workspace pickers.
import { useQuery } from "@tanstack/react-query";
import { memo, type ReactNode, useState } from "react";
import type {
  CodeAdvisorEffort,
  CodeApprovalMode,
  CodeEffort,
  CodeHarnessChoice,
  CodeSessionView,
} from "../../../contract/generated";
import { reason } from "../../api";
import {
  useCodeGitAction,
  useCodeGitRepos,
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
import { BranchMenu, baseName, Check, type CodeSessionPatch, MenuField } from "./CodeBranchMenu";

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

const ADVISOR_EFFORTS: readonly { effort: CodeAdvisorEffort; label: string }[] = [
  { effort: "max", label: "Max (Default)" },
  { effort: "high", label: "High" },
  { effort: "medium", label: "Medium" },
];

const AUTO_ADVISOR_VALUE = "auto";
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
      <DropdownMenuContent
        aria-label={label}
        align={align}
        collisionPadding={12}
        className="max-h-[min(480px,calc(100vh-100px))] min-w-[248px] max-w-[320px] overflow-y-auto"
      >
        {children(() => toggle(false))}
      </DropdownMenuContent>
    </DropdownMenu>
  );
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

/** Combined model, effort, and optional reviewer picker aligned on the right of the composer. */
function ModelEffortPicker({
  codeSession,
  showReviewer,
  onUpdate,
}: {
  codeSession: CodeSessionView;
  showReviewer: boolean;
  onUpdate: (patch: CodeSessionPatch) => void;
}) {
  const key = useQuery(modelKeyQuery(useEngine())).data;
  const fallback = key?.model ?? null;
  const override = codeSession.model_override || null;
  const effort = codeSession.effort_override ?? null;
  const advisor = codeSession.advisor_model || null;
  const advisorEffort = codeSession.advisor_effort ?? "max";
  const suggestedAdvisor = codeSession.suggested_advisor_model || fallback;
  const effortLabel = EFFORTS.find((item) => item.effort === effort)?.label ?? null;
  const modelLabel = override ?? "Default";
  const triggerText = effortLabel ? `${modelLabel} · ${effortLabel}` : modelLabel;

  return (
    <MenuShell
      label="Model and effort"
      align="end"
      trigger={
        <>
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
              <span className="truncate">Default: {fallback ?? "Profile default"}</span>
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
            aria-label="Effort"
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
          {showReviewer && (
            <>
              <DropdownMenuSeparator />
              <DropdownMenuItem variant="quiet" disabled>
                Reviewer
              </DropdownMenuItem>
              <DropdownMenuItem
                onSelect={() => {
                  onUpdate({ advisor_model: AUTO_ADVISOR_VALUE });
                  close();
                }}
              >
                <Check on={advisor === AUTO_ADVISOR_VALUE} />
                <span className="truncate">
                  Auto (Fusion){suggestedAdvisor ? ` · ${suggestedAdvisor}` : ""}
                </span>
              </DropdownMenuItem>
              <DropdownMenuItem
                onSelect={() => {
                  onUpdate({ clear_advisor_model: true });
                  close();
                }}
              >
                <Check on={advisor === null} />
                Off
              </DropdownMenuItem>
              {advisor && advisor !== AUTO_ADVISOR_VALUE && (
                <DropdownMenuItem variant="quiet" disabled>
                  <Check on />
                  <span className="truncate">{advisor}</span>
                </DropdownMenuItem>
              )}
              <MenuField
                label="Reviewer model"
                placeholder="Another reviewer model"
                action="Use"
                onTake={(model) => {
                  onUpdate({ advisor_model: model });
                  close();
                }}
              />
              {advisor !== null && (
                <>
                  <DropdownMenuSeparator />
                  <DropdownMenuItem variant="quiet" disabled>
                    Reviewer effort
                  </DropdownMenuItem>
                  <DropdownMenuRadioGroup
                    aria-label="Reviewer effort"
                    value={advisorEffort}
                    onValueChange={(value) => {
                      const picked = ADVISOR_EFFORTS.find((item) => item.effort === value);
                      if (picked) {
                        if (picked.effort === "max") onUpdate({ clear_advisor_effort: true });
                        else onUpdate({ advisor_effort: picked.effort });
                      }
                      close();
                    }}
                  >
                    {ADVISOR_EFFORTS.map((item) => (
                      <DropdownMenuRadioItem key={item.effort} value={item.effort}>
                        {item.label}
                      </DropdownMenuRadioItem>
                    ))}
                  </DropdownMenuRadioGroup>
                </>
              )}
            </>
          )}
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

/** The box's single bottom row in a code session: attach and approval on the left;
 * model/effort (with optional reviewer inside), context ring, and voice/send keys on the right. */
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
    <div className="flex min-w-0 flex-wrap items-center gap-1 px-2.5 pt-1 pb-2 text-ink-3">
      <div className="flex min-w-0 flex-wrap items-center gap-1">
        {leading}
        <ApprovalMenu codeSession={codeSession} onUpdate={onUpdate} />
      </div>
      <div className="ml-auto flex flex-none items-center gap-1.5">
        <ModelEffortPicker
          codeSession={codeSession}
          showReviewer={isAtlasHarness}
          onUpdate={onUpdate}
        />
        <UsageRing percent={usagePercent} />
        {trailing}
      </div>
    </div>
  );
}

/** Quiet borderless line directly beneath the code composer: repo and branch pickers on the left,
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
        <RepoMenu codeSession={codeSession} onUpdate={onUpdate} onDetach={onDetach} />
        <BranchMenu
          codeSession={codeSession}
          sessionId={sessionId}
          onUpdate={onUpdate}
          onSwitchBranch={onSwitchBranch}
        />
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
