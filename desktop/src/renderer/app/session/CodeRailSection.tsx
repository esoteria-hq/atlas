// The rail's Code section above Chats: Atlas Code threads grouped under the repository each works
// in, a one-press new thread per repository, and a compact picker to attach another repository.
import { useState } from "react";
import type { CodeSessionView, SessionListEntry } from "../../../contract/generated";
import { useCodeGitRepos, useCodeSessionCreate, useCodeSessionList } from "../../api/code-sessions";
import { Icon } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";
import { usePinnedChats } from "../../store/pinned-chats";
import { togglePinnedChatSynced } from "../../store/sync-state";
import { useChatStores } from "./chat-context";
import { RenameField } from "./RenameField";
import { SessionMenu } from "./SessionMenu";
import { sessionName } from "./session-name";

/** One coding thread as the rail draws it: from the chat list, or a new one not yet listed. */
interface CodeThread {
  id: string;
  title: string;
  workspace: string;
  branch: string;
  /** Its line in the chat list, for its menu; null for a thread with no message yet. */
  entry: SessionListEntry | null;
}

interface RepoGroup {
  workspace: string;
  name: string;
  threads: CodeThread[];
}

/** The last folder of a workspace path: what the user calls the repository. */
function repoName(workspace: string): string {
  const parts = workspace.split(/[\\/]+/).filter(Boolean);
  return parts.at(-1) ?? workspace;
}

/** Listed code threads first, in the chat list's order, then code sessions not listed yet. */
function codeThreads(
  listed: readonly SessionListEntry[],
  bound: readonly CodeSessionView[],
): CodeThread[] {
  const threads: CodeThread[] = [];
  const seen = new Set<string>();
  for (const entry of listed) {
    if (!entry.code) continue;
    seen.add(entry.id);
    threads.push({
      id: entry.id,
      title: entry.title,
      workspace: entry.code.workspace,
      branch: entry.code.branch ?? "",
      entry,
    });
  }
  for (const session of bound) {
    if (seen.has(session.session_id)) continue;
    seen.add(session.session_id);
    threads.push({
      id: session.session_id,
      title: session.title ?? "",
      workspace: session.workspace_root,
      branch: session.branch ?? "",
      entry: null,
    });
  }
  return threads;
}

function groupByRepo(threads: readonly CodeThread[]): RepoGroup[] {
  const groups = new Map<string, RepoGroup>();
  for (const thread of threads) {
    const group = groups.get(thread.workspace);
    if (group) group.threads.push(thread);
    else
      groups.set(thread.workspace, {
        workspace: thread.workspace,
        name: repoName(thread.workspace),
        threads: [thread],
      });
  }
  return [...groups.values()];
}

/** Starts a coding thread in `workspace_root` and opens it. */
function useStartCodeThread() {
  const { sessions } = useChatStores();
  const navigator = useNavigator();
  const create = useCodeSessionCreate();
  const start = async (workspace: string) => {
    const root = workspace.trim();
    if (!root) return;
    try {
      const made = await create.mutateAsync({ workspace_root: root });
      sessions.refresh();
      if ("session" in made) navigator.go("session", { id: made.session.session_id });
    } catch (error) {
      toast(error instanceof Error ? error.message : `Atlas couldn't open ${repoName(root)}.`);
    }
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
  const bound = useCodeSessionList().data ?? [];
  const [picking, setPicking] = useState(false);
  const { start, busy } = useStartCodeThread();
  const groups = groupByRepo(codeThreads(codeSessions, bound));
  return (
    <section aria-labelledby="rail-code" data-rail-code="" className="flex flex-none flex-col">
      <div className="flex flex-none items-center pt-4 pb-1.5 pl-2.5">
        <div id="rail-code" className="label">
          Code
        </div>
        <Button
          variant="ghost"
          size="icon-sm"
          className="ml-auto"
          aria-label="Attach a repository"
          aria-expanded={picking}
          title="Attach a repository"
          onClick={() => setPicking((open) => !open)}
        >
          <Icon name="plus" size="s" />
        </Button>
      </div>
      {picking && (
        <RepoPicker
          busy={busy}
          onPick={(path) => {
            setPicking(false);
            void start(path);
          }}
        />
      )}
      {groups.length === 0 && !picking && (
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
              key={group.workspace}
              group={group}
              here={here}
              busy={busy}
              freshOf={freshOf}
              waitsOf={waitsOf}
              onNew={() => void start(group.workspace)}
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
  busy,
  freshOf,
  waitsOf,
  onNew,
}: {
  group: RepoGroup;
  here: string | null;
  busy: boolean;
  freshOf: (session: SessionListEntry) => boolean;
  waitsOf: (session: SessionListEntry) => boolean;
  onNew: () => void;
}) {
  return (
    <div data-rail-repo={group.workspace} className="flex flex-col gap-px">
      <div
        className="group/repo flex h-[28px] min-w-0 items-center gap-2 pl-2.5 text-meta text-ink-2"
        title={group.workspace}
      >
        <Icon name="folder" size="xs" />
        <span className="min-w-0 flex-1 truncate font-medium">{group.name}</span>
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
      <div className="ml-2.5 flex flex-col gap-px border-l border-hair pl-2">
        {group.threads.map((thread) => (
          <ThreadRow
            key={thread.id}
            thread={thread}
            current={thread.id === here}
            fresh={thread.entry ? freshOf(thread.entry) : false}
            waits={thread.entry ? waitsOf(thread.entry) : false}
          />
        ))}
      </div>
    </div>
  );
}

function ThreadRow({
  thread,
  current,
  fresh,
  waits,
}: {
  thread: CodeThread;
  current: boolean;
  fresh: boolean;
  waits: boolean;
}) {
  const { sessions } = useChatStores();
  const navigator = useNavigator();
  const pinned = usePinnedChats();
  const [renaming, setRenaming] = useState(false);
  const [menu, setMenu] = useState(false);
  const name = thread.title ? sessionName(thread) : "New code thread";
  const { entry } = thread;
  return (
    <div className="group/row relative flex items-center">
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
          aria-label={waits ? `${name}, waits on you` : name}
          aria-current={current ? "page" : undefined}
          onClick={() => navigator.go("session", { id: thread.id })}
          onContextMenu={(event) => {
            if (!entry) return;
            event.preventDefault();
            setMenu(true);
          }}
          className={cn(
            "flex min-h-[30px] w-full min-w-0 items-center gap-2 rounded-lg px-2 py-1 text-left text-meta text-ink-2 hover:bg-paper-3 hover:text-ink",
            "focus-visible:bg-paper-3 focus-visible:text-ink focus-visible:shadow-[inset_0_0_0_1px_var(--color-hair)] focus-visible:outline-none",
            current &&
              "bg-paper-2 text-ink shadow-[inset_0_0_0_1px_var(--color-hair-2)] hover:bg-paper-2",
          )}
        >
          <Icon name="eng" size="xs" />
          <span className="flex min-w-0 flex-1 flex-col">
            <span
              className={cn(
                "truncate",
                fresh && "font-bold text-ink",
                !thread.title && "text-ink-3",
              )}
              title={name}
            >
              {name}
            </span>
            {thread.branch && (
              <span className="truncate font-mono text-faint text-ink-3">{thread.branch}</span>
            )}
          </span>
        </button>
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

function RepoPicker({ busy, onPick }: { busy: boolean; onPick: (path: string) => void }) {
  const repos = useCodeGitRepos();
  const [path, setPath] = useState("");
  const found = repos.data ?? [];
  return (
    <div
      data-repo-picker=""
      className="mb-1.5 flex flex-col gap-1 rounded-[10px] border border-hair bg-paper-2 p-1.5 shadow-card"
    >
      <div className="px-1.5 pt-0.5 text-faint text-ink-3">Open repository</div>
      {repos.isPending && <div className="px-1.5 text-faint text-ink-3">Looking for repos</div>}
      {found.length > 0 && (
        <ul
          aria-label="Repositories"
          className="m-0 flex max-h-40 list-none flex-col overflow-y-auto p-0"
        >
          {found.map((repo) => (
            <li key={repo.path}>
              <button
                data-raw="row"
                type="button"
                disabled={busy}
                title={repo.path}
                onClick={() => onPick(repo.path)}
                className="flex h-[28px] w-full min-w-0 items-center gap-2 rounded-md px-1.5 text-left text-meta text-ink-2 hover:bg-paper-3 hover:text-ink"
              >
                <Icon name="folder" size="xs" />
                <span className="min-w-0 flex-1 truncate">{repo.name}</span>
                {repo.branch && (
                  <span className="max-w-[40%] truncate font-mono text-faint text-ink-3">
                    {repo.branch}
                  </span>
                )}
              </button>
            </li>
          ))}
        </ul>
      )}
      <form
        className="flex items-center gap-1"
        onSubmit={(event) => {
          event.preventDefault();
          if (path.trim()) onPick(path.trim());
        }}
      >
        <input
          type="text"
          aria-label="Local folder path"
          placeholder="/path/to/repo"
          value={path}
          onChange={(event) => setPath(event.target.value)}
          className="h-[28px] min-w-0 flex-1 rounded-md bg-paper px-2 font-mono text-faint text-ink shadow-[inset_0_0_0_1px_var(--color-hair-2)] outline-none placeholder:text-ink-4 focus-visible:shadow-[inset_0_0_0_1.5px_var(--color-ink)]"
        />
        <Button type="submit" size="sm" disabled={busy || !path.trim()}>
          Open
        </Button>
      </form>
    </div>
  );
}
