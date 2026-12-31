// Make's `Sites and apps`: one piece a project, along the same lane as what else Atlas made.
import { useAllCodingJobs } from "../../../api/coding-jobs";
import { WalkGroup } from "../../../components/walk";
import { useNavigator } from "../../../store/nav";
import { RATIOS, ShelfRows } from "../shelf";
import { footOf, type Project, projectsOf, siteFileIds } from "./sites";
import { SITE_WORDS } from "./site-words";
import { SiteTile } from "./SiteTile";

/** The ids of the files the shelf draws on its sites, or `null` while the shelf is not drawn. */
export function useSiteFiles(): ReadonlySet<string> | null {
  const jobs = useAllCodingJobs();
  const projects = jobs ? projectsOf(jobs) : [];
  return projects.length > 0 ? siteFileIds(projects) : null;
}

/** `live`: only the ones with something going on, for the page they are started from; the Library
 * holds them all. */
export function SitesShelf({
  now,
  rows = 2,
  live = false,
}: {
  now: number;
  rows?: number;
  live?: boolean;
}) {
  const jobs = useAllCodingJobs();
  const navigator = useNavigator();
  const every = jobs ? projectsOf(jobs) : [];
  const projects = live ? every.filter((project) => footOf(project) !== null) : every;
  if (projects.length === 0) return null;
  const open = (project: Project) => navigator.remember({ site: project.name });
  return (
    <WalkGroup name={SITE_WORDS.shelf} className="shelf-rows">
      <ShelfRows items={projects} rows={rows} ratioOf={() => RATIOS.window}>
        {(project) => <SiteTile key={project.name} project={project} now={now} onOpen={open} />}
      </ShelfRows>
    </WalkGroup>
  );
}
