// One project on Make's shelf: its newest screens in its window, or what its job said of it, its
// name and how the work on it stands under it.
import type { ReactNode } from "react";
import { WorkingDots } from "../../../components/working-dots";
import { useRepZone } from "../../../api/settings";
import { agoIn } from "../../../lib/shelf-days";
import { ShelfPiece } from "../shelf";
import { footOf, newestOf, type Project } from "./sites";
import { SITE_WORDS } from "./site-words";

export function SiteFoot({ project }: { project: Project }): ReactNode {
  const foot = footOf(project);
  if (foot === "working")
    return (
      <span
        data-site-foot="working"
        className="flex min-w-0 items-center gap-1.5 text-faint text-ink-3"
      >
        <WorkingDots />
        <span>{SITE_WORDS.onIt}</span>
      </span>
    );
  if (foot === "ready")
    return (
      <span data-site-foot="ready" className="truncate text-faint font-medium text-ink">
        {SITE_WORDS.ready}
      </span>
    );
  if (foot === "couldNot")
    return (
      <span data-site-foot="couldNot" className="truncate text-faint text-ink-3">
        {SITE_WORDS.couldNot}
      </span>
    );
  return null;
}

const changedWords = (project: Project, now: number, zone: string | undefined): string => {
  const newest = newestOf(project);
  return newest ? agoIn(newest.started_at * 1000, now, zone) : "";
};

const STATE = {
  working: SITE_WORDS.onIt,
  ready: SITE_WORDS.ready,
  couldNot: SITE_WORDS.couldNot,
} as const;

export function SiteTile({
  project,
  now,
  onOpen,
}: {
  project: Project;
  now: number;
  onOpen: (project: Project) => void;
}) {
  const foot = footOf(project);
  const zone = useRepZone();
  return (
    <ShelfPiece
      source={{ as: "app", project }}
      icon="browser"
      title={project.name}
      word="App"
      label={foot ? `${project.name}, ${STATE[foot]}` : project.name}
      description={changedWords(project, now, zone)}
      note={foot && <SiteFoot project={project} />}
      onOpen={() => onOpen(project)}
      data={{ "data-site-tile": project.name }}
      button={{ "data-site": project.name }}
    />
  );
}
