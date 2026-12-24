// Atlas Code's calm composer controls: model/effort, approval, reviewer, context usage ring,
// and the quiet under-composer line with branch and workspace pickers.
import { type ReactNode, useState } from "react";
import type {
  CodeApprovalMode,
  CodeHarnessChoice,
  CodeSessionView,
} from "../../../contract/generated";
import { reason } from "../../api";
import { useCodeGitAction, useCodeHarnesses, useCodeSessionUpdate } from "../../api/code-sessions";
import { useEngine } from "../../api/engine-context";
import {
  isUsedUp,
  PLAN_OF_PROGRAM,
  planNamed,
  tightest,
  usedWords,
  usePlanUsage,
} from "../../api/plan-usage";
import { Icon } from "../../components/icon";
import { toast } from "../../components/toast";
import {
  DropdownMenuItem,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
} from "../../components/ui/dropdown-menu";
import { cn } from "../../lib/utils";
import { attempt } from "../../lib/attempt";
import { BranchMenu, Check, type CodeSessionPatch, MenuShell } from "./CodeBranchMenu";
import { CodeMachineMenu } from "./CodeMachineMenu";
import { ModelEffortPicker } from "./CodeModelPicker";
import { AttachRepoButton, RepoMenu } from "./CodeRepoMenu";
import { type ChatContextUsage, ComposerUsageRing } from "./ComposerUsageRing";

export { AttachRepoButton };

type Approval = { mode: CodeApprovalMode; label: string; says: string };
const ASK: Approval = { mode: "ask", label: "Ask", says: "Ask: approve edits & mutating commands" };
const APPROVALS: readonly Approval[] = [
  { mode: "plan", label: "Plan", says: "Plan: read-only" },
  ASK,
  { mode: "auto", label: "Auto", says: "Auto: run sandboxed edits & commands" },
];

const HARNESS_NAMES: Record<string, string> = {
  atlas: "Atlas Code",
  claude_code: "Claude Code",
  codex: "Codex",
  antigravity: "Antigravity",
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
  context = null,
  onUpdate,
  leading,
  trailing,
}: {
  codeSession: CodeSessionView;
  context?: ChatContextUsage | null;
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
          showReviewer
          reviewerNote={isAtlasHarness ? undefined : "Cross-family review over the diff"}
          onUpdate={onUpdate}
        />
        <ComposerUsageRing
          context={context}
          program={
            isAtlasHarness ? null : (PLAN_OF_PROGRAM[codeSession.harness ?? ""] ?? "unknown")
          }
        />
        {trailing}
      </div>
    </div>
  );
}

/** Quiet borderless line directly beneath the code composer: machine, repo, and branch pickers
 * on the left, coding harness picker on the right. */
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
  const engine = useEngine();
  const [switchingMachine, setSwitchingMachine] = useState(false);
  const [pendingTarget, setPendingTarget] = useState<{
    forSessionId: string;
    forSessionDevice: string | null;
    deviceId: string | null;
    deviceName: string;
  } | null>(null);

  const sessionDeviceId = codeSession.device_id ?? null;
  const activePending =
    pendingTarget &&
    pendingTarget.forSessionId === sessionId &&
    pendingTarget.forSessionDevice === sessionDeviceId
      ? pendingTarget
      : null;
  const effectiveDeviceId = activePending ? activePending.deviceId : sessionDeviceId;
  const effectiveDeviceName = activePending
    ? activePending.deviceName
    : (codeSession.device_name ?? null);

  const handleSelectDevice = async (nextDeviceId: string | null, nextDeviceName: string) => {
    if (nextDeviceId === effectiveDeviceId) return;
    if (nextDeviceId === sessionDeviceId) {
      setPendingTarget(null);
      return;
    }
    setSwitchingMachine(true);
    const outcome = await attempt(
      engine.request("code_git.repos", {
        ...(nextDeviceId ? { device_id: nextDeviceId } : {}),
        limit: 10,
      }),
    );
    setSwitchingMachine(false);
    if (!outcome.ok) {
      setPendingTarget({
        forSessionId: sessionId,
        forSessionDevice: sessionDeviceId,
        deviceId: nextDeviceId,
        deviceName: nextDeviceName,
      });
      toast(`Couldn't list repos on ${nextDeviceName}: ${reason(outcome.error)}`);
      return;
    }
    const first = outcome.value.repos[0];
    if (first) {
      setPendingTarget(null);
      onUpdate({
        ...(nextDeviceId ? { device_id: nextDeviceId } : { clear_device_id: true }),
        workspace_root: first.path,
      });
    } else {
      setPendingTarget({
        forSessionId: sessionId,
        forSessionDevice: sessionDeviceId,
        deviceId: nextDeviceId,
        deviceName: nextDeviceName,
      });
      toast(`Switched to ${nextDeviceName}. Enter a workspace path in Workspace.`);
    }
  };

  return (
    <div
      data-code-under-line=""
      className="mt-2 flex flex-wrap items-center justify-between gap-x-2 gap-y-1 px-1.5 text-faint text-ink-3"
    >
      <div className="flex min-w-0 flex-wrap items-center gap-1">
        <CodeMachineMenu
          deviceId={effectiveDeviceId}
          deviceName={effectiveDeviceName}
          disabled={switchingMachine}
          onSelectDevice={(nextId, nextName) => void handleSelectDevice(nextId, nextName)}
        />
        <RepoMenu
          codeSession={codeSession}
          targetDeviceId={effectiveDeviceId}
          pendingDeviceChange={activePending !== null}
          onClearPending={() => setPendingTarget(null)}
          onUpdate={onUpdate}
          onDetach={onDetach}
        />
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

function HarnessStatus({ status, on }: { status: string; on: boolean }) {
  return (
    <span className="flex shrink-0 items-center gap-1 text-faint text-ink-3">
      <span
        aria-hidden="true"
        className={cn("h-1.5 w-1.5 rounded-full", on ? "bg-done" : "bg-ink-4")}
      />
      {status}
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
  const plans = usePlanUsage(["claude", "chatgpt"], open)?.plans ?? [];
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
            <HarnessStatus status="Ready" on />
          </DropdownMenuItem>
          {external.length > 0 && (
            <>
              <DropdownMenuSeparator />
              <DropdownMenuItem variant="quiet" disabled>
                External harnesses
              </DropdownMenuItem>
              {external.map((entry) => {
                const ready = entry.installed !== false;
                const plan = planNamed(plans, PLAN_OF_PROGRAM[entry.id]);
                const nearest = tightest(plan);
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
                    <HarnessStatus
                      status={!ready ? "Not installed" : nearest ? usedWords(nearest) : "Ready"}
                      on={ready && !isUsedUp(plan)}
                    />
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
