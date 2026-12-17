// The whisper-quiet line under the Code composer: the computer the job runs on, its repo and
// workspace (picked here on the landing), its branch in a session, and the harness that runs it.
import { useQuery } from "@tanstack/react-query";
import { Popover } from "radix-ui";
import { useState } from "react";
import type { CodingHarnessItem, CodingJobCard } from "../../../contract/generated";
import { AlreadyDone } from "../../api";
import { codingHarnessesQuery } from "../../api/coding-harnesses";
import { codingProjectsQuery, useCodingDirectActions } from "../../api/coding-jobs";
import { useEngine } from "../../api/engine-context";
import { Icon } from "../../components/icon";
import { toast } from "../../components/toast";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
} from "../../components/ui/dropdown-menu";
import { attempt } from "../../lib/attempt";
import { cn } from "../../lib/utils";
import type { CodingComposerConfig, CodingTarget } from "./coding-config";

const STRIP = "flex min-w-0 items-center gap-2.5 px-3 pt-1.5 text-faint text-ink-3";
const QUIET_KEY =
  "inline-flex min-w-0 items-center gap-1 rounded-[6px] px-1 py-0.5 text-faint text-ink-3 outline-none transition-colors hover:text-ink focus-visible:text-ink disabled:text-ink-4";

/** The landing's line: the computer, the repo and workspace to start in, the harness to run. */
export function CodeLandingFooter({
  config,
  onChange,
  disabled = false,
}: {
  config: CodingComposerConfig;
  onChange: (next: CodingComposerConfig) => void;
  disabled?: boolean | undefined;
}) {
  const engine = useEngine();
  const projects = useQuery(codingProjectsQuery(engine)).data;
  const harnessesRead = useQuery(codingHarnessesQuery(engine)).data;
  const harnesses = harnessesRead?.harnesses ?? [];
  const activeId = config.agent ?? harnessesRead?.default_agent ?? harnesses[0]?.id ?? "pi";
  const active = harnesses.find((each) => each.id === activeId) ?? null;
  return (
    <div role="group" aria-label="Session details" className={STRIP}>
      <span className="flex-none">{projects?.computer_connected ? "This computer" : "Cloud"}</span>
      <RepoPicker config={config} onChange={onChange} disabled={disabled} />
      <span className="flex-1" />
      <HarnessSwitcher
        label={active?.name ?? "Pi"}
        harnesses={harnesses}
        value={activeId}
        disabled={disabled}
        onPick={(agent) => onChange({ ...config, agent })}
      />
    </div>
  );
}

/** A session's line: where it runs, its repo and branch, and the harness, which hands it off. */
export function CodeSessionFooter({
  card,
  onHandedOff,
}: {
  card: CodingJobCard;
  onHandedOff: (card: CodingJobCard) => void;
}) {
  const engine = useEngine();
  const { handoff } = useCodingDirectActions();
  const harnesses = useQuery(codingHarnessesQuery(engine)).data?.harnesses ?? [];
  const [busy, setBusy] = useState(false);
  const current = harnesses.find((each) => each.id === card.agent || each.name === card.agent);

  const handOffTo = async (agent: string) => {
    const harness = harnesses.find((each) => each.id === agent);
    if (!harness || harness.id === current?.id || busy) return;
    setBusy(true);
    const res = await attempt(handoff({ job_id: card.id, target_agent: agent }));
    setBusy(false);
    if (!res.ok) {
      toast(res.error instanceof Error ? res.error.message : "Atlas couldn't hand off that job.");
      return;
    }
    if (res.value instanceof AlreadyDone) return;
    toast(`Handed off to ${harness.name}.`);
    onHandedOff(res.value.card);
  };

  return (
    <div role="group" aria-label="Session details" className={STRIP}>
      <span className="flex-none">{card.where === "mac" ? "This computer" : "Cloud"}</span>
      <span className="inline-flex min-w-0 items-center gap-1" title={card.project}>
        <Icon name="folder" size="xs" className="flex-none" />
        <span className="truncate">{card.project}</span>
      </span>
      {card.branch && (
        <span className="max-w-[200px] truncate font-mono" title={card.branch}>
          {card.branch}
        </span>
      )}
      <span className="flex-1" />
      <HarnessSwitcher
        label={card.agent}
        harnesses={harnesses}
        value={current?.id ?? card.agent}
        disabled={busy}
        onPick={(agent) => void handOffTo(agent)}
      />
    </div>
  );
}

function HarnessSwitcher({
  label,
  harnesses,
  value,
  disabled,
  onPick,
}: {
  label: string;
  harnesses: readonly CodingHarnessItem[];
  value: string;
  disabled: boolean;
  onPick: (agent: string) => void;
}) {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild disabled={disabled}>
        <button
          data-raw="row"
          type="button"
          aria-label={`Coding harness: ${label}`}
          title="Coding harness"
          className={cn(QUIET_KEY, "flex-none")}
        >
          <span className="max-w-[160px] truncate">{label}</span>
          <Icon name="down" size="xs" />
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent side="top" align="end" className="w-[220px]">
        <DropdownMenuRadioGroup value={value} onValueChange={onPick}>
          {harnesses.map((harness) => (
            <DropdownMenuRadioItem key={harness.id} value={harness.id}>
              <span className="truncate">{harness.name}</span>
            </DropdownMenuRadioItem>
          ))}
        </DropdownMenuRadioGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

function RepoPicker({
  config,
  onChange,
  disabled,
}: {
  config: CodingComposerConfig;
  onChange: (next: CodingComposerConfig) => void;
  disabled: boolean;
}) {
  const engine = useEngine();
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState("");
  const read = useQuery({ ...codingProjectsQuery(engine), enabled: open });
  const query = search.trim().toLowerCase();
  const projects = (read.data?.projects ?? []).filter(
    (item) =>
      !query ||
      item.name.toLowerCase().includes(query) ||
      item.path.toLowerCase().includes(query) ||
      (item.repo ?? "").toLowerCase().includes(query),
  );
  const repositories = (read.data?.repositories ?? []).filter(
    (repo) => !query || repo.toLowerCase().includes(query),
  );
  const target = config.target;
  const workspace = config.workspaceMode === "worktree" ? "Worktree" : "Direct";

  const pick = (next: CodingTarget) => {
    setOpen(false);
    setSearch("");
    onChange({ ...config, target: next });
  };

  return (
    <Popover.Root open={open} onOpenChange={setOpen}>
      <Popover.Trigger asChild disabled={disabled}>
        <button
          data-raw="row"
          type="button"
          aria-label={target ? `Repository: ${target.name} · ${workspace}` : "Pick a repo"}
          title={target?.kind === "folder" ? target.path : "Repository and workspace"}
          className={QUIET_KEY}
        >
          <Icon name="folder" size="xs" className="flex-none" />
          <span className="truncate">
            {target ? `${target.name} · ${workspace}` : "Pick a repo"}
          </span>
        </button>
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content
          side="top"
          align="start"
          sideOffset={6}
          aria-label="Repository and workspace"
          className="z-61 flex w-[min(360px,calc(100vw-2rem))] flex-col gap-1.5 rounded-inset bg-paper p-2 shadow-pop"
        >
          <div className="flex items-center gap-2 rounded-inset border border-hair-2 bg-paper-2 px-2.5 py-1.5">
            <Icon name="search" size="xs" className="text-ink-3" />
            <input
              type="text"
              aria-label="Search projects or repositories"
              placeholder="Search projects or repos…"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              className="min-w-0 flex-1 bg-transparent text-meta text-ink outline-none placeholder:text-ink-3"
            />
          </div>
          <div className="flex max-h-[240px] flex-col gap-0.5 overflow-y-auto">
            {read.isLoading && <p className="m-0 px-2 py-2 text-faint text-ink-3">Loading…</p>}
            {projects.length > 0 && (
              <span className="px-2 pt-1 pb-0.5 text-faint font-medium text-ink-3">
                Local folders
              </span>
            )}
            {projects.map((project) => (
              <button
                key={project.path}
                data-raw="row"
                type="button"
                onClick={() =>
                  pick({
                    kind: "folder",
                    path: project.path,
                    name: project.name,
                    branch: project.branch,
                    repo: project.repo,
                  })
                }
                className="flex w-full items-center gap-2 rounded-inset px-2 py-1.5 text-left text-meta text-ink transition-colors hover:bg-paper-3"
              >
                <Icon name="folder" size="xs" className="flex-none text-ink-3" />
                <span className="flex min-w-0 flex-1 flex-col">
                  <span className="truncate font-medium">{project.name}</span>
                  <span className="truncate font-mono text-faint text-ink-3">{project.path}</span>
                </span>
                {project.branch && (
                  <span className="max-w-[96px] flex-none truncate font-mono text-faint text-ink-3">
                    {project.branch}
                  </span>
                )}
              </button>
            ))}
            {repositories.length > 0 && (
              <span className="px-2 pt-1.5 pb-0.5 text-faint font-medium text-ink-3">
                GitHub repositories
              </span>
            )}
            {repositories.map((repo) => (
              <button
                key={repo}
                data-raw="row"
                type="button"
                onClick={() => pick({ kind: "repo", repo, name: repo })}
                className="flex w-full items-center gap-2 rounded-inset px-2 py-1.5 text-left text-meta text-ink transition-colors hover:bg-paper-3"
              >
                <Icon name="eng" size="xs" className="flex-none text-ink-3" />
                <span className="min-w-0 flex-1 truncate font-medium">{repo}</span>
              </button>
            ))}
            {!read.isLoading && projects.length === 0 && repositories.length === 0 && query && (
              <p className="m-0 px-2 py-2 text-faint text-ink-3">
                No projects match "{search.trim()}".
              </p>
            )}
            <button
              data-raw="row"
              type="button"
              onClick={() => pick({ kind: "new_repo", name: "New project" })}
              className="mt-0.5 flex w-full items-center gap-2 rounded-inset border-t border-hair-2 px-2 py-1.5 text-left text-meta font-medium text-ink-2 transition-colors hover:bg-paper-3 hover:text-ink"
            >
              <Icon name="plus" size="xs" className="flex-none text-ink-3" />
              <span>New project</span>
            </button>
          </div>
          <div className="flex items-center justify-between gap-2 border-t border-hair-2 px-1 pt-1.5">
            <span className="text-faint text-ink-3">Workspace</span>
            <div
              role="radiogroup"
              aria-label="Workspace"
              className="grid grid-cols-2 gap-0.5 rounded-[6px] bg-paper-2 p-0.5"
            >
              {(["worktree", "direct"] as const).map((each) => {
                const chosen = config.workspaceMode === each;
                return (
                  <button
                    key={each}
                    type="button"
                    role="radio"
                    aria-checked={chosen}
                    title={
                      each === "worktree"
                        ? "Work in an isolated git worktree"
                        : "Edit the folder directly"
                    }
                    onClick={() => onChange({ ...config, workspaceMode: each })}
                    className="h-6 rounded-[6px] border border-transparent px-2 text-faint text-ink-2 outline-none hover:text-ink focus-visible:text-ink aria-checked:border-hair-2 aria-checked:bg-paper aria-checked:font-medium aria-checked:text-ink"
                  >
                    {each === "worktree" ? "Worktree" : "Direct"}
                  </button>
                );
              })}
            </div>
          </div>
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}
