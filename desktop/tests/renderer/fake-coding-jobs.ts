// The fake engine's coding jobs, as atlas/api/coding_job_cards.py carries them out.
import {
  type CodingJobCard,
  type CodingJobDiffResult,
  type CodingJobEntry,
  type CodingJobGitActionResult,
  type CodingJobProjectItem,
  type CodingJobStartDirectParams,
  type CodingJobState,
  type CodingJobWorkResult,
  type CodingPendingPermission,
  RPC_ERROR_CODES,
} from "../../src/contract/generated";
import { FakeAskedCards } from "./fake-asked-cards";
import type { FakeEngine } from "./fake-engine";

type Handlers = FakeEngine["handlers"];
type Method =
  | "coding_job.list"
  | "coding_job.stop"
  | "coding_job.work"
  | "coding_job.diff"
  | "coding_job.reply"
  | "coding_job.open_folder"
  | "coding_job.projects"
  | "coding_job.files"
  | "coding_job.start_direct"
  | "coding_job.handoff"
  | "coding_job.permission_reply"
  | "coding_job.git_action";
type Moved = Partial<
  Pick<CodingJobCard, "branch" | "changes" | "pull_request" | "artifacts" | "title" | "error">
>;

export class FakeCodingJobs {
  private readonly jobs: FakeAskedCards<CodingJobCard>;
  /** Every chat's jobs, oldest first. */
  get cards(): CodingJobCard[] {
    return this.jobs.cards;
  }
  /** Each job the user stopped from its card. */
  readonly stopped: string[] = [];
  /** What the engine answers a Stop with instead, in its words. */
  stopRefusal: string | null = null;
  /** Each job's work so far, past its card, by its id. */
  readonly work = new Map<string, Omit<CodingJobWorkResult, "card">>();
  /** How many times each job's work was read. */
  readonly workReads = new Map<string, number>();
  /** Each job's diff, by its id. */
  readonly diffs = new Map<string, CodingJobDiffResult>();
  /** Direct replies sent from the card or side pane. */
  readonly replies: { jobId: string; text: string; mode: string }[] = [];
  /** Local folders opened from the card or side pane. */
  readonly openedFolders: string[] = [];
  /** Available local project folders for the composer repo picker. */
  projects: CodingJobProjectItem[] = [];
  /** Available picked GitHub repositories for the composer repo picker. */
  repositories: string[] = [];
  /** Tracked files returned by `coding_job.files`. */
  repoFiles: string[] = [];
  /** Direct coding launches recorded from the composer. */
  readonly directStarts: CodingJobStartDirectParams[] = [];
  /** Handoffs recorded across harnesses. */
  readonly handoffs: { jobId: string; targetAgent: string; model?: string | null | undefined }[] =
    [];
  /** Permission answers recorded from interactive Build mode prompts. */
  readonly permissionReplies: { jobId: string; requestId: string; decision: string }[] = [];
  /** Git or editor actions recorded from the diff review pane. */
  readonly gitActions: { jobId: string; action: string; message?: string | null | undefined }[] =
    [];
  private readonly engine: FakeEngine;

  constructor(engine: FakeEngine) {
    this.engine = engine;
    this.jobs = new FakeAskedCards((card) =>
      engine.publish(card.session_id, "coding_job.card", { card }),
    );
  }

  /** Publish a live progress update for `jobId` over `coding_job.progress`. */
  progress(
    jobId: string,
    entries: CodingJobEntry[],
    pendingPermission: CodingPendingPermission | null = null,
  ): void {
    const card = this.jobs.find(jobId);
    if (!card) throw new Error(`No coding job ${jobId}.`);
    const existing = this.work.get(jobId) ?? { entries: [] };
    this.work.set(jobId, { ...existing, entries, pending_permission: pendingPermission });
    this.engine.publish(card.session_id, "coding_job.progress", {
      job_id: jobId,
      session_id: card.session_id,
      entries: structuredClone(entries),
      cut: false,
      changes: card.changes ?? null,
      pending_permission: pendingPermission,
    });
  }

  /** A run's CodingAgent launch started the job `card` is. */
  launch(card: CodingJobCard): CodingJobCard {
    return this.jobs.ask(card);
  }

  /** The job moved on: to `state`, with what it now has. */
  move(jobId: string, state: CodingJobState, more: Moved = {}): CodingJobCard {
    const card = this.jobs.find(jobId);
    if (!card) throw new Error(`No coding job ${jobId}.`);
    Object.assign(card, { state, ...more });
    return this.jobs.changed(card);
  }

  /** The job said or did `entry`, which its work shows when next read. */
  said(jobId: string, entry: CodingJobEntry): void {
    const so = this.work.get(jobId) ?? { entries: [] };
    this.work.set(jobId, { ...so, entries: [...so.entries, entry] });
  }

  readonly handlers: Pick<Handlers, Method> = {
    "coding_job.list": ({ session_id }, { answer }) =>
      answer({
        cards: session_id ? this.jobs.of(session_id) : [...this.jobs.cards].reverse(),
      }),
    "coding_job.stop": ({ job_id }, { answer, refuse }) => {
      const card = this.jobs.find(job_id);
      if (!card) return refuse({ code: RPC_ERROR_CODES.INVALID_PARAMS, message: NO_SUCH });
      if (this.stopRefusal)
        return refuse({ code: RPC_ERROR_CODES.UNAVAILABLE, message: this.stopRefusal });
      if (card.state !== "starting" && card.state !== "working")
        return answer({ card: structuredClone(card) });
      this.stopped.push(job_id);
      answer({ card: this.move(job_id, "stopped") });
    },
    "coding_job.work": ({ job_id }, { answer, refuse }) => {
      const card = this.jobs.find(job_id);
      if (!card) return refuse({ code: RPC_ERROR_CODES.INVALID_PARAMS, message: NO_SUCH });
      this.workReads.set(job_id, (this.workReads.get(job_id) ?? 0) + 1);
      answer({
        card: structuredClone(card),
        ...structuredClone(this.work.get(job_id) ?? { entries: [] }),
      });
    },
    "coding_job.diff": ({ job_id }, { answer, refuse }) => {
      const card = this.jobs.find(job_id);
      if (!card) return refuse({ code: RPC_ERROR_CODES.INVALID_PARAMS, message: NO_SUCH });
      answer(structuredClone(this.diffs.get(job_id) ?? { files: [], patch: "", truncated: false }));
    },
    "coding_job.reply": ({ job_id, text, mode }, { answer, refuse }) => {
      const card = this.jobs.find(job_id);
      if (!card) return refuse({ code: RPC_ERROR_CODES.INVALID_PARAMS, message: NO_SUCH });
      this.replies.push({ jobId: job_id, text, mode: mode ?? "steer" });
      answer({ card: this.move(job_id, "working", { error: null }) });
    },
    "coding_job.open_folder": ({ job_id }, { answer, refuse }) => {
      const card = this.jobs.find(job_id);
      if (!card) return refuse({ code: RPC_ERROR_CODES.INVALID_PARAMS, message: NO_SUCH });
      this.openedFolders.push(job_id);
      answer({ opened: true });
    },
    "coding_job.projects": (_params, { answer }) =>
      answer({
        projects: structuredClone(this.projects),
        repositories: [...this.repositories],
        computer_connected: true,
        computer_name: "Test Mac",
      }),
    "coding_job.files": ({ query, limit }, { answer }) => {
      const needle = (query ?? "").trim().toLowerCase();
      const matched = needle
        ? this.repoFiles.filter((file) => file.toLowerCase().includes(needle))
        : this.repoFiles;
      answer({ files: matched.slice(0, limit ?? 60) });
    },
    "coding_job.start_direct": (params, { answer }) => {
      this.directStarts.push(structuredClone(params));
      const sessionId = params.session_id ?? "session-direct-1";
      const id = `job-${String(this.jobs.cards.length + 1).padStart(8, "0")}`;
      const title = params.title ?? params.prompt.slice(0, 60);
      if (!params.session_id) {
        this.engine.seed(sessionId, [["rep", params.prompt]], title);
      }
      const project =
        params.repo ??
        (params.folder
          ? (params.folder.split("/").filter(Boolean).pop() ?? "project")
          : "New project");
      const card = this.launch({
        id,
        session_id: sessionId,
        title,
        agent: params.agent ?? "Pi",
        where: params.place ?? "mac",
        computer: "Mac",
        project,
        state: "working",
        branch: params.workspace_mode === "direct" ? "main" : `atlas/${id}`,
        artifacts: [],
        started_at: 1_700_000_000,
      });
      answer({ session_id: sessionId, card });
    },
    "coding_job.handoff": ({ job_id, target_agent, model }, { answer, refuse }) => {
      const card = this.jobs.find(job_id);
      if (!card) return refuse({ code: RPC_ERROR_CODES.INVALID_PARAMS, message: NO_SUCH });
      this.handoffs.push({ jobId: job_id, targetAgent: target_agent, model });
      const id = `job-${String(this.jobs.cards.length + 1).padStart(8, "0")}`;
      const next = this.launch({
        ...structuredClone(card),
        id,
        agent: target_agent,
        state: "working",
        started_at: card.started_at + 1,
      });
      answer({ card: next });
    },
    "coding_job.permission_reply": ({ job_id, request_id, decision }, { answer, refuse }) => {
      const card = this.jobs.find(job_id);
      if (!card) return refuse({ code: RPC_ERROR_CODES.INVALID_PARAMS, message: NO_SUCH });
      this.permissionReplies.push({ jobId: job_id, requestId: request_id, decision });
      const existing = this.work.get(job_id);
      if (existing) this.work.set(job_id, { ...existing, pending_permission: null });
      answer({ accepted: true });
    },
    "coding_job.git_action": ({ job_id, action, message }, { answer, refuse }) => {
      const card = this.jobs.find(job_id);
      if (!card) return refuse({ code: RPC_ERROR_CODES.INVALID_PARAMS, message: NO_SUCH });
      this.gitActions.push({ jobId: job_id, action, message });
      const result: CodingJobGitActionResult =
        action === "push_pr"
          ? { ok: true, detail: "Opened PR.", pr_url: "https://github.com/esoteria/atlas/pull/999" }
          : { ok: true, detail: `Completed ${action}.` };
      answer(result);
    },
  };
}

const NO_SUCH = "There's no such coding job.";
