// The apps Atlas built, one a project, from the coding jobs that worked on each; and the files that
// are an app's own (its screenshots), which no list of files shows loose.
import type { CodingJobCard } from "../../../../contract/generated";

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

export function siteFileIds(projects: readonly Project[]): ReadonlySet<string> {
  return new Set(
    projects.flatMap((project) =>
      project.jobs.flatMap((job) => (job.artifacts ?? []).flatMap((each) => each.file_id ?? [])),
    ),
  );
}
