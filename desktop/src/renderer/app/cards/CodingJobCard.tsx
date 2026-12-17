// The coding job card, under the words of the latest
// message of Atlas's that lists the job (SendToUser `coding_jobs`), never in their place. One job:
// "{coding agent} · Coding job" and its state in the pill (`CardHead`, `CardStatePill`), its title,
// where it runs, then its Repository or "New project", its branch when it reads as words, "+N −N ·
// N files" and its pull request's state, the screenshots and recordings it saved as tiles that open
// full size and its other files as chips with their size; then Stop while it works (sent once per
// press, `engine.once`), Open (its own work beside the chat, `CodingJobView`) and View PR. No code
// and no diff. Several jobs in one message are one card of compact rows: each row's state, title
// (which opens its work), its pull request or branch, and Stop while it works ("Stopping…",
// "Couldn't stop"). It asks nothing, so it carries no Grow, Save or Answer tag; it follows the job
// live (`coding_job.card`, `api/coding-jobs.ts`).
import { useEffect, useRef, useState } from "react";
import type {
  CodingJobArtifact,
  CodingJobCard,
  CodingJobComputer,
  CodingJobPlace,
  CodingJobPullRequestState,
  CodingJobState,
} from "../../../contract/generated";
import { AlreadyDone } from "../../api";
import { UNDER_WAY, useCodingJobCards, useKeepCodingJob } from "../../api/coding-jobs";
import { shownOf } from "../../api/engine-reads";
import { useEngine } from "../../api/engine-context";
import { useFilesApi } from "../../api/published-files";
import {
  CARD_KIND,
  CardFoot,
  CardFrame,
  CardHead,
  CardHeading,
  CardProblem,
  type CardState,
  CardStatePill,
  CardSub,
} from "../../components/card-frame";
import { Icon } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button, buttonVariants } from "../../components/ui/button";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";
import { codingJobItem, fileItem } from "../../store/side-pane";
import { sizeOf } from "../files/file-words";
import { useLocalSource } from "../files/MediaPreview";
import { PictureViewer } from "../files/PictureViewer";
import { viewedPicture } from "../files/viewed-pictures";
import { CARD, Tile } from "../session/FileCards";
import { MacFileCard } from "../session/MacFileCards";
import { usePaneToggle } from "../side-pane/pane-toggle";
import { useCardRequest } from "./use-card-request";

export const PILL: Record<CodingJobState, CardState> = {
  waiting: { word: "Waiting", tone: "working" },
  starting: { word: "Starting", tone: "working" },
  working: { word: "Working", tone: "working" },
  done: { word: "Done", tone: "success" },
  failed: { word: "Failed", tone: "failure" },
  stopped: { word: "Stopped", tone: "quiet" },
  unknown: { word: "Outcome unknown", tone: "quiet" },
};

const WAITING = "Waiting for another coding job to finish. It starts on its own.";

/** Where the job runs: the cloud computer, or the user's own computer by its platform's word (a
 * Mac when the engine names none). */
const whereSaid = (card: CodingJobCard) =>
  card.where === "cloud_computer" ? "On the cloud computer" : `On your ${card.computer ?? "Mac"}`;

const PULL_REQUEST: Record<CodingJobPullRequestState, { word: string; ink: string }> = {
  draft: { word: "Draft", ink: "text-ink-3" },
  open: { word: "Open", ink: "text-done" },
  merged: { word: "Merged", ink: "text-ink" },
  closed: { word: "Closed", ink: "text-ink" },
};

export function CodingJobCards({ sessionId, ids }: { sessionId: string | null; ids: string[] }) {
  const { cards, loaded, readAgain } = useCodingJobCards(sessionId);
  const shown = ids.flatMap((id) => cards.find((card) => card.id === id) ?? []);
  const missing = ids.filter((id) => !cards.some((card) => card.id === id)).join(" ");
  const readFor = useRef(new Set<string>());
  useEffect(() => {
    if (!loaded || !missing || readFor.current.has(missing)) return;
    readFor.current.add(missing);
    readAgain();
  }, [loaded, missing, readAgain]);
  const [only, ...more] = shown;
  if (!only) return null;
  return more.length === 0 ? <CodingJobCardInChat card={only} /> : <CodingJobGroup cards={shown} />;
}

const CONFIG_ERROR = /not installed|isn't installed|api key|sign[- ]?in|not configured/i;

export function CodingJobCardInChat({ card }: { card: CodingJobCard }) {
  const { open, toggle } = usePaneToggle(codingJobItem(card));
  const stop = useStop(card);
  const retry = useRetry(card);
  const navigator = useNavigator();
  const engine = useEngine();
  const underWay = UNDER_WAY.has(card.state);
  const pr = card.pull_request;
  const openFolder = async () => {
    try {
      const res = await engine.request("coding_job.open_folder", { job_id: card.id });
      if (!res.opened) toast("Atlas couldn't open that job's folder.");
    } catch (error) {
      toast(error instanceof Error ? error.message : "Atlas couldn't open that job's folder.");
    }
  };
  const showSettings = card.state === "failed" && !!card.error && CONFIG_ERROR.test(card.error);
  return (
    <CardFrame label={card.title} compact>
      <CardHead
        icon="eng"
        source={card.agent}
        kind={CARD_KIND.codingJob}
        tag={
          <span role="status" className="flex">
            <CardStatePill state={PILL[card.state]} />
          </span>
        }
      />
      <div className="flex flex-col gap-1">
        <CardHeading>{card.title}</CardHeading>
        <div className="flex flex-wrap items-center gap-x-1.5 gap-y-0.5 text-meta text-ink-3 tabular-nums">
          <span>{whereSaid(card)}</span>
          <Sep />
          <span className="min-w-0 truncate text-ink-2">{card.project}</span>
          {card.branch && (
            <>
              <Sep />
              <span className="max-w-[14rem] truncate font-mono text-faint text-ink-2">
                {card.branch}
              </span>
            </>
          )}
          {card.changes && card.changes.files > 0 && (
            <>
              <Sep />
              <Changes changes={card.changes} />
            </>
          )}
          {pr && (
            <>
              <Sep />
              <span className={cn("font-medium", PULL_REQUEST[pr.state].ink)}>
                PR · {PULL_REQUEST[pr.state].word}
              </span>
            </>
          )}
        </div>
        {card.state === "waiting" && <CardSub>{WAITING}</CardSub>}
      </div>
      {(card.artifacts ?? []).length > 0 && (
        <Artifacts artifacts={card.artifacts ?? []} where={card.where} computer={card.computer} />
      )}
      {card.state === "failed" && card.error && <CardProblem>{card.error}</CardProblem>}
      {stop.problem && <CardProblem>{stop.problem}</CardProblem>}
      {retry.problem && <CardProblem>{retry.problem}</CardProblem>}
      <CardFoot
        menu={
          card.where === "mac" ? (
            <Button variant="ghost" size="sm" onClick={() => void openFolder()}>
              Open folder
            </Button>
          ) : undefined
        }
      >
        {underWay && (
          <Button variant="quiet" size="sm" disabled={stop.busy} onClick={() => void stop.press()}>
            {stop.busy ? "Stopping…" : "Stop"}
          </Button>
        )}
        {card.state === "failed" && (
          <Button
            variant="quiet"
            size="sm"
            disabled={retry.busy}
            onClick={() => void retry.press()}
          >
            {retry.busy ? "Retrying…" : "Retry"}
          </Button>
        )}
        {showSettings && (
          <Button
            variant="quiet"
            size="sm"
            onClick={() => navigator.go("settings", { tab: "coding" })}
          >
            Coding settings
          </Button>
        )}
        <Button variant="quiet" size="sm" aria-pressed={open} onClick={toggle}>
          {open ? "Hide" : "Open"}
        </Button>
        <Button variant="quiet" size="sm" onClick={() => navigator.go("code", { id: card.id })}>
          Open in Code
        </Button>
        {pr && (
          <a
            href={pr.url}
            target="_blank"
            rel="noreferrer"
            title="Open the pull request"
            className={buttonVariants({ variant: "primary", size: "sm" })}
          >
            View PR
          </a>
        )}
      </CardFoot>
    </CardFrame>
  );
}

function CodingJobGroup({ cards }: { cards: CodingJobCard[] }) {
  const label = `${cards.length} coding jobs` as const;
  return (
    <CardFrame label={label} compact>
      <CardHead icon="eng" kind={label} />
      <ul className="m-0 flex list-none flex-col divide-y divide-hair-2 p-0">
        {cards.map((card) => (
          <CodingJobRow key={card.id} card={card} />
        ))}
      </ul>
    </CardFrame>
  );
}

function CodingJobRow({ card }: { card: CodingJobCard }) {
  const { toggle } = usePaneToggle(codingJobItem(card));
  const navigator = useNavigator();
  const stop = useStop(card);
  const pr = card.pull_request;
  return (
    <li
      role="group"
      aria-label={card.title}
      aria-busy={stop.busy || undefined}
      className="flex min-w-0 items-center gap-2.5 py-2 first:pt-0 last:pb-0"
    >
      <div className="flex min-w-0 flex-1 flex-col gap-0.5">
        <button
          type="button"
          onClick={toggle}
          title={`Open ${card.title}`}
          className="min-w-0 truncate text-left text-body font-medium text-ink hover:underline"
        >
          {card.title}
        </button>
        {pr ? (
          <a
            href={pr.url}
            target="_blank"
            rel="noreferrer"
            aria-label="Open the pull request"
            title={`Pull request · ${PULL_REQUEST[pr.state].word}`}
            className={cn(
              "flex w-fit items-center gap-1 text-faint font-medium underline decoration-hair underline-offset-[3px]",
              PULL_REQUEST[pr.state].ink,
            )}
          >
            PR · {PULL_REQUEST[pr.state].word}
            <Icon name="out" size="xs" />
          </a>
        ) : (
          card.branch && (
            <span title={card.branch} className="truncate font-mono text-faint text-ink-3">
              {card.branch}
            </span>
          )
        )}
      </div>
      {stop.problem && (
        <span role="alert" title={stop.problem} className="flex-none text-faint text-warn">
          Couldn't stop
        </span>
      )}
      <span role="status" className="flex flex-none">
        <CardStatePill state={PILL[card.state]} />
      </span>
      <Button
        variant="ghost"
        size="sm"
        aria-label={`Open ${card.title} in Code`}
        onClick={() => navigator.go("code", { id: card.id })}
      >
        Code
      </Button>
      {UNDER_WAY.has(card.state) && (
        <Button
          variant="ghost"
          size="icon-sm"
          aria-label={stop.busy ? "Stopping…" : `Stop ${card.title}`}
          title={stop.busy ? "Stopping…" : `Stop ${card.title}`}
          disabled={stop.busy}
          onClick={() => void stop.press()}
        >
          <Icon name="stop" size="s" />
        </Button>
      )}
    </li>
  );
}

function useStop(card: CodingJobCard) {
  const engine = useEngine();
  const keep = useKeepCodingJob();
  const { busy, problem, request } = useCardRequest();
  const press = () =>
    request(async () => {
      const stood = await engine.once("coding_job.stop", { job_id: card.id });
      if (!(stood instanceof AlreadyDone)) keep(stood.card);
    }, "Atlas couldn't stop that coding job.");
  return { busy, problem, press };
}

function useRetry(card: CodingJobCard) {
  const engine = useEngine();
  const keep = useKeepCodingJob();
  const { busy, problem, request } = useCardRequest();
  const press = () =>
    request(async () => {
      const replied = await engine.once("coding_job.reply", {
        job_id: card.id,
        text: "Retry the failed step and finish the task.",
        mode: "steer",
      });
      if (!(replied instanceof AlreadyDone)) keep(replied.card);
    }, "Atlas couldn't retry that coding job.");
  return { busy, problem, press };
}

function Sep() {
  return (
    <span aria-hidden="true" className="text-ink-3/60">
      ·
    </span>
  );
}

function Changes({ changes }: { changes: NonNullable<CodingJobCard["changes"]> }) {
  const files = `${changes.files} ${changes.files === 1 ? "file" : "files"}`;
  return (
    <span className="tabular-nums">
      {changes.added > 0 && <span className="text-done">+{changes.added} </span>}
      {changes.removed > 0 && <span className="text-ink">−{changes.removed} </span>}
      <span className="text-ink-3">· {files}</span>
    </span>
  );
}

function Artifacts({
  artifacts,
  where,
  computer,
}: {
  artifacts: CodingJobArtifact[];
  where: CodingJobPlace;
  computer?: CodingJobComputer | null | undefined;
}) {
  const filesApi = useFilesApi();
  const [viewing, setViewing] = useState<number | null>(null);
  if (where === "mac")
    return (
      <div className="grid gap-2">
        {artifacts.map((each) => (
          <MacFileCard
            key={each.path}
            path={each.path}
            computer={computer ?? "Mac"}
            card={CARD}
            tile={(icon) => <Tile icon={icon} />}
          />
        ))}
      </div>
    );
  const pictures = artifacts.filter(
    (each): each is CodingJobArtifact & { file_id: string } =>
      each.kind === "image" && !!each.file_id,
  );
  const tiles = artifacts.filter((each) => each.kind !== "file" && each.file_id);
  const chips = artifacts.filter((each) => each.kind === "file" || !each.file_id);
  return (
    <div className="flex flex-col gap-2">
      {tiles.length > 0 && (
        <div role="group" aria-label="Screenshots and recordings" className="flex flex-wrap gap-2">
          {tiles.map((each) =>
            each.kind === "image" ? (
              <PictureTile
                key={each.path}
                artifact={each}
                onOpen={() => setViewing(pictures.findIndex((one) => one.path === each.path))}
              />
            ) : (
              <VideoTile key={each.path} artifact={each} />
            ),
          )}
        </div>
      )}
      {chips.map((each) => (
        <FileChip key={each.path} artifact={each} />
      ))}
      {viewing !== null && viewing >= 0 && (
        <PictureViewer
          pictures={pictures.map((each) =>
            viewedPicture(filesApi, { id: each.file_id, name: each.name }),
          )}
          at={viewing}
          onClose={() => setViewing(null)}
        />
      )}
    </div>
  );
}

const TILE =
  "relative grid size-24 flex-none place-items-center overflow-hidden rounded-[10px] bg-well text-ink-2 shadow-[inset_0_0_0_1px_var(--color-hair)]";

function PictureTile({ artifact, onOpen }: { artifact: CodingJobArtifact; onOpen: () => void }) {
  const { attach } = useLocalSource(
    artifact.file_id ?? "",
    shownOf(artifact.name)?.mediaType ?? "image/png",
  );
  return (
    <button
      data-raw="tile"
      type="button"
      aria-label={`View ${artifact.name}`}
      title={artifact.name}
      onClick={onOpen}
      className={TILE}
    >
      <img ref={attach} alt={artifact.name} className="size-full object-cover" />
    </button>
  );
}

function VideoTile({ artifact }: { artifact: CodingJobArtifact }) {
  const { open, toggle } = usePaneToggle(
    fileItem({ id: artifact.file_id ?? "", name: artifact.name }),
  );
  return (
    <button
      data-raw="tile"
      type="button"
      aria-label={`${open ? "Hide" : "Play"} ${artifact.name}`}
      title={artifact.name}
      onClick={toggle}
      className={TILE}
    >
      <Icon name="play" size="m" />
      <span className="absolute inset-x-1 bottom-1 truncate text-center text-faint text-ink-3">
        {artifact.name}
      </span>
    </button>
  );
}

function FileChip({ artifact }: { artifact: CodingJobArtifact }) {
  const said = [artifact.name, artifact.bytes > 0 && sizeOf(artifact.bytes)]
    .filter(Boolean)
    .join(" · ");
  if (!artifact.file_id)
    return (
      <span className="flex w-fit max-w-full items-center gap-1.5 rounded-full border border-hair-2 bg-paper px-2.5 py-1 text-faint text-ink-2">
        <Icon name="file" size="xs" />
        <span className="truncate">{said}</span>
        <span className="text-ink-3">· on the cloud computer</span>
      </span>
    );
  return <KeptFileChip artifact={artifact} said={said} />;
}

function KeptFileChip({ artifact, said }: { artifact: CodingJobArtifact; said: string }) {
  const { open, toggle } = usePaneToggle(
    fileItem({ id: artifact.file_id ?? "", name: artifact.name }),
  );
  return (
    <button
      data-raw="chip"
      type="button"
      aria-pressed={open}
      onClick={toggle}
      className="flex w-fit max-w-full items-center gap-1.5 rounded-full border border-hair-2 bg-paper px-2.5 py-1 text-faint text-ink-2 hover:border-hair hover:text-ink"
    >
      <Icon name="file" size="xs" />
      <span className="truncate">{said}</span>
    </button>
  );
}
