// The fake engine's coding jobs, as atlas/api/coding_job_cards.py carries them out.
import {
  type CodingJobCard,
  type CodingJobDiffResult,
  type CodingJobEntry,
  type CodingJobState,
  type CodingJobWorkResult,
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
  | "coding_job.open_folder";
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

  constructor(engine: FakeEngine) {
    this.jobs = new FakeAskedCards((card) =>
      engine.publish(card.session_id, "coding_job.card", { card }),
    );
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
  };
}

const NO_SUCH = "There's no such coding job.";
