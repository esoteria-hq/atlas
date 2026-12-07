// The site view: one project, opened in Make's place as a piece is, with its changes newest first.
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
  site: string;
  onClose: () => void;
}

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

const STATE_SAID = {
  working: SITE_WORDS.onIt,
  ready: SITE_WORDS.ready,
  couldNot: SITE_WORDS.couldNot,
} as const;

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

function SiteSummary({ project }: { project: Project }) {
  const summary = useSummary(finishedOf(project)?.id ?? null, true);
  if (!summary) return null;
  return (
    <p data-site-view-summary="" className="m-0 line-clamp-3 max-w-[760px] text-body text-ink-2">
      {summary}
    </p>
  );
}

const FACE =
  "flex aspect-[16/10] h-[min(240px,24vh)] max-w-full items-center justify-center overflow-hidden rounded-paper bg-paper-3 shadow-(--shadow-line)";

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

const NEEDS_HIM: ReadonlySet<string> = new Set([SITE_WORDS.ready, SITE_WORDS.couldNot]);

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
