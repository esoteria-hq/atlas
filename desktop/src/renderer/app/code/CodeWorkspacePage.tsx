// The Code workspace (`code`): with no session open, a calm "What should we build?" landing that
// starts one; with one open (`id`), its single thread and composer, and the Diff Drawer on demand.
import { useStore } from "@nanostores/react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type { CodingJobCard, CodingJobWorkResult } from "../../../contract/generated";
import { AlreadyDone, reason } from "../../api";
import {
  codingJobWorkKey,
  codingProjectsQuery,
  UNDER_WAY,
  useCodingDirectActions,
  useCodingJobWork,
  useKeepCodingJob,
} from "../../api/coding-jobs";
import { useEngine } from "../../api/engine-context";
import { Icon } from "../../components/icon";
import { Skeleton } from "../../components/page";
import { toast } from "../../components/toast";
import { attempt } from "../../lib/attempt";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";
import { type CodingComposerConfig, type CodingTarget, INITIAL_CODING_CONFIG } from "../session";
import { useScreenMeta } from "../shell/screen-meta";
import { CodeComposer, type CodeComposerSend } from "./CodeComposer";
import { CodeDiffDrawer, type DiffFocus } from "./CodeDiffDrawer";
import { CodeHeader } from "./CodeHeader";
import { CodeThread } from "./CodeThread";

export function CodeWorkspacePage() {
  const navigator = useNavigator();
  const { id } = useStore(navigator.$nav);
  return id ? <CodeSession key={id} jobId={id} /> : <CodeLanding />;
}

const MOST_CHIPS = 6;

function targetKey(target: CodingTarget | null): string {
  if (!target) return "";
  if (target.kind === "folder") return `folder:${target.path}`;
  return target.kind === "repo" ? `repo:${target.repo}` : "new";
}

function CodeLanding() {
  useScreenMeta({ crumbs: [["Code"]] });
  const engine = useEngine();
  const navigator = useNavigator();
  const { startDirect } = useCodingDirectActions();
  const projectsRead = useQuery(codingProjectsQuery(engine));
  const [config, setConfig] = useState<CodingComposerConfig>(INITIAL_CODING_CONFIG);

  const chips: CodingTarget[] = [
    ...(projectsRead.data?.projects ?? []).map((project): CodingTarget => ({
      kind: "folder",
      path: project.path,
      name: project.name,
      branch: project.branch,
      repo: project.repo,
    })),
    ...(projectsRead.data?.repositories ?? []).map((repo): CodingTarget => ({
      kind: "repo",
      repo,
      name: repo,
    })),
  ].slice(0, MOST_CHIPS);
  const picked = targetKey(config.target);

  const start = async ({ prompt, skills }: CodeComposerSend): Promise<boolean> => {
    const target = config.target;
    if (!target) {
      toast("Pick a repository or folder to work in first.");
      return false;
    }
    const res = await attempt(
      startDirect({
        session_id: null,
        prompt,
        ...(target.kind === "folder"
          ? {
              folder: target.path,
              ...(target.repo ? { repo: target.repo } : {}),
              workspace_mode: config.workspaceMode,
            }
          : {}),
        ...(target.kind === "repo" ? { repo: target.repo } : {}),
        ...(target.kind === "new_repo" ? { new_repo: true } : {}),
        ...(config.agent ? { agent: config.agent } : {}),
        mode: config.mode,
        ...(skills.length > 0 ? { skills } : {}),
      }),
    );
    if (!res.ok) {
      toast(reason(res.error));
      return false;
    }
    if (res.value instanceof AlreadyDone) return true;
    navigator.go("code", { id: res.value.card.id });
    return true;
  };

  return (
    <div className="flex h-full min-h-0 flex-col overflow-y-auto bg-paper-2">
      <div className="mx-auto flex w-full max-w-[720px] flex-1 flex-col justify-center gap-6 px-6 py-12">
        <div className="flex flex-col items-center gap-2 text-center">
          <h1 className="m-0 font-display text-page font-medium text-ink">What should we build?</h1>
          <p className="m-0 text-lead text-ink-3">
            Pick a repo, describe the change, and a coding agent works on it here.
          </p>
        </div>
        {chips.length > 0 && (
          <div
            role="group"
            aria-label="Recent projects"
            className="flex flex-wrap items-center justify-center gap-1.5"
          >
            {chips.map((target) => {
              const key = targetKey(target);
              const on = key === picked;
              return (
                <button
                  key={key}
                  data-raw="chip"
                  type="button"
                  aria-pressed={on}
                  title={target.kind === "folder" ? target.path : target.name}
                  onClick={() => setConfig({ ...config, target: on ? null : target })}
                  className={cn(
                    "inline-flex max-w-[240px] items-center gap-1.5 rounded-full border px-3 py-1 text-meta transition-colors",
                    on
                      ? "border-ink bg-paper text-ink shadow-(--shadow-sheet)"
                      : "border-hair bg-paper text-ink-2 hover:border-ink-4 hover:text-ink",
                  )}
                >
                  <Icon
                    name={target.kind === "folder" ? "folder" : "eng"}
                    size="xs"
                    className="flex-none text-ink-3"
                  />
                  <span className="truncate">{target.name}</span>
                  {target.kind === "folder" && target.branch && (
                    <span className="max-w-[90px] flex-none truncate font-mono text-label text-ink-3">
                      {target.branch}
                    </span>
                  )}
                </button>
              );
            })}
          </div>
        )}
        <CodeComposer
          label="Describe what to build"
          placeholder={
            config.target
              ? `Describe what to build in ${config.target.name}…`
              : "Pick a repo, then describe what to build…"
          }
          config={config}
          onConfigChange={setConfig}
          onSend={start}
          spacious
        />
      </div>
    </div>
  );
}

/** Subscribes this window to the job's chat so `coding_job.progress` arrives live, not only on
 * the work's slow fallback read: resumed once per chat and kept while the window lives. */
function useFollowJobChat(sessionId: string | null) {
  const engine = useEngine();
  useQuery({
    queryKey: ["code-follow", sessionId],
    enabled: sessionId !== null,
    queryFn: async () => {
      const res = await attempt(engine.request("session.resume", { session_id: sessionId ?? "" }));
      return res.ok;
    },
    staleTime: Number.POSITIVE_INFINITY,
    retry: false,
  });
}

interface Echo {
  text: string;
  /** How many entries the job's conversation had when it was sent. */
  after: number;
}

function CodeSession({ jobId }: { jobId: string }) {
  const engine = useEngine();
  const navigator = useNavigator();
  const queries = useQueryClient();
  const keep = useKeepCodingJob();
  const work = useCodingJobWork(jobId);
  const read = work.data;
  useScreenMeta({ crumbs: [["Code", ["code"]], [read?.card.title ?? "Session"]] });
  useFollowJobChat(read?.card.session_id ?? null);
  const [diffOpen, setDiffOpen] = useState(false);
  const [focus, setFocus] = useState<DiffFocus | null>(null);
  const [echo, setEcho] = useState<Echo | null>(null);

  if (work.isError)
    return (
      <p role="alert" className="m-0 p-6 text-meta text-ink-3">
        {work.error instanceof Error ? work.error.message : "Atlas couldn't read that session."}
      </p>
    );
  if (!read)
    return (
      <div className="p-6">
        <Skeleton />
      </div>
    );

  const { card } = read;
  const going = UNDER_WAY.has(card.state);
  const revision = `${card.state}:${card.changes?.files ?? 0}:${card.changes?.added ?? 0}:${card.changes?.removed ?? 0}`;
  const shownEcho = echo && read.entries.length <= echo.after ? echo.text : null;

  const putCard = (next: CodingJobCard) => {
    keep(next);
    queries.setQueryData<CodingJobWorkResult>(codingJobWorkKey(next.id), (prev) =>
      prev ? { ...prev, card: next } : prev,
    );
  };

  const sendToJob = async (text: string, said: string): Promise<boolean> => {
    const res = await attempt(
      engine.once("coding_job.reply", { job_id: jobId, text, mode: going ? "steer" : "queue" }),
    );
    if (!res.ok) {
      toast(res.error instanceof Error ? res.error.message : "Atlas couldn't send that.");
      return false;
    }
    if (!(res.value instanceof AlreadyDone)) putCard(res.value.card);
    setEcho({ text, after: read.entries.length });
    void queries.invalidateQueries({ queryKey: codingJobWorkKey(jobId) });
    toast(said);
    return true;
  };

  const reply = ({ prompt, skills }: CodeComposerSend) => {
    const lead = skills.map((skill) => `[Use skill: /${skill}]`).join(" ");
    return sendToJob(
      lead ? `${lead}\n${prompt}` : prompt,
      going ? "Sent to the agent." : "Queued a follow-up.",
    );
  };

  const openFile = (path: string) => {
    setFocus({ path, press: (focus?.press ?? 0) + 1 });
    setDiffOpen(true);
  };

  return (
    <div className="flex h-full min-h-0 flex-col bg-paper-2">
      <CodeHeader
        read={read}
        diffOpen={diffOpen}
        onToggleDiff={() => {
          setDiffOpen((was) => !was);
          setFocus(null);
        }}
        onHandedOff={(next) => navigator.go("code", { id: next.id })}
        onCard={putCard}
      />
      <div className="flex min-h-0 flex-1">
        <div className="flex min-h-0 min-w-0 flex-1 flex-col">
          <div className="min-h-0 flex-1 overflow-y-auto">
            <CodeThread read={read} revision={revision} echo={shownEcho} onOpenFile={openFile} />
          </div>
          <div className="mx-auto w-full max-w-[780px] flex-none px-6 pt-1 pb-4">
            <CodeComposer
              label="Message the coding agent"
              placeholder={
                going
                  ? "Steer the agent…"
                  : card.state === "failed"
                    ? "Say how to retry…"
                    : "Ask for a follow-up…"
              }
              jobId={jobId}
              hint={
                going
                  ? "Steers the agent while it works · @ to mention a file"
                  : "Queues a follow-up · @ to mention a file"
              }
              onSend={reply}
            />
          </div>
        </div>
        {diffOpen && (
          <div className="flex min-h-0 w-[46%] max-w-[760px] min-w-[360px] flex-none border-l border-hair">
            <CodeDiffDrawer
              card={card}
              revision={revision}
              focus={focus}
              onClose={() => setDiffOpen(false)}
              onComment={(text) => sendToJob(text, "Sent your comment to the thread.")}
            />
          </div>
        )}
      </div>
    </div>
  );
}
