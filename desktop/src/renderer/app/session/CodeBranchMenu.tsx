// Atlas Code's branch and worktree picker: switch branches, switch between worktrees,
// create a fresh worktree and enter it, or remove an inactive secondary worktree.
import { type KeyboardEvent, type ReactNode, useState } from "react";
import type { CodeSessionUpdateParams, CodeSessionView } from "../../../contract/generated";
import { reason } from "../../api";
import { useCodeGitAction, useCodeGitWorktrees } from "../../api/code-sessions";
import { Icon } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "../../components/ui/dropdown-menu";

export type CodeSessionPatch = Omit<CodeSessionUpdateParams, "request_key" | "session_id">;

export const baseName = (path: string): string => path.replace(/\/+$/, "").split("/").pop() || path;

export function Check({ on }: { on: boolean }): ReactNode {
  return on ? <Icon name="check" size="xs" /> : <span className="w-[13px]" aria-hidden />;
}

export function MenuShell({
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
}): ReactNode {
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
        collisionPadding={16}
        className="max-h-[min(var(--radix-dropdown-menu-content-available-height,460px),460px)] min-w-[264px] max-w-[332px] overflow-y-auto [&>*]:flex-none"
      >
        {children(() => toggle(false))}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

/** A line to type into inside a menu: Enter or the key takes it. Typing never reaches the menu's
 * own letter search. */
export function MenuField({
  label,
  placeholder,
  action,
  disabled = false,
  onTake,
}: {
  label: string;
  placeholder: string;
  action: string;
  disabled?: boolean | undefined;
  onTake: (value: string) => void;
}): ReactNode {
  const [value, setValue] = useState("");
  const take = () => {
    if (disabled) return;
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
        disabled={disabled}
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
      <Button type="button" variant="quiet" size="sm" disabled={disabled} onClick={take}>
        {action}
      </Button>
    </div>
  );
}

export function BranchMenu({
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
  const git = useCodeGitAction();
  const busy = git.isPending;

  const branch = codeSession.branch || "detached";
  const displayBranch =
    branch.length > 20 && branch.includes("/") ? branch.slice(branch.indexOf("/") + 1) : branch;
  const worktree = baseName(codeSession.workspace_root);
  const fullLabel = worktree ? `${worktree} · ${branch}` : branch;
  const worktrees = (trees?.worktrees ?? []).filter((tree) => !tree.is_bare);
  const branches = trees?.branches ?? [];

  const handleCreateWorktree = (name: string) => {
    setOpen(false);
    git.mutate(
      { session_id: sessionId, action: "worktree_create", branch: name },
      {
        onSuccess: (res) => {
          if (!("ok" in res)) return;
          if (!res.ok) {
            toast(res.summary || "Atlas couldn't create that worktree.");
            return;
          }
          if (res.worktree_path) {
            onUpdate({ workspace_root: res.worktree_path });
          }
        },
        onError: (error) => toast(`Atlas couldn't create that worktree: ${reason(error)}`),
      },
    );
  };

  const handleRemoveWorktree = (worktreePath: string) => {
    git.mutate(
      { session_id: sessionId, action: "worktree_remove", worktree_path: worktreePath },
      {
        onSuccess: (res) => {
          if (!("ok" in res)) return;
          if (!res.ok) {
            toast(res.summary || "Atlas couldn't remove that worktree.");
          }
        },
        onError: (error) => toast(`Atlas couldn't remove that worktree: ${reason(error)}`),
      },
    );
  };

  return (
    <DropdownMenu open={open} onOpenChange={setOpen}>
      <DropdownMenuTrigger asChild>
        <Button type="button" variant="picker" aria-label="Branch" className="max-w-[180px]">
          <Icon name="term" size="xs" />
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
        <DropdownMenuItem variant="quiet" disabled>
          Worktrees
        </DropdownMenuItem>
        {worktrees.length > 0 && (
          <div className="max-h-[112px] overflow-x-hidden overflow-y-auto">
            {worktrees.map((tree, index) => {
              const isActive = tree.path === codeSession.workspace_root;
              const isPrimary = tree.is_main === true || index === 0;
              const canRemove = !isActive && !isPrimary;
              const label = baseName(tree.path);
              return (
                <div key={tree.path} className="flex min-w-0 items-center gap-0.5">
                  <DropdownMenuItem
                    className="min-w-0 flex-1"
                    onSelect={() => onUpdate({ workspace_root: tree.path })}
                  >
                    <Check on={isActive} />
                    <span className="min-w-0 flex-1 truncate whitespace-nowrap" title={tree.path}>
                      {label}
                    </span>
                    {tree.branch && (
                      <span
                        className="max-w-[96px] shrink-0 truncate text-faint text-ink-3"
                        title={tree.branch}
                      >
                        {tree.branch}
                      </span>
                    )}
                  </DropdownMenuItem>
                  {canRemove && (
                    <Button
                      type="button"
                      variant="faint"
                      size="icon-xs"
                      className="shrink-0"
                      aria-label={`Remove worktree ${label}`}
                      title={`Remove worktree ${label}`}
                      disabled={busy}
                      onClick={(event) => {
                        event.stopPropagation();
                        handleRemoveWorktree(tree.path);
                      }}
                    >
                      <Icon name="trash" size="xs" />
                    </Button>
                  )}
                </div>
              );
            })}
          </div>
        )}
        <MenuField
          label="New worktree branch"
          placeholder="New worktree…"
          action="Add"
          disabled={busy}
          onTake={handleCreateWorktree}
        />
        <DropdownMenuSeparator />
        {branches.length > 0 && (
          <>
            <DropdownMenuItem variant="quiet" disabled>
              Branches
            </DropdownMenuItem>
            <div className="max-h-[120px] overflow-x-hidden overflow-y-auto">
              {branches.map((name) => (
                <DropdownMenuItem key={name} onSelect={() => onSwitchBranch(name)}>
                  <Check on={name === codeSession.branch} />
                  <span className="min-w-0 flex-1 truncate whitespace-nowrap">{name}</span>
                </DropdownMenuItem>
              ))}
            </div>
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
