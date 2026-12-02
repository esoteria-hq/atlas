// One project on Make's `Sites and apps` (FIX-SPEC-CODING-1 C1-R5 as amended): Make's 4:3 cell, one
// button with no key on it, shown as itself. It leads with the newest picture any of its jobs saved
// (read only near view, as the job card reads its pictures); else, in a paper inset, the newest
// finished job's own summary in the engine's words; else the `browser` glyph at 28 px. While that
// summary is not yet read, the cover's room is left in the tile's own paper: the glyph says "nothing
// yet", an answer it does not have (C4-1b).
// Its foot, at rest on every tile, two lines: its name alone, and under it its state when there is
// one to say (the line keeps its room when there is none): `Ready for your yes` in the first ink,
// `Atlas couldn't finish this.`, or the working orb with `Atlas is on it.` (the orb's one place on the
// tile, C1-R8), those two in the third. No pause mark: a site is never a stop.
// Raised (hover or focus): when it last changed, which its accessible description says too.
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

/** The newest finished job's summary, read once near view: `null` at once with no job, `undefined`
 * while the read is not yet answered (before the tile is near too), and `null` when it is empty or
 * the read fails. */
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

/** What the tile's foot says, at rest. */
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
  // The one state that waits for him is medium, in the first ink; every other state stays in the
  // third (Fable, C2 line 2). No colour, no dot, no badge.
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

/** The words a raised tile shows, and its description says: its name and when it last changed. */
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
          {/* Its foot, two lines (Fable, 8.5 round): its name on its own line at the full width of
              the tile, cut with an ellipsis, and under it the state, small and grey. A tile with
              nothing to say keeps the second line's room, so every foot is level. */}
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
      {/* Reserved room: the tile's height never changes as it is raised. */}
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

/** A tile with no picture: its summary in an inset, else the `browser` glyph at 28 px; while the
 * summary is unread (`undefined`), the cover's room with nothing in it. Its name is at its foot. */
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

/** The picture a job saved, filling what is left of the cell edge to edge, anchored at its top, its
 * overflow cut at the foot (Fable, C2 line 1: a page is known by its top; Make's own pieces keep their
 * fit). Read only once near view; a picture that cannot be read gives way to the cover, never an
 * empty cell. */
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

/** A site with nothing yet to show (FIX-SPEC-VISUAL V-R28, RULINGS-AREAS M-8): the `browser` glyph
 * from the app's own icon set, at 28 px in ink, the set's largest size. A mark has a size, not a
 * share (V-R26); its box is the glyph's own, so the verifier finds the tile is never at zero. */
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
