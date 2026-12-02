// Make's `Sites and apps` (FIX-SPEC-CODING-1 C1-R4): one tile a project, above Make's `Today`,
// inside Make's one roving grid. Drawn only when the jobs across chats are read and hold at least
// one project; with the read absent (today: V79), refused or empty, nothing is drawn: no label, no
// empty line, no door. One row of the grid, then `All N`, which opens the rest here (`Fewer` folds
// them), as every shelf. No count and no badge.
import { useState } from "react";
import { useAllCodingJobs } from "../../../api/coding-jobs";
import { SectionLabel } from "../../../components/page";
import { useColumns } from "../../../lib/use-columns";
import { useNavigator } from "../../../store/nav";
import { type Project, projectsOf, siteFileIds } from "./sites";
import { SITE_WORDS } from "./site-words";
import { SiteTile } from "./SiteTile";

/** Make's own grid: 200 px columns that fill the page. */
const GRID = "m-0 grid list-none grid-cols-[repeat(auto-fill,minmax(200px,1fr))] gap-4 p-0";

/** The ids of the files the shelf draws on its sites, or `null` while the shelf is not drawn. */
export function useSiteFiles(): ReadonlySet<string> | null {
  const jobs = useAllCodingJobs();
  const projects = jobs ? projectsOf(jobs) : [];
  return projects.length > 0 ? siteFileIds(projects) : null;
}

export function SitesShelf({ now }: { now: number }) {
  const jobs = useAllCodingJobs();
  const navigator = useNavigator();
  const [grid, columns] = useColumns();
  const [all, setAll] = useState(false);
  const projects = jobs ? projectsOf(jobs) : [];
  if (projects.length === 0) return null;
  const more = projects.length > columns;
  const shown = all ? projects : projects.slice(0, columns);
  const open = (project: Project) => navigator.remember({ site: project.name });
  return (
    <section
      data-sites-shelf=""
      data-shelf="sites"
      aria-label={SITE_WORDS.shelf}
      className="flex flex-col gap-3"
    >
      <div className="flex items-baseline gap-3">
        <SectionLabel as="h2">{SITE_WORDS.shelf}</SectionLabel>
        {more && (
          <button
            type="button"
            onClick={() => setAll(!all)}
            className="ml-auto text-meta text-ink-3 transition-colors hover:text-ink"
          >
            {all ? SITE_WORDS.fewer : SITE_WORDS.all(projects.length)}
          </button>
        )}
      </div>
      <ul ref={grid} className={GRID}>
        {shown.map((project) => (
          <SiteTile key={project.name} project={project} now={now} onOpen={open} />
        ))}
      </ul>
    </section>
  );
}
