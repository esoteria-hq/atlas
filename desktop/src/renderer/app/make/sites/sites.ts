// Sites and apps, from the engine's job cards: one project a tile, its jobs newest first.
import type { CodingJobArtifact, CodingJobCard } from "../../../../contract/generated";
import { UNDER_WAY } from "../../../api/coding-jobs";
import { SITE_WORDS } from "./site-words";

export interface Project {
  name: string;
  jobs: readonly CodingJobCard[];
}

const newestFirst = (a: CodingJobCard, b: CodingJobCard) => b.started_at - a.started_at;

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

export function pictureOf(project: Project): CodingJobArtifact | null {
  for (const job of project.jobs)
    for (const each of job.artifacts ?? []) if (each.kind === "image" && each.file_id) return each;
  return null;
}

export const finishedOf = (project: Project): CodingJobCard | null =>
  project.jobs.find((job) => job.state === "done") ?? null;

export const newestOf = (project: Project): CodingJobCard | null => project.jobs[0] ?? null;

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

export const filesWords = (job: CodingJobCard): string | null =>
  job.changes ? SITE_WORDS.files(job.changes.files) : null;

export function siteFileIds(projects: readonly Project[]): ReadonlySet<string> {
  return new Set(
    projects.flatMap((project) =>
      project.jobs.flatMap((job) => (job.artifacts ?? []).flatMap((each) => each.file_id ?? [])),
    ),
  );
}
