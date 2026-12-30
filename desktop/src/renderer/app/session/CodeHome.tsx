// Code's first page, before a thread: the repository comes first, then the box, then what that
// repository needs now (failing checks, a branch with no pull request) and the branches worked on
// lately. The first message starts a coding thread there and goes into it.
import { useStore } from "@nanostores/react";
import { type ReactNode, useState } from "react";
import type { CodeSessionView } from "../../../contract/generated";
import {
  useCodeGitRepos,
  useCodeSessionCreate,
  useCodeSessionList,
  useCodeSessionUpdate,
} from "../../api/code-sessions";
import { Icon, type IconName } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { pastWhenOf } from "../../lib/time";
import { useNow } from "../../lib/use-now";
import type { Chat, SentWith } from "../../store/chat";
import type { SentFiles } from "../../store/chat-files";
import { $codeTab } from "../../store/code-tab";
import { useNavigator } from "../../store/nav";
import type { BoxHandles } from "./box-handle";
import { useChatStores } from "./chat-context";
import type { CodeSessionPatch } from "./CodeBranchMenu";
import { ModelEffortPicker } from "./CodeModelPicker";
import { RepoPicker } from "./CodeRailSection";
import { useCodePrStatus } from "./CodeWorkspaceActions";
import { repoShortName } from "./CodeWorktreeBar";
import { START_GRID, StartTile } from "./start-tile";

interface Place {
  path: string;
  /** Its owner and name on its host; empty for a folder with none. */
  repo: string;
  name: string;
  branch: string;
  deviceId: string | null;
}

const DEFAULT_BRANCHES = new Set(["", "main", "master"]);
const lastSegment = (path: string) =>
  path
    .split(/[\\/]+/)
    .filter(Boolean)
    .at(-1) ?? path;

/** Resolves once the chat shows `id` and can take words; false when the user went elsewhere. */
function ready(chat: Chat, id: string): Promise<boolean> {
  return new Promise((done) => {
    let stop: (() => void) | null = null;
    const look = () => {
      const { sessionId, opening } = chat.$chat.get();
      if (sessionId === id && opening) return false;
      stop?.();
      done(sessionId === id);
      return true;
    };
    if (!look()) stop = chat.$chat.listen(() => void look());
  });
}

/** What the thread will run on, chosen before there is one. */
type Choice = Pick<
  CodeSessionView,
  "model_override" | "effort_override" | "advisor_model" | "advisor_effort"
>;

const chosenWith = (was: Choice, patch: CodeSessionPatch): Choice => ({
  model_override: patch.clear_model_override
    ? null
    : (patch.model_override ?? was.model_override ?? null),
  effort_override: patch.clear_effort_override
    ? null
    : (patch.effort_override ?? was.effort_override ?? null),
  advisor_model: patch.clear_advisor_model
    ? null
    : (patch.advisor_model ?? was.advisor_model ?? null),
  advisor_effort: patch.clear_advisor_effort
    ? null
    : (patch.advisor_effort ?? was.advisor_effort ?? null),
});

export interface CodeHome {
  /** The model and effort the thread starts on, in the box's keys. */
  picker: ReactNode;
  above: ReactNode;
  below: ReactNode;
  send: (text: string, sentWith: SentWith) => boolean;
  sendFiles: (files: readonly File[]) => Promise<SentFiles>;
}

/** Code's first page, or null while the page is an ordinary chat's. */
export function useCodeHome(empty: boolean, box: BoxHandles): CodeHome | null {
  const on = useStore($codeTab) && empty;
  const { chat, sessions, unsent } = useChatStores();
  const navigator = useNavigator();
  const create = useCodeSessionCreate();
  const update = useCodeSessionUpdate();
  const [choice, setChoice] = useState<Choice>({});
  const repos = useCodeGitRepos(null, on).data;
  const [chosen, setChosen] = useState<Place | null>(null);
  const [picking, setPicking] = useState(false);
  if (!on) return null;
  const last = repos?.find((repo) => repo.last_used_at != null);
  const place: Place | null =
    chosen ??
    (last
      ? {
          path: last.path,
          repo: last.repo ?? "",
          name: last.name,
          branch: last.branch ?? "",
          deviceId: last.device_id ?? null,
        }
      : null);

  const open = async (at: Place): Promise<string | null> => {
    const made = await attempt(
      create.mutateAsync({
        workspace_root: at.path,
        ...(at.deviceId ? { device_id: at.deviceId } : {}),
        ...(choice.model_override ? { model_override: choice.model_override } : {}),
        ...(choice.advisor_model ? { advisor_model: choice.advisor_model } : {}),
        ...(choice.advisor_effort ? { advisor_effort: choice.advisor_effort } : {}),
      }),
    );
    if (!made.ok || !("session" in made.value)) {
      const why = !made.ok && made.error instanceof Error ? made.error.message : null;
      toast(why ?? `Atlas couldn't open ${at.name}.`);
      return null;
    }
    const id = made.value.session.session_id;
    // A new thread takes every choice but its effort, which is set before its first message.
    if (choice.effort_override) {
      const { effort_override } = choice;
      const set = await attempt(update.mutateAsync({ session_id: id, effort_override }));
      if (!set.ok) toast("Atlas couldn't set the effort. This thread runs on the default.");
    }
    sessions.refresh();
    chat.open(id);
    navigator.settle(id);
    return id;
  };
  const start = async (at: Place, text: string, sentWith: SentWith) => {
    const id = await open(at);
    if (!id) return void box.put(text);
    // The thread keeps the words if the user has gone on, or it can't take them yet.
    if (!(await ready(chat, id)) || !chat.send(text, sentWith)) unsent.recover(id, text);
  };
  return {
    picker: (
      <ModelEffortPicker
        codeSession={{ session_id: "", workspace_root: "", approval_mode: "ask", ...choice }}
        showReviewer
        onUpdate={(patch) => setChoice((was) => chosenWith(was, patch))}
      />
    ),
    send: (text, sentWith) => {
      if (chat.$chat.get().sessionId) return chat.send(text, sentWith);
      if (!place) {
        setPicking(true);
        return false;
      }
      void start(place, text, sentWith);
      return true;
    },
    sendFiles: async (files) => {
      if (!place) {
        setPicking(true);
        throw new Error("choose a repository first.");
      }
      const id = await open(place);
      if (!id || !(await ready(chat, id))) throw new Error(`${place.name} couldn't be opened.`);
      return chat.sendFiles(files);
    },
    above: (
      <div className="flex w-full items-center justify-between gap-3">
        <Button
          type="button"
          variant="quiet"
          aria-label={place ? `Repository: ${place.name}` : undefined}
          disabled={create.isPending}
          onClick={() => setPicking(true)}
        >
          <Icon name="folder" size="s" />
          {place ? place.name : "Choose a repository"}
          {place?.branch && (
            <span className="max-w-[220px] truncate font-mono text-faint font-normal text-ink-3">
              {place.branch}
            </span>
          )}
          <Icon name="down" size="xs" />
        </Button>
        <Button type="button" variant="quiet" onClick={() => $codeTab.set(false)}>
          Chat instead
        </Button>
        {picking && (
          <RepoPicker
            busy={create.isPending}
            onClose={() => setPicking(false)}
            onPick={(path, deviceId) => {
              setPicking(false);
              const known = repos?.find((repo) => repo.path === path);
              setChosen({
                path,
                deviceId,
                repo: known?.repo ?? "",
                name: known?.name ?? lastSegment(path),
                branch: known?.branch ?? "",
              });
            }}
          />
        )}
      </div>
    ),
    below: (
      <CodeStarts
        place={place}
        onWords={(words) => void box.put(words)}
        onThread={(id, words) => {
          if (words) unsent.recover(id, words);
          navigator.go("session", { id });
        }}
      />
    ),
  };
}

interface Start {
  icon: IconName;
  words: string;
  line?: string;
  /** The thread it goes on in; none starts from this page's box. */
  thread?: string;
  starts: string;
  waits?: boolean;
}

const ANY_REPO: readonly Start[] = [
  { icon: "alert", words: "Find and fix a bug", starts: "Help me track down and fix a bug: " },
  {
    icon: "research",
    words: "Review my recent changes",
    starts: "Review my recent changes and call out any bugs or edge cases.",
  },
  {
    icon: "doc",
    words: "Explain this codebase",
    starts: "Explain the architecture of this codebase and where the main entry points live.",
  },
];

const RECENT_SHOWN = 3;

function CodeStarts({
  place,
  onWords,
  onThread,
}: {
  place: Place | null;
  onWords: (words: string) => void;
  onThread: (id: string, words?: string) => void;
}) {
  const now = useNow(60_000);
  const threads = useCodeSessionList().data ?? [];
  const latest =
    threads.find(
      (thread) =>
        !!place &&
        (thread.workspace_root === place.path || (!!place.repo && thread.repo === place.repo)),
    ) ?? null;
  const starts = [...useNeedsOf(latest), ...ANY_REPO].slice(0, 3);
  const recent = threads.slice(0, RECENT_SHOWN);
  return (
    <div className="flex w-full flex-col gap-3">
      <ul aria-label="Start with" className={START_GRID}>
        {starts.map((one) => (
          <li key={one.words} className="min-w-0">
            <StartTile
              icon={one.icon}
              words={one.words}
              {...(one.line ? { line: one.line, fact: true } : {})}
              waits={one.waits ?? false}
              onPick={() => (one.thread ? onThread(one.thread, one.starts) : onWords(one.starts))}
            />
          </li>
        ))}
      </ul>
      {recent.length > 0 && (
        <ul
          aria-label="Recent branches"
          className="m-0 flex list-none flex-col rounded-paper-2 bg-paper-2 p-1.5 shadow-(--shadow-card) [@media(max-height:680px)]:hidden"
        >
          {recent.map((thread) => (
            <li key={thread.session_id}>
              <button
                type="button"
                data-raw="row"
                onClick={() => onThread(thread.session_id)}
                className="flex h-10 w-full min-w-0 items-center gap-3 rounded-inset px-2.5 text-left text-body text-ink transition-colors hover:bg-paper"
              >
                <Icon name="term" className="text-ink-2" />
                <span className="min-w-0 flex-1 truncate font-medium" title={thread.title}>
                  {thread.title || "New thread"}
                </span>
                <span className="min-w-0 max-w-[45%] truncate font-mono text-faint text-ink-3">
                  {[repoShortName(thread), thread.branch].filter(Boolean).join(" · ")}
                </span>
                {thread.last_activity_at != null && (
                  <span className="flex-none text-meta text-ink-3">
                    {pastWhenOf(thread.last_activity_at * 1000, new Date(now))}
                  </span>
                )}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** What the branch of `thread` needs next, from its pull request as GitHub has it. */
function useNeedsOf(thread: CodeSessionView | null): Start[] {
  const read = useCodePrStatus(thread?.session_id ?? null, { includeLogs: false }).data;
  if (!thread || !read) return [];
  const branch = read.branch || thread.branch || "";
  const failing = (read.checks ?? []).filter((check) => check.state === "fail");
  if (failing.length > 0) {
    const names = failing.map((check) => check.name).join(", ");
    return [
      {
        icon: "x",
        words:
          failing.length === 1 ? "Fix the failing check" : `Fix ${failing.length} failing checks`,
        line: `${branch} · ${names}`,
        starts: `These checks fail on ${branch}: ${names}. Find out why and fix them.`,
        thread: thread.session_id,
        waits: true,
      },
    ];
  }
  if (read.status === "no_pr" && !DEFAULT_BRANCHES.has(branch))
    return [
      {
        icon: "out",
        words: "Open a pull request",
        line: branch,
        starts: `Open a pull request for ${branch}, with a title and description from its changes.`,
        thread: thread.session_id,
      },
    ];
  return [];
}
