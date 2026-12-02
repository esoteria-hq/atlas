// Sites and apps, from the engine's job cards (FIX-SPEC-CODING-1 C1-R4, C1-R5): one project a
// tile, its jobs newest first, the projects ordered by their newest job. Pure, for the tests.
import type { CodingJobArtifact, CodingJobCard } from "../../../../contract/generated";
import { UNDER_WAY } from "../../../api/coding-jobs";
import { SITE_WORDS } from "./site-words";

export interface Project {
  /** The job cards' `project` string: the project's name and its key. */
  name: string;
  /** Its jobs, newest first. */
  jobs: readonly CodingJobCard[];
}

const newestFirst = (a: CodingJobCard, b: CodingJobCard) => b.started_at - a.started_at;

/** The projects in `cards`, one each, newest job first; the projects newest first. */
export function projectsOf(cards: readonly CodingJobCard[]): Project[] {
  const by = new Map<string, CodingJobCard[]>();
  for (const card of cards) {
    const name = card.project.trim();
    if (!name) continue;
    by.set(name, [...(by.get(name) ?? []), card]);
  }
  return [...by.entries()]
    .map(([name, jobs]) => ({ name, jobs: [...jobs].sort(newestFirst) }))
    .sort((a, b) => (b.jobs[0]?.started_at ?? 0) - (a.jobs[0]?.started_at ?? 0));
}

/** The newest picture any of the project's jobs saved, that can be read (it has a file id). */
export function pictureOf(project: Project): CodingJobArtifact | null {
  for (const job of project.jobs)
    for (const each of job.artifacts ?? []) if (each.kind === "image" && each.file_id) return each;
  return null;
}

/** The newest job that finished, whose summary a cover shows. */
export const finishedOf = (project: Project): CodingJobCard | null =>
  project.jobs.find((job) => job.state === "done") ?? null;

/** The newest job, which words said in the view go to. */
export const newestOf = (project: Project): CodingJobCard | null => project.jobs[0] ?? null;

/** What a tile's foot says at rest (C1-R5), from its newest job; null for nothing to say. No
 * pause mark: a site is never a stop (G-3). */
export function footOf(project: Project): "working" | "ready" | "couldNot" | null {
  const newest = newestOf(project);
  if (!newest) return null;
  if (UNDER_WAY.has(newest.state)) return "working";
  const asked = project.jobs.find((job) => job.pull_request);
  if (
    asked?.pull_request &&
    (asked.pull_request.state === "draft" || asked.pull_request.state === "open")
  )
    return "ready";
  if (newest.state === "failed") return "couldNot";
  return null;
}

/** A job's state in the concept's words (C1-R6's table); null for one whose state the engine does
 * not know, which says nothing rather than something untrue. */
export function stateWords(job: CodingJobCard): string | null {
  if (job.state === "unknown") return null;
  if (UNDER_WAY.has(job.state)) return SITE_WORDS.onIt;
  const request = job.pull_request?.state;
  if (request === "draft" || request === "open") return SITE_WORDS.ready;
  if (request === "merged") return SITE_WORDS.accepted;
  if (request === "closed") return SITE_WORDS.setAside;
  if (job.state === "failed") return SITE_WORDS.couldNot;
  if (job.state === "stopped") return SITE_WORDS.stopped;
  return SITE_WORDS.done;
}

/** `N files changed`, only when the job reports its changes. */
export const filesWords = (job: CodingJobCard): string | null =>
  job.changes ? SITE_WORDS.files(job.changes.files) : null;

/** The ids of the published files a job saved (an artifact's `file_id`): each is drawn on its site,
 * and left out of Make's own shelves while the shelf is drawn (Fable's ruling 3). By that id only,
 * never by chat: a piece made in the same chat that no job saved is still a piece. */
export function siteFileIds(projects: readonly Project[]): ReadonlySet<string> {
  return new Set(
    projects.flatMap((project) =>
      project.jobs.flatMap((job) => (job.artifacts ?? []).flatMap((each) => each.file_id ?? [])),
    ),
  );
}
