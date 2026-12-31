// The site view: one app, opened in Make's place as a piece is. Its window stands first on the
// lane, as large as the lane is tall, then its changes: what waits on the user, what is under way,
// what is done. A change opens over the page.
import { type ReactNode, useState } from "react";
import type { CodingJobCard } from "../../../../contract/generated";
import { UNDER_WAY, useAllCodingJobs } from "../../../api/coding-jobs";
import { useRepZone } from "../../../api/settings";
import { Icon, type IconName } from "../../../components/icon";
import { Modal } from "../../../components/modal";
import { ROVING_ROW, useRovingList } from "../../../components/use-roving-list";
import { Walk, WalkGroup } from "../../../components/walk";
import { WorkingDots } from "../../../components/working-dots";
import type { Light } from "../../../lib/lights";
import { agoIn } from "../../../lib/shelf-days";
import { useEscapeKey } from "../../../lib/use-escape-key";
import { useNow } from "../../../lib/use-now";
import { cn } from "../../../lib/utils";
import { CodingJobView } from "../../cards/CodingJobView";
import { lasted } from "../../session";
import { SiteWindow } from "../shelf";
import {
  filesWords,
  finishedOf,
  footOf,
  newestOf,
  type Project,
  projectsOf,
  stateWords,
} from "./sites";
import { SITE_WORDS } from "./site-words";
import { useSummary } from "./use-summary";
import "./site-view.css";

/** How long a job has gone on, once that is a minute. */
const workedFor = (ms: number) => (ms < 60_000 ? null : lasted(ms / 1000));

export function useSite(site: string | null): Project | null {
  const jobs = useAllCodingJobs();
  if (!site || !jobs) return null;
  return projectsOf(jobs).find((project) => project.name === site) ?? null;
}

const STATE_SAID = {
  working: SITE_WORDS.onIt,
  ready: SITE_WORDS.ready,
  couldNot: SITE_WORDS.couldNot,
} as const;

/** Under its name: how the work on it stands, and when it last changed. */
export function SiteLine({ project }: { project: Project }) {
  const now = useNow(30_000);
  const zone = useRepZone();
  const foot = footOf(project);
  const newest = newestOf(project);
  return (
    <span data-site-view-line="">
      {foot && (
        <>
          <span
            data-site-view-state={foot}
            className={cn(foot === "ready" && "font-medium text-ink")}
          >
            {STATE_SAID[foot]}
          </span>{" "}
        </>
      )}
      {newest && `Last changed ${agoIn(newest.started_at * 1000, now, zone)}`}
    </span>
  );
}

type Stage = "yours" | "going" | "past";

const STAGES: readonly { stage: Stage; name: string }[] = [
  { stage: "yours", name: SITE_WORDS.ready },
  { stage: "going", name: SITE_WORDS.underWay },
  { stage: "past", name: SITE_WORDS.changes },
];

function stageOf(job: CodingJobCard): Stage {
  if (UNDER_WAY.has(job.state)) return "going";
  return stateWords(job) === SITE_WORDS.ready ? "yours" : "past";
}

export function SiteView({ site, onClose }: { site: string; onClose: () => void }): ReactNode {
  const project = useSite(site);
  const now = useNow(30_000);
  const zone = useRepZone();
  const [opened, setOpened] = useState<string | null>(null);
  const { ref, onKeyDown, onFocus } = useRovingList<HTMLDivElement>({ columns: true });
  const summary = useSummary(project ? (finishedOf(project)?.id ?? null) : null, true);
  useEscapeKey(onClose);
  if (!project) return null;
  const job = project.jobs.find((one) => one.id === opened);
  const stages = STAGES.map((one) => ({
    ...one,
    jobs: project.jobs.filter((each) => stageOf(each) === one.stage),
  })).filter((one) => one.jobs.length > 0);
  return (
    <>
      <Walk label={project.name}>
        <div
          ref={ref}
          onKeyDown={onKeyDown}
          onFocus={onFocus}
          data-site-view={project.name}
          className="contents"
        >
          <WalkGroup name={SITE_WORDS.now}>
            <figure className="site-now">
              <SiteWindow project={project} />
              {summary && (
                <figcaption data-site-view-summary="" className="line-clamp-2 text-meta text-ink-2">
                  {summary}
                </figcaption>
              )}
            </figure>
          </WalkGroup>
          {stages.map(({ stage, name, jobs }) => (
            <WalkGroup key={stage} name={name} className="walk-rows">
              {jobs.map((each) => (
                <Change
                  key={each.id}
                  job={each}
                  stage={stage}
                  now={now}
                  zone={zone}
                  onOpen={() => setOpened(each.id)}
                />
              ))}
            </WalkGroup>
          ))}
        </div>
      </Walk>
      {job && (
        <Modal
          title={job.title}
          size="lg"
          sub={<span className="text-meta text-ink-3">{saidOf(job, now, zone).join(" · ")}</span>}
          onClose={() => setOpened(null)}
        >
          <div data-change-work="" className="-mx-5 -mb-5">
            <CodingJobView jobId={job.id} plain />
          </div>
        </Modal>
      )}
    </>
  );
}

/** How a change stands, what it touched and when, in as many words as there are facts. */
function saidOf(job: CodingJobCard, now: number, zone: string | undefined): string[] {
  const worked = UNDER_WAY.has(job.state) ? workedFor(now - job.started_at * 1000) : null;
  return [
    stateWords(job),
    worked,
    filesWords(job),
    worked === null ? agoIn(job.started_at * 1000, now, zone) : null,
  ].filter((one) => one !== null);
}

const INK: Readonly<Record<Stage, { light: Light; icon: IconName }>> = {
  yours: { light: "amber", icon: "flag" },
  going: { light: "dusk", icon: "branch" },
  past: { light: "lake", icon: "check" },
};

function Change({
  job,
  stage,
  now,
  zone,
  onOpen,
}: {
  job: CodingJobCard;
  stage: Stage;
  now: number;
  zone: string | undefined;
  onOpen: () => void;
}) {
  const failed = job.state === "failed" || job.state === "stopped";
  const { light, icon } =
    failed && stage === "past" ? { ...INK.past, icon: "x" as const } : INK[stage];
  const [state, ...rest] = saidOf(job, now, zone);
  return (
    <button
      type="button"
      data-raw="tile"
      {...ROVING_ROW}
      data-change={job.id}
      data-walk-item={light}
      aria-haspopup="dialog"
      aria-label={job.title}
      aria-description={[state, ...rest].filter(Boolean).join(" · ")}
      onClick={onOpen}
      data-light={light}
      className="leaf site-change relative flex w-[236px] min-w-0 flex-col rounded-paper-2 p-4 text-left"
    >
      <span data-light={light} className="kind-ink relative flex flex-1 text-ink-2">
        <Icon name={icon} solid />
      </span>
      <b className="relative line-clamp-3 text-body leading-5 font-medium [overflow-wrap:anywhere] text-ink">
        {job.title}
      </b>
      <span className="relative mt-1.5 flex min-w-0 items-center gap-1.5 text-meta text-ink-3">
        {stage === "going" && (
          <span data-change-working="" className="flex-none">
            <WorkingDots />
          </span>
        )}
        <span className={cn("truncate", job.state === "failed" && "text-ink")}>
          {/* The group already says what waits and what is under way. */}
          {(stage === "past" ? [state, ...rest] : rest).filter(Boolean).join(" · ")}
        </span>
      </span>
    </button>
  );
}
