// The rail's Code section above Chats: Atlas Code threads grouped under the repository each works
// in, a one-press new thread per repository, and a compact picker to attach another repository.
import { useStore } from "@nanostores/react";
import { useState } from "react";
import type { CodeSessionView, SessionListEntry } from "../../../contract/generated";
import { useSessionMarks } from "../../api/chat-extras";
import { useCodeGitRepos, useCodeSessionCreate, useCodeSessionList } from "../../api/code-sessions";
import { Icon } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { WorkingDots } from "../../components/working-dots";
import { cn } from "../../lib/utils";
import { attempt } from "../../lib/attempt";
import { useNavigator } from "../../store/nav";
import { usePinnedChats } from "../../store/pinned-chats";
import { useSidePane } from "../../store/side-pane";
import { togglePinnedChatSynced } from "../../store/sync-state";
import { atWork, IDLE, turnOf } from "../../store/turns";
import { useChatStores } from "./chat-context";
import { CodeImportDialog } from "./CodeImportDialog";
import { CodeMachineMenu } from "./CodeMachineMenu";
import { useSplitSession } from "./CodeSplitPane";
import { RenameField } from "./RenameField";
import { SessionMenu } from "./SessionMenu";
import { sessionName } from "./session-name";
import { Modal } from "../../components/modal";
import { FIELD_GROUP, FIELD_LABEL, FIELD_LOOK } from "../../components/ui/field";

type ThreadStatus = "needs-approval" | "working" | "fresh" | "idle";

const DEFAULT_BRANCHES = new Set(["main", "master"]);

/** One coding thread as the rail draws it: from the chat list, or a new one not yet listed. */
interface CodeThread {
  id: string;
  title: string;
  repo: string;
  workspace: string;
  worktree: string;
  branch: string;
  deviceId: string | null;
  deviceName: string | null;
  teammateId: string | null;
  teammateName: string | null;
  /** Its line in the chat list, for its menu; null for a thread with no message yet. */
  entry: SessionListEntry | null;
}

interface RepoGroup {
  key: string;
  repo: string;
  workspace: string;
  name: string;
  deviceId: string | null;
  deviceName: string | null;
  threads: CodeThread[];
}

/** The last path segment of a folder or worktree path. */
function pathBasename(path: string): string {
  const parts = path.split(/[\\/]+/).filter(Boolean);
  return parts.at(-1) ?? path;
}

/** Short canonical repo label: segment after `/` for `owner/repo`, else workspace basename. */
function canonicalRepoName(repo: string, workspace: string): string {
  const clean = repo.trim().replace(/\.git$/, "");
  if (clean) {
    const parts = clean.split("/").filter(Boolean);
    return parts.at(-1) ?? clean;
  }
  return pathBasename(workspace);
}

/** Listed code threads first, in the chat list's order, then code sessions not listed yet. */
function codeThreads(
  listed: readonly SessionListEntry[],
  bound: readonly CodeSessionView[],
): CodeThread[] {
  const boundById = new Map<string, CodeSessionView>();
  for (const session of bound) boundById.set(session.session_id, session);
  const threads: CodeThread[] = [];
  const seen = new Set<string>();
  for (const entry of listed) {
    if (!entry.code) continue;
    seen.add(entry.id);
    const view = boundById.get(entry.id);
    const workspace = entry.code.workspace;
    threads.push({
      id: entry.id,
      title: entry.title,
      repo: view?.repo?.trim() ?? "",
      workspace,
      worktree: pathBasename(workspace),
      branch: entry.code.branch || view?.branch || "",
      deviceId: view?.device_id ?? null,
      deviceName: view?.device_name?.trim() || view?.device_id || null,
      teammateId: entry.code.teammate?.id ?? view?.teammate?.id ?? null,
      teammateName: entry.code.teammate?.name?.trim() || view?.teammate?.name?.trim() || null,
      entry,
    });
  }
  for (const session of bound) {
    if (seen.has(session.session_id)) continue;
    seen.add(session.session_id);
    threads.push({
      id: session.session_id,
      title: session.title ?? "",
      repo: session.repo?.trim() ?? "",
      workspace: session.workspace_root,
      worktree: pathBasename(session.workspace_root),
      branch: session.branch ?? "",
      deviceId: session.device_id ?? null,
      deviceName: session.device_name?.trim() || session.device_id || null,
      teammateId: session.teammate?.id ?? null,
      teammateName: session.teammate?.name?.trim() || null,
      entry: null,
    });
  }
  return threads;
}

function isAtlasWorktreePath(path: string): boolean {
  return path.split(/[\\/]+/).includes(".atlas-worktrees");
}

function groupByRepo(threads: readonly CodeThread[]): RepoGroup[] {
  const groups = new Map<string, RepoGroup>();
  for (const thread of threads) {
    const key = `${thread.deviceId ?? "local"}::${thread.repo || thread.workspace}`;
    const group = groups.get(key);
    if (group) {
      group.threads.push(thread);
      if (isAtlasWorktreePath(group.workspace) && !isAtlasWorktreePath(thread.workspace)) {
        group.workspace = thread.workspace;
      }
      if (!group.deviceName && thread.deviceName) group.deviceName = thread.deviceName;
    } else
      groups.set(key, {
        key,
        repo: thread.repo,
        workspace: thread.workspace,
        name: canonicalRepoName(thread.repo, thread.workspace),
        deviceId: thread.deviceId,
        deviceName: thread.deviceName,
        threads: [thread],
      });
  }
  return [...groups.values()];
}

/** Starts a coding thread in `workspace_root` (optionally in a new worktree) and opens it. */
function useStartCodeThread() {
  const { sessions } = useChatStores();
  const navigator = useNavigator();
  const create = useCodeSessionCreate();
  const start = async (
    workspace: string,
    deviceId: string | null = null,
    options: { createWorktree?: boolean } = {},
  ) => {
    const root = workspace.trim();
    if (!root) return;
    const outcome = await attempt(
      create.mutateAsync({
        workspace_root: root,
        ...(deviceId ? { device_id: deviceId } : {}),
        ...(options.createWorktree ? { create_worktree: true } : {}),
      }),
    );
    if (!outcome.ok) {
      toast(
        outcome.error instanceof Error
          ? outcome.error.message
          : `Atlas couldn't open ${pathBasename(root)}.`,
      );
      return;
    }
    sessions.refresh();
    if ("session" in outcome.value)
      navigator.go("session", { id: outcome.value.session.session_id });
  };
  return { start, busy: create.isPending };
}

export function CodeRailSection({
  codeSessions,
  here,
  freshOf,
  waitsOf,
}: {
  codeSessions: readonly SessionListEntry[];
  here: string | null;
  freshOf: (session: SessionListEntry) => boolean;
  waitsOf: (session: SessionListEntry) => boolean;
}) {
  const { chat } = useChatStores();
  const turns = useStore(chat.$turns);
  const { marks } = useSessionMarks();
  const sidePane = useSidePane();
  const { splitSessionId, openSplit, closeSplit } = useSplitSession();
  const bound = useCodeSessionList().data ?? [];
  const [picking, setPicking] = useState(false);
  const [importing, setImporting] = useState(false);
  const { start, busy } = useStartCodeThread();
  const groups = groupByRepo(codeThreads(codeSessions, bound));
  const workingOf = (id: string) =>
    marks?.[id] === "working" || atWork(turnOf(turns.get(id), IDLE));
  const needsApprovalOf = (thread: CodeThread) =>
    (thread.entry ? waitsOf(thread.entry) : false) || marks?.[thread.id] === "needsYou";
  return (
    <section aria-labelledby="rail-code" data-rail-code="" className="flex flex-none flex-col">
      <div className="flex flex-none items-center pt-4 pb-1.5 pl-2.5">
        <div id="rail-code" className="label">
          Code
        </div>
        <div className="ml-auto flex items-center gap-0.5">
          <Button
            variant="ghost"
            size="icon-sm"
            aria-label="Import from Claude Code, Codex, or Antigravity"
            title="Import from Claude Code, Codex, or Antigravity"
            onClick={() => setImporting(true)}
          >
            <Icon name="download" size="s" />
          </Button>
          <Button
            variant="ghost"
            size="icon-sm"
            aria-label="Attach a repository"
            title="Attach a repository"
            onClick={() => setPicking(true)}
          >
            <Icon name="plus" size="s" />
          </Button>
        </div>
      </div>
      <CodeImportDialog
        open={importing}
        onOpenChange={setImporting}
        workspaceRoot={groups[0]?.workspace ?? null}
      />
      {picking && (
        <RepoPicker
          busy={busy}
          onClose={() => setPicking(false)}
          onPick={(path, deviceId) => {
            setPicking(false);
            void start(path, deviceId);
          }}
        />
      )}
      {groups.length === 0 && (
        <button
          data-raw="row"
          type="button"
          onClick={() => setPicking(true)}
          className="flex h-[26px] w-full items-center rounded-lg px-2.5 text-left text-faint text-ink-3 hover:bg-paper-3 hover:text-ink"
        >
          Attach a repo to code
        </button>
      )}
      {groups.length > 0 && (
        <div
          role="group"
          aria-labelledby="rail-code"
          className="flex max-h-[40vh] flex-col gap-px overflow-y-auto [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
        >
          {groups.map((group) => (
            <RepoRows
              key={group.key}
              group={group}
              here={here}
              splitSessionId={splitSessionId}
              busy={busy}
              freshOf={freshOf}
              needsApprovalOf={needsApprovalOf}
              workingOf={workingOf}
              onNew={() => void start(group.workspace, group.deviceId)}
              onNewWorktree={() =>
                void start(group.workspace, group.deviceId, { createWorktree: true })
              }
              onToggleSplit={(id) => {
                if (id === splitSessionId) closeSplit();
                else {
                  if (here) sidePane.close(here);
                  openSplit(id);
                }
              }}
            />
          ))}
        </div>
      )}
    </section>
  );
}

function RepoRows({
  group,
  here,
  splitSessionId,
  busy,
  freshOf,
  needsApprovalOf,
  workingOf,
  onNew,
  onNewWorktree,
  onToggleSplit,
}: {
  group: RepoGroup;
  here: string | null;
  splitSessionId: string | null;
  busy: boolean;
  freshOf: (session: SessionListEntry) => boolean;
  needsApprovalOf: (thread: CodeThread) => boolean;
  workingOf: (id: string) => boolean;
  onNew: () => void;
  onNewWorktree: () => void;
  onToggleSplit: (id: string) => void;
}) {
  const [open, setOpen] = useState(true);
  const baseTip = group.repo ? `${group.repo} (${group.workspace})` : group.workspace;
  const fullTip = group.deviceId ? `${baseTip} on ${group.deviceName || group.deviceId}` : baseTip;
  const railRepoAttr = group.deviceId ? group.key : group.repo || group.workspace;
  return (
    <div
      data-rail-repo={railRepoAttr}
      data-rail-device={group.deviceId ?? undefined}
      className="flex flex-col gap-0.5"
    >
      <div className="group/repo flex h-[28px] min-w-0 items-center gap-0.5 pl-1 text-meta text-ink-2">
        <button
          data-raw="row"
          type="button"
          aria-expanded={open}
          title={fullTip}
          onClick={() => setOpen((was) => !was)}
          className="flex h-[26px] min-w-0 flex-1 items-center gap-1.5 rounded-md px-1.5 text-left text-meta text-ink-2 hover:bg-paper-3 hover:text-ink"
        >
          <Icon name={open ? "down" : "chev"} size="xs" className="text-ink-3" />
          <span className="min-w-0 flex-1 truncate font-medium">{group.name}</span>
          {group.deviceId && (
            <span
              data-rail-machine=""
              className="max-w-[84px] shrink-0 truncate rounded-[4px] border border-hair bg-paper px-1.5 py-0.5 text-faint text-ink-3"
              title={`Machine: ${group.deviceName || group.deviceId}`}
            >
              {group.deviceName || group.deviceId}
            </span>
          )}
        </button>
        <Button
          variant="ghost"
          size="icon-xs"
          data-new-worktree=""
          aria-label={`New worktree thread in ${group.name}`}
          title={`New worktree thread in ${group.name}`}
          disabled={busy}
          onClick={onNewWorktree}
        >
          <Icon name="layers" size="xs" />
        </Button>
        <Button
          variant="ghost"
          size="icon-xs"
          aria-label={`New coding thread in ${group.name}`}
          title={`New coding thread in ${group.name}`}
          disabled={busy}
          onClick={onNew}
        >
          <Icon name="plus" size="xs" />
        </Button>
      </div>
      {open && (
        <div className="ml-2.5 flex flex-col gap-0.5 border-l border-hair pl-2">
          {group.threads.map((thread) => (
            <ThreadRow
              key={thread.id}
              thread={thread}
              current={thread.id === here}
              inSplit={thread.id === splitSessionId}
              canSplit={here !== null && thread.id !== here}
              fresh={thread.entry ? freshOf(thread.entry) : false}
              waits={needsApprovalOf(thread)}
              working={workingOf(thread.id)}
              onToggleSplit={() => onToggleSplit(thread.id)}
            />
          ))}
        </div>
      )}
    </div>
  );
}

function threadStatusOf({
  waits,
  working,
  fresh,
}: {
  waits: boolean;
  working: boolean;
  fresh: boolean;
}): ThreadStatus {
  if (waits) return "needs-approval";
  if (working) return "working";
  if (fresh) return "fresh";
  return "idle";
}

function ThreadRow({
  thread,
  current,
  inSplit,
  canSplit,
  fresh,
  waits,
  working,
  onToggleSplit,
}: {
  thread: CodeThread;
  current: boolean;
  inSplit: boolean;
  canSplit: boolean;
  fresh: boolean;
  waits: boolean;
  working: boolean;
  onToggleSplit: () => void;
}) {
  const { sessions } = useChatStores();
  const navigator = useNavigator();
  const { closeSplit } = useSplitSession();
  const pinned = usePinnedChats();
  const [renaming, setRenaming] = useState(false);
  const [menu, setMenu] = useState(false);
  const name = thread.title ? sessionName(thread) : "New thread";
  const { entry } = thread;
  const location =
    thread.worktree && thread.branch
      ? `${thread.worktree} · ${thread.branch}`
      : thread.worktree || thread.branch;
  const baseTitle = location || name;
  const rowTitle = thread.teammateName
    ? `${baseTitle} · Started by ${thread.teammateName}`
    : baseTitle;
  const status = threadStatusOf({ waits, working, fresh });
  const showBranchPill = Boolean(
    thread.branch && !DEFAULT_BRANCHES.has(thread.branch.toLowerCase()),
  );
  const rowLabel =
    status === "needs-approval"
      ? `${name}, waits on you`
      : status === "working"
        ? `${name}, working`
        : thread.teammateName
          ? `${name}, started by ${thread.teammateName}`
          : name;
  const dotClass =
    status === "needs-approval"
      ? "h-2 w-2 bg-ink ring-2 ring-ink/20"
      : status === "fresh"
        ? "h-1.5 w-1.5 bg-done"
        : current || inSplit
          ? "h-1.5 w-1.5 bg-ink"
          : "h-1.5 w-1.5 bg-ink-4";
  return (
    <div
      data-in-split={inSplit ? "" : undefined}
      className="group/row relative flex items-center gap-0.5"
    >
      {renaming && entry ? (
        <RenameField
          name={name}
          onDone={(title) => {
            setRenaming(false);
            if (title && title !== name) sessions.rename(entry.id, title);
          }}
        />
      ) : (
        <button
          data-raw="tab"
          type="button"
          aria-label={rowLabel}
          aria-current={current ? "page" : undefined}
          title={rowTitle}
          onClick={() => {
            if (inSplit) closeSplit();
            navigator.go("session", { id: thread.id });
          }}
          onContextMenu={(event) => {
            if (!entry) return;
            event.preventDefault();
            setMenu(true);
          }}
          className={cn(
            "flex h-[29px] min-w-0 flex-1 items-center gap-1.5 rounded-lg px-2 text-left text-meta text-ink-2 hover:bg-paper-3 hover:text-ink",
            "focus-visible:bg-paper-3 focus-visible:text-ink focus-visible:shadow-[inset_0_0_0_1px_var(--color-hair)] focus-visible:outline-none",
            (current || inSplit) &&
              "bg-paper text-ink shadow-[inset_0_0_0_1px_var(--color-hair)] hover:bg-paper",
          )}
        >
          {status === "working" ? (
            <span data-thread-status="working" className="inline-flex shrink-0 items-center">
              <WorkingDots />
            </span>
          ) : (
            <span
              aria-hidden="true"
              data-thread-status={status}
              className={cn("shrink-0 rounded-full", dotClass)}
            />
          )}
          <span
            className={cn(
              "min-w-0 flex-1 truncate",
              fresh && "font-bold text-ink",
              !thread.title && "text-ink-3",
            )}
          >
            {name}
          </span>
          {showBranchPill && (
            <span
              data-thread-branch={thread.branch}
              className="max-w-[74px] shrink-0 truncate rounded-[4px] border border-hair bg-paper px-1 py-px font-mono text-faint text-ink-3"
            >
              {thread.branch}
            </span>
          )}
          {thread.teammateName && (
            <span
              data-rail-code-teammate=""
              className="max-w-[76px] shrink-0 truncate rounded-[4px] border border-hair bg-paper px-1.5 py-0.5 text-faint text-ink-3"
              title={`Started by ${thread.teammateName}`}
            >
              {thread.teammateName}
            </span>
          )}
        </button>
      )}
      {!renaming && canSplit && (
        <span
          className={cn(
            "shrink-0 transition-opacity",
            inSplit
              ? "opacity-100"
              : "opacity-0 group-hover/row:opacity-100 group-focus-within/row:opacity-100",
          )}
        >
          <Button
            variant="ghost"
            size="icon-xs"
            data-open-in-split=""
            aria-label={inSplit ? `Close ${name} from split` : `Open ${name} in split`}
            aria-pressed={inSplit}
            title={inSplit ? "Close split pane" : "Open in split"}
            onClick={onToggleSplit}
          >
            <Icon name="panelRight" size="xs" />
          </Button>
        </span>
      )}
      {!renaming && entry && (
        <SessionMenu
          session={entry}
          current={current}
          pinned={pinned.includes(entry.id)}
          onTogglePin={() => togglePinnedChatSynced(entry.id)}
          onRename={() => setRenaming(true)}
          open={menu}
          onOpenChange={setMenu}
        />
      )}
    </div>
  );
}

function RepoPicker({
  busy,
  onClose,
  onPick,
}: {
  busy: boolean;
  onClose: () => void;
  onPick: (path: string, deviceId: string | null) => void;
}) {
  const [selectedDeviceId, setSelectedDeviceId] = useState<string | null>(null);
  const [selectedDeviceName, setSelectedDeviceName] = useState("This computer");
  const repos = useCodeGitRepos(null, true, selectedDeviceId);
  const [path, setPath] = useState("");
  const found = repos.data ?? [];
  return (
    <Modal title="Open a repository" onClose={onClose}>
      <div data-repo-picker="" className="flex flex-col gap-4">
        <div className="flex items-center justify-between gap-3">
          <span className={FIELD_LABEL}>Machine</span>
          <CodeMachineMenu
            deviceId={selectedDeviceId}
            deviceName={selectedDeviceName}
            align="end"
            disabled={busy}
            onSelectDevice={(nextId, nextName) => {
              setSelectedDeviceId(nextId);
              setSelectedDeviceName(nextName);
            }}
          />
        </div>
        {repos.isPending && <p className="m-0 text-meta text-ink-3">Looking for repositories.</p>}
        {found.length > 0 && (
          <ul
            aria-label="Repositories"
            className="-mx-2.5 my-0 flex max-h-[320px] list-none flex-col overflow-y-auto p-0"
          >
            {found.map((repo) => (
              <li key={repo.path}>
                <button
                  data-raw="row"
                  type="button"
                  disabled={busy}
                  title={repo.path}
                  onClick={() => onPick(repo.path, selectedDeviceId)}
                  className="flex w-full min-w-0 items-center gap-2.5 rounded-inset px-2.5 py-2 text-left text-body text-ink hover:bg-paper"
                >
                  <Icon name="folder" size="s" className="flex-none text-ink-3" />
                  <span className="min-w-0 flex-1 truncate">{repo.name}</span>
                  {repo.branch && (
                    <span className="max-w-[50%] truncate text-meta text-ink-3">{repo.branch}</span>
                  )}
                </button>
              </li>
            ))}
          </ul>
        )}
        <form
          className="flex items-end gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            if (path.trim()) onPick(path.trim(), selectedDeviceId);
          }}
        >
          <label className={cn(FIELD_GROUP, "flex-1")}>
            {found.length > 0 ? "Or a folder" : "Folder"}
            <input
              type="text"
              aria-label={selectedDeviceId ? "Remote folder path" : "Local folder path"}
              placeholder={selectedDeviceId ? "/path/to/remote/repo" : "/path/to/repo-or-worktree"}
              value={path}
              onChange={(event) => setPath(event.target.value)}
              className={`${FIELD_LOOK} w-full px-3 py-[7px] text-body`}
            />
          </label>
          <Button type="submit" variant="primary" disabled={busy || !path.trim()}>
            Open
          </Button>
        </form>
      </div>
    </Modal>
  );
}
