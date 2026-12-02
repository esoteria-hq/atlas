// The site view (FIX-SPEC-CODING-1 C1-R6 as amended): one project, opened in Make's place as a piece
// is (`navigator.remember({ site })`); Escape or the Close key at its top right returns to the
// gallery with focus on its tile. Make's box
// stays above it, its key the project's name and its grey words `Say what to change`; words said go
// to the newest job's chat (Make's page wires them). Below the box, one arrangement at every width:
// with a picture, the picture at the left and the name with its state to its right from 640 px of
// column, under it below that; with no picture, no cover at all, the `browser` glyph before the name
// on its line, the state under it, then the newest finished job's summary, as its tile shows it. The
// state under the name is words only: the orb is on the row of the job under way. Then `Changes`,
// one row a job, newest first: what was asked, `N files changed` when the job reports it, its state,
// and, only while a job is under way, the working orb, `Atlas is on it.` and how long it has worked.
// A row opens that job's own work under it: the job card's own view, without its head line and its
// commits. Nothing here names an agent, a host, an address or a git name, and no key accepts,
// publishes or undoes.
import { type ReactNode, useState } from "react";
import type { CodingJobCard } from "../../../../contract/generated";
import { UNDER_WAY, useAllCodingJobs } from "../../../api/coding-jobs";
import { shownOf } from "../../../api/engine-reads";
import { Orb } from "../../../components/orb/Orb";
import { SectionLabel } from "../../../components/page";
import { ROVING_ROW, useRovingList } from "../../../components/use-roving-list";
import { useEscapeKey } from "../../../lib/use-escape-key";
import { useNow } from "../../../lib/use-now";
import { cn } from "../../../lib/utils";
import { CodingJobView } from "../../cards/CodingJobView";
import { useLocalSource } from "../../files/MediaPreview";
import { CloseKey } from "../CloseKey";
import {
  filesWords,
  finishedOf,
  footOf,
  pictureOf,
  type Project,
  projectsOf,
  stateWords,
} from "./sites";
import { SITE_WORDS } from "./site-words";
import { SiteGlyph, useSummary } from "./SiteTile";

export interface SiteViewProps {
  /** The project the place holds (`navigator.remember({ site })`): its `project` string. */
  site: string;
  /** Back to the gallery, focus on the project's tile (Escape, the Close key). */
  onClose: () => void;
}

/** The project named `site`, from the jobs across chats; null while they cannot be read. */
export function useSite(site: string | null): Project | null {
  const jobs = useAllCodingJobs();
  if (!site || !jobs) return null;
  return projectsOf(jobs).find((project) => project.name === site) ?? null;
}

export function SiteView({ site, onClose }: SiteViewProps): ReactNode {
  const project = useSite(site);
  const now = useNow(30_000);
  const [opened, setOpened] = useState<string | null>(null);
  const { ref, onKeyDown, onFocus } = useRovingList<HTMLUListElement>({});
  // Escape returns to the gallery, as it does from an open piece.
  useEscapeKey(onClose);
  if (!project) return null;
  const picture = pictureOf(project);
  const name = (
    <h2 data-site-view-name="" className="m-0 min-w-0 text-page font-medium text-ink">
      {project.name}
    </h2>
  );
  const changes = (besidePicture: boolean) => (
    <section
      className={cn("flex flex-col gap-3", besidePicture && "@min-[640px]:col-span-2")}
      aria-label={SITE_WORDS.changes}
    >
      <SectionLabel as="h3">{SITE_WORDS.changes}</SectionLabel>
      {/* 760 px is the app's list measure: an area's rows and its Needs you cards on the Work page
          hold to it (`RowShelf`, `CARD_WIDTH`), so it stays (Fable, C2 line 6). */}
      <ul
        ref={ref}
        onKeyDown={onKeyDown}
        onFocus={onFocus}
        className="m-0 flex max-w-[760px] list-none flex-col p-0"
      >
        {project.jobs.map((job) => (
          <ChangeRow
            key={job.id}
            job={job}
            now={now}
            open={opened === job.id}
            onToggle={() => setOpened(opened === job.id ? null : job.id)}
          />
        ))}
      </ul>
    </section>
  );
  // No picture, no cover (Fable, C2 line 8): the glyph before the name on its line, then the state,
  // then the summary its tile shows (C3-2), then `Changes`.
  const withoutPicture = (
    <div className="flex flex-col gap-4">
      <div data-site-view-head="" className="flex min-w-0 flex-col gap-1 pe-9">
        <div data-site-view-name-line="" className="flex min-w-0 items-center gap-3">
          <SiteGlyph />
          {name}
        </div>
        <SiteState project={project} />
      </div>
      <SiteSummary project={project} />
      {changes(false)}
    </div>
  );
  return (
    <section
      data-site-view={project.name}
      aria-label={project.name}
      className="@container relative"
    >
      {/* At the view's top right, beside the name: the head keeps its width clear. */}
      <CloseKey onClose={onClose} className="absolute top-0 right-0" />
      {picture?.file_id ? (
        <WithPicture
          fileId={picture.file_id}
          name={picture.name}
          head={
            <div data-site-view-head="" className="flex min-w-0 flex-col gap-1 pe-9">
              {name}
              <SiteState project={project} />
            </div>
          }
          changes={changes(true)}
          unread={withoutPicture}
        />
      ) : (
        withoutPicture
      )}
    </section>
  );
}

/** The tile's words for each state its foot says. */
const STATE_SAID = {
  working: SITE_WORDS.onIt,
  ready: SITE_WORDS.ready,
  couldNot: SITE_WORDS.couldNot,
} as const;

/** The site's state under its name (Fable, C3-1): its tile's words, no orb (the orb is on the row of
 * the job under way), at the app's sub-line size; `Ready for your yes` medium in the first ink, the
 * other two in the third. A site with nothing to say draws no line. */
function SiteState({ project }: { project: Project }) {
  const foot = footOf(project);
  if (!foot) return null;
  return (
    <p
      data-site-view-state={foot}
      className={cn(
        "m-0 min-w-0 truncate text-meta",
        foot === "ready" ? "font-medium text-ink" : "text-ink-3",
      )}
    >
      {STATE_SAID[foot]}
    </p>
  );
}

/** With no picture, the newest finished job's summary its tile shows (Fable, C3-2): plain words held
 * to the rows' 760 px, cut at three lines; nothing when no job has finished or the read fails. */
function SiteSummary({ project }: { project: Project }) {
  const summary = useSummary(finishedOf(project)?.id ?? null, true);
  if (!summary) return null;
  return (
    <p data-site-view-summary="" className="m-0 line-clamp-3 max-w-[760px] text-body text-ink-2">
      {summary}
    </p>
  );
}

/** The picture's box: 240 px tall at most, and less on a short window, so the name and the first
 * changes stay on the first screen at 840x560. */
const FACE =
  "flex aspect-[16/10] h-[min(240px,24vh)] max-w-full items-center justify-center overflow-hidden rounded-paper bg-paper-3 shadow-(--shadow-line)";

/** The view with its picture. From 640 px of column, the name and its state sit at the right of the
 * picture, top-aligned, and `Changes` runs the full width under both; below 640 px, all three stack.
 * One arrangement at every window width (Fable, C2 line 7). A picture whose bytes cannot be read is
 * no picture: the view is drawn as a site with none (`unread`). */
function WithPicture({
  fileId,
  name,
  head,
  changes,
  unread,
}: {
  fileId: string;
  name: string;
  head: ReactNode;
  changes: ReactNode;
  unread: ReactNode;
}) {
  const { read, attach } = useLocalSource(fileId, shownOf(name)?.mediaType ?? "image/png");
  if (read.isError) return unread;
  return (
    <div className="grid items-start gap-4 @min-[640px]:grid-cols-[auto_minmax(0,1fr)] @min-[640px]:gap-x-6">
      <span data-site-view-picture="" className={FACE}>
        <img ref={attach} alt="" data-site-picture="" className="size-full object-contain" />
      </span>
      {head}
      {changes}
    </div>
  );
}

/** The two states that need him keep the first ink, `Ready for your yes` medium as well (Fable,
 * C3-3); the finished ones take the ink of `N files changed` (C2 line 5). */
const NEEDS_HIM: ReadonlySet<string> = new Set([SITE_WORDS.ready, SITE_WORDS.couldNot]);

/** One job: what was asked, its state, its files changed, and while under way the orb and how long
 * it has worked. Pressed, the job's own work opens under it. */
function ChangeRow({
  job,
  now,
  open,
  onToggle,
}: {
  job: CodingJobCard;
  now: number;
  open: boolean;
  onToggle: () => void;
}) {
  const working = UNDER_WAY.has(job.state);
  const state = stateWords(job);
  const files = filesWords(job);
  const worked = working ? SITE_WORDS.worked(now - job.started_at * 1000) : null;
  // Time worked follows the state after a middle dot (Fable's ruling 2).
  const stateSaid = state && worked ? `${state} · ${worked}` : state;
  const said = [stateSaid, files].filter(Boolean).join(", ");
  return (
    <li data-change={job.id} className="flex flex-col border-b border-hair-2 last:border-b-0">
      <button
        data-raw="row"
        type="button"
        {...ROVING_ROW}
        aria-expanded={open}
        aria-label={job.title}
        aria-description={said}
        onClick={onToggle}
        className={cn(
          "flex w-full items-center gap-3 rounded-[10px] px-2 py-3 text-left transition-colors",
          "[@media(hover:hover)]:hover:bg-paper/70",
        )}
      >
        <span className="min-w-0 flex-1 truncate text-row text-ink">{job.title}</span>
        {files && <span className="flex-none text-meta text-ink-3 tabular-nums">{files}</span>}
        {working ? (
          <span
            data-change-working=""
            className="flex flex-none items-center gap-2 text-meta text-ink-3"
          >
            <Orb size={24} state="working" />
            <span className="tabular-nums">{stateSaid}</span>
          </span>
        ) : (
          state && (
            <span
              data-change-state=""
              className={cn(
                "flex-none text-meta",
                NEEDS_HIM.has(state) ? "text-ink" : "text-ink-3",
                state === SITE_WORDS.ready && "font-medium",
              )}
            >
              {state}
            </span>
          )
        )}
      </button>
      {open && (
        <div
          data-change-work=""
          className="mb-3 overflow-hidden rounded-paper bg-paper-2 shadow-(--shadow-line)"
        >
          <CodingJobView jobId={job.id} plain />
        </div>
      )}
    </li>
  );
}
