// The rail in Code mode (Rail.tsx draws it in place of Work's pages and chats): a new coding
// session, the Skills and Harnesses settings, and every chat's coding sessions grouped by their
// repository or folder, newest first, each with its live dot and its diff counts. Folded, the rows
// are icons and the sessions open from one menu beside the rail.
import { useStore } from "@nanostores/react";
import { useState } from "react";
import type { CodingJobCard } from "../../../contract/generated";
import { UNDER_WAY, useAllCodingJobs } from "../../api/coding-jobs";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "../../components/ui/dropdown-menu";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";
import { RailButton } from "../shell/RailRow";
import { RailIcon } from "../shell/RailIcon";

interface CodeProject {
  project: string;
  jobs: CodingJobCard[];
}

/** Jobs grouped by their project, each group and each group's jobs newest first. */
function codeProjects(cards: readonly CodingJobCard[]): CodeProject[] {
  const byProject = new Map<string, CodingJobCard[]>();
  for (const card of [...cards].sort((a, b) => b.started_at - a.started_at)) {
    const jobs = byProject.get(card.project);
    if (jobs) jobs.push(card);
    else byProject.set(card.project, [card]);
  }
  return [...byProject].map(([project, jobs]) => ({ project, jobs }));
}

type Tone = "live" | "done" | "failed" | "rest";

function toneOf(card: CodingJobCard): Tone {
  if (UNDER_WAY.has(card.state)) return "live";
  if (card.state === "done") return "done";
  if (card.state === "failed") return "failed";
  return "rest";
}

const TONE_SAID: Record<Tone, string | null> = {
  live: "working",
  done: "done",
  failed: "failed",
  rest: null,
};

const jobName = (card: CodingJobCard) => card.title.trim() || "Coding session";

function said(card: CodingJobCard): string {
  const state = TONE_SAID[toneOf(card)];
  const changes = card.changes
    ? `, ${card.changes.added} added, ${card.changes.removed} removed`
    : "";
  return `${jobName(card)}${state ? `, ${state}` : ""}${changes}`;
}

function StatusDot({ card }: { card: CodingJobCard }) {
  const tone = toneOf(card);
  return (
    <span
      aria-hidden="true"
      data-code-tone={tone}
      className={cn(
        "size-1.5 flex-none rounded-full",
        tone === "live" && "bg-ink ring-2 ring-ink/15",
        tone === "done" && "bg-done",
        tone === "failed" && "bg-deny",
        tone === "rest" && "bg-ink-4",
      )}
    />
  );
}

function DiffCounts({ card }: { card: CodingJobCard }) {
  if (!card.changes || (card.changes.added === 0 && card.changes.removed === 0)) return null;
  return (
    <span
      aria-hidden="true"
      data-code-diff=""
      className="flex-none font-mono text-[11px] leading-none tabular-nums"
    >
      <span className="text-done">+{card.changes.added}</span>{" "}
      <span className="text-deny">−{card.changes.removed}</span>
    </span>
  );
}

export function CodeRail({ folded }: { folded: boolean }) {
  const navigator = useNavigator();
  const nav = useStore(navigator.$nav);
  const cards = useAllCodingJobs();
  const projects = codeProjects(cards ?? []);
  const openId = nav.section === "code" ? nav.id : null;
  const onSettings = (tab: string) => nav.section === "settings" && nav.tab === tab;
  const actions = (
    <div role="group" aria-label="Code" className="flex flex-none flex-col gap-0.5">
      <RailButton
        label="New coding session"
        here={nav.section === "code" && !nav.id}
        folded={folded}
        onClick={() => navigator.go("code")}
      >
        <RailIcon name="plus" />
      </RailButton>
      <RailButton
        label="Skills"
        here={onSettings("skills")}
        folded={folded}
        onClick={() => navigator.go("settings", { tab: "skills" })}
      >
        <RailIcon name="book" />
      </RailButton>
      <RailButton
        label="Harnesses"
        here={onSettings("coding")}
        folded={folded}
        onClick={() => navigator.go("settings", { tab: "coding" })}
      >
        <RailIcon name="term" />
      </RailButton>
    </div>
  );
  if (folded)
    return (
      <div data-code-rail="folded" className="flex flex-none flex-col gap-0.5">
        {actions}
        <FoldedSessions
          projects={projects}
          openId={openId}
          onOpen={(id) => navigator.go("code", { id })}
        />
      </div>
    );
  return (
    <div data-code-rail="" className="flex min-h-0 flex-1 flex-col">
      {actions}
      <div className="flex flex-none items-center pt-4 pb-1.5 pl-2.5">
        <div id="code-rail-sessions" className="label">
          Sessions
        </div>
      </div>
      {projects.length === 0 ? (
        <p className="m-0 px-2.5 py-1 text-meta text-ink-3">No coding sessions yet</p>
      ) : (
        <div
          role="group"
          aria-labelledby="code-rail-sessions"
          className="-mx-2.5 flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto px-2.5 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
        >
          {projects.map(({ project, jobs }) => (
            <div key={project} role="group" aria-label={project} className="flex flex-col gap-px">
              <div
                aria-hidden="true"
                title={project}
                className="flex h-6 items-center gap-1.5 px-2.5 text-faint text-ink-3"
              >
                <RailIcon name="folder" size="xs" />
                <span className="min-w-0 truncate font-medium">{project}</span>
              </div>
              {jobs.map((card) => (
                <button
                  key={card.id}
                  data-raw="tab"
                  type="button"
                  aria-label={said(card)}
                  aria-current={card.id === openId ? "page" : undefined}
                  title={jobName(card)}
                  onClick={() => navigator.go("code", { id: card.id })}
                  className={cn(
                    "flex h-[30px] w-full min-w-0 items-center gap-2 rounded-lg px-2.5 text-left text-meta text-ink-2 hover:bg-paper-3 hover:text-ink",
                    "focus-visible:bg-paper-3 focus-visible:text-ink focus-visible:shadow-[inset_0_0_0_1px_var(--color-hair)] focus-visible:outline-none",
                    card.id === openId &&
                      "bg-paper-2 text-ink shadow-[inset_0_0_0_1px_var(--color-hair-2)] hover:bg-paper-2",
                  )}
                >
                  <StatusDot card={card} />
                  <span className="min-w-0 flex-1 truncate">{jobName(card)}</span>
                  <DiffCounts card={card} />
                </button>
              ))}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function FoldedSessions({
  projects,
  openId,
  onOpen,
}: {
  projects: readonly CodeProject[];
  openId: string | null;
  onOpen: (id: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const live = projects.some(({ jobs }) => jobs.some((card) => UNDER_WAY.has(card.state)));
  return (
    <div className="flex flex-none flex-col pt-2 [@media(max-height:674px)]:pt-1.5">
      <DropdownMenu open={open} onOpenChange={setOpen}>
        <DropdownMenuTrigger asChild>
          <button
            data-raw="tab"
            type="button"
            aria-label={live ? "Coding sessions, one working" : "Coding sessions"}
            title="Coding sessions"
            data-rail-here={openId ? "" : undefined}
            onKeyDown={(event) => {
              if (event.key !== "ArrowRight") return;
              event.preventDefault();
              setOpen(true);
            }}
            className={cn(
              "flex h-[31px] w-full items-center justify-center rounded-[10px] text-ink-2 transition-colors duration-150 [@media(max-height:760px)]:h-[29px] [@media(max-height:674px)]:h-7!",
              "hover:bg-ink/[0.045] hover:text-ink",
              openId && "bg-paper-2 text-ink shadow-(--shadow-sheet) hover:bg-paper-2",
            )}
          >
            <span className="relative inline-flex">
              <RailIcon name="eng" />
              {live && (
                <span
                  aria-hidden="true"
                  className="absolute -top-0.5 -right-0.5 size-1.5 rounded-full bg-ink-2 ring-2 ring-paper"
                />
              )}
            </span>
          </button>
        </DropdownMenuTrigger>
        <DropdownMenuContent
          look="rail"
          side="right"
          align="start"
          aria-label="Coding sessions"
          className="max-h-[min(480px,calc(100vh-24px))] w-[260px] overflow-y-auto"
        >
          {projects.length === 0 && (
            <p className="m-0 px-2 py-1.5 text-meta text-ink-3">No coding sessions yet</p>
          )}
          {projects.map(({ project, jobs }) => [
            <p
              key={`${project}-label`}
              className="m-0 truncate px-2 pt-2 pb-1 text-faint font-medium text-ink-3"
            >
              {project}
            </p>,
            ...jobs.map((card) => (
              <DropdownMenuItem
                key={card.id}
                aria-current={card.id === openId ? "page" : undefined}
                aria-label={said(card)}
                onSelect={() => onOpen(card.id)}
                className="min-w-0"
              >
                <StatusDot card={card} />
                <span className="min-w-0 flex-1 truncate">{jobName(card)}</span>
                <DiffCounts card={card} />
              </DropdownMenuItem>
            )),
          ])}
        </DropdownMenuContent>
      </DropdownMenu>
    </div>
  );
}
