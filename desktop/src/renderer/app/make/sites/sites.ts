// Sites and apps, from the engine's job cards: one project a tile, its jobs newest first.
import type { CodingJobArtifact, CodingJobCard } from "../../../../contract/generated";
import { UNDER_WAY } from "../../../api/coding-jobs";
import { SITE_WORDS } from "./site-words";
import type { Project } from "./projects";

export { type Project, projectsOf, siteFileIds } from "./projects";

/** Its screens as its jobs saw them, the newest job's first. */
export const picturesOf = (project: Project): CodingJobArtifact[] =>
  project.jobs.flatMap((job) =>
    (job.artifacts ?? []).filter((each) => each.kind === "image" && each.file_id),
  );

export const pictureOf = (project: Project): CodingJobArtifact | null =>
  picturesOf(project)[0] ?? null;

/** Where its code is: a project named owner/name is a repository on GitHub, or wherever its last
 * request was opened. */
export function hostOf(project: Project): string | null {
  for (const job of project.jobs) {
    const url = job.pull_request?.url;
    if (url && URL.canParse(url)) return `${new URL(url).hostname}/${project.name}`;
  }
  return /^[^/\s]+\/[^/\s]+$/.test(project.name) ? `github.com/${project.name}` : null;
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
