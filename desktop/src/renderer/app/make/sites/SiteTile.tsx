// One project on Make's `Sites and apps`: Make's 4:3 cell, its newest picture or summary, and its
// foot.
import { useQuery } from "@tanstack/react-query";
import { type ReactNode, useRef, useState } from "react";
import type { CodingJobArtifact } from "../../../../contract/generated";
import { shownOf } from "../../../api/engine-reads";
import { useEngine } from "../../../api/engine-context";
import { Icon } from "../../../components/icon";
import { Orb } from "../../../components/orb/Orb";
import { ROVING_ROW } from "../../../components/use-roving-list";
import { useNearView } from "../../../lib/use-near-view";
import { agoOf } from "../../../lib/time";
import { cn } from "../../../lib/utils";
import { useLocalSource } from "../../files/MediaPreview";
import { AT_REST, CELL, COVER_AT_REST } from "../PieceTile";
import { finishedOf, footOf, newestOf, pictureOf, type Project } from "./sites";
import { SITE_WORDS } from "./site-words";

/**
 * The newest finished job's summary: `undefined` while unread, `null` with none or a failed read.
 */
export function useSummary(jobId: string | null, near: boolean): string | null | undefined {
  const engine = useEngine();
  const read = useQuery({
    queryKey: ["coding-job-work", jobId],
    enabled: near && jobId !== null,
    queryFn: () => engine.request("coding_job.work", { job_id: jobId ?? "" }),
    retry: false,
    staleTime: Infinity,
  });
  if (jobId === null) return null;
  if (read.isPending) return undefined;
  const summary = read.data?.summary?.trim();
  return summary ? summary : null;
}

export function SiteFoot({ project }: { project: Project }): ReactNode {
  const foot = footOf(project);
  if (foot === "working")
    return (
      <span
        data-site-foot="working"
        className="flex min-w-0 items-center gap-1.5 text-faint text-ink-3"
      >
        <Orb size={18} state="working" />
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

export const changedWords = (project: Project, now: number): string => {
  const newest = newestOf(project);
  return newest ? agoOf(newest.started_at * 1000, new Date(now)) : "";
};

export function SiteTile({
  project,
  now,
  onOpen,
}: {
  project: Project;
  now: number;
  onOpen: (project: Project) => void;
}) {
  const [pointer, setPointer] = useState(false);
  const [focused, setFocused] = useState(false);
  const raised = pointer || focused;
  const box = useRef<HTMLSpanElement>(null);
  const near = useNearView(box);
  const picture = pictureOf(project);
  const finished = finishedOf(project);
  const summary = useSummary(picture ? null : (finished?.id ?? null), near);
  const changed = changedWords(project, now);
  const foot = footOf(project);
  const state =
    foot === "working"
      ? SITE_WORDS.onIt
      : foot === "ready"
        ? SITE_WORDS.ready
        : foot === "couldNot"
          ? SITE_WORDS.couldNot
          : null;
  return (
    <li className="flex min-w-0 flex-col gap-1" data-site-tile={project.name}>
      <button
        type="button"
        {...ROVING_ROW}
        data-site={project.name}
        aria-label={state ? `${project.name}, ${state}` : project.name}
        aria-description={changed}
        onClick={() => onOpen(project)}
        onPointerEnter={() => setPointer(true)}
        onPointerLeave={() => setPointer(false)}
        onFocus={() => setFocused(true)}
        onBlur={() => setFocused(false)}
        className="block w-full rounded-[10px] text-left outline-offset-2"
      >
        <span
          ref={box}
          data-tile-cell=""
          className={cn(
            CELL,
            "relative flex flex-col bg-paper-2",
            raised ? "raise" : picture ? AT_REST : COVER_AT_REST,
          )}
        >
          {picture ? (
            <SitePicture artifact={picture} near={near} fallback={cover(null)} />
          ) : (
            cover(summary)
          )}
          <span
            data-site-foot-row=""
            className="flex h-[46px] flex-none flex-col justify-center bg-paper-2 px-4"
          >
            <span
              data-site-name=""
              className="block h-[18px] min-w-0 truncate text-meta leading-[18px] font-medium text-ink"
            >
              {project.name}
            </span>
            <span data-site-state-line="" className="flex h-[18px] min-w-0 items-center">
              <SiteFoot project={project} />
            </span>
          </span>
        </span>
      </button>
      <p
        aria-hidden="true"
        data-tile-caption=""
        className="m-0 flex h-5 min-w-0 items-baseline gap-1.5 text-faint whitespace-nowrap"
      >
        {raised && <span className="min-w-0 truncate text-ink-3">{changed}</span>}
      </p>
    </li>
  );
}

function cover(summary: string | null | undefined): ReactNode {
  return (
    <span className="flex min-h-0 flex-1 flex-col px-4 pt-4">
      {summary === undefined ? (
        <span data-tile-waiting="" data-site-cover-waiting="" className="flex min-h-0 flex-1" />
      ) : summary ? (
        <span
          data-tile-visual=""
          data-site-summary=""
          className="mb-1 flex min-h-[72px] flex-1 overflow-hidden rounded-md bg-paper px-2.5 pt-2 text-label leading-[1.35] text-ink-2 shadow-(--shadow-line)"
        >
          {summary}
        </span>
      ) : (
        <span className="flex min-h-0 flex-1 items-start">
          <SiteGlyph />
        </span>
      )}
    </span>
  );
}

function SitePicture({
  artifact,
  near,
  fallback,
}: {
  artifact: CodingJobArtifact;
  near: boolean;
  fallback: ReactNode;
}) {
  if (!near) return <span className="flex min-h-0 flex-1 bg-paper-3" />;
  return <NearPicture artifact={artifact} fallback={fallback} />;
}

function NearPicture({ artifact, fallback }: { artifact: CodingJobArtifact; fallback: ReactNode }) {
  const { read, attach } = useLocalSource(
    artifact.file_id ?? "",
    shownOf(artifact.name)?.mediaType ?? "image/png",
  );
  if (read.isError) return fallback;
  return (
    <span data-site-picture-place="" className="flex min-h-0 flex-1 overflow-hidden bg-paper-3">
      <img
        ref={attach}
        alt=""
        data-tile-visual=""
        data-site-picture=""
        className="size-full object-cover object-top"
      />
    </span>
  );
}

export function SiteGlyph() {
  return (
    <span
      aria-hidden="true"
      data-tile-visual=""
      data-site-glyph=""
      className="flex size-7 flex-none text-ink"
    >
      <Icon name="browser" size="xl" />
    </span>
  );
}
