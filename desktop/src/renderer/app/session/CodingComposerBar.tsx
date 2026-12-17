// Adaptive coding composer bar: quiet "Attach repo" button in normal chats; compact project,
// harness, mode, and /Skills pills when a repository or folder is attached.
import { DismissableLayer } from "@radix-ui/react-dismissable-layer";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { codingHarnessesQuery } from "../../api/coding-harnesses";
import { codingProjectsQuery } from "../../api/coding-jobs";
import { useEngine } from "../../api/engine-context";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
} from "../../components/ui/dropdown-menu";
import { cn } from "../../lib/utils";

export type CodingTarget =
  | {
      kind: "folder";
      path: string;
      name: string;
      branch?: string | null | undefined;
      repo?: string | null | undefined;
    }
  | { kind: "repo"; repo: string; name: string }
  | { kind: "new_repo"; name: string };

type CodingMode = "plan" | "build" | "auto";
type CodingWorkspaceMode = "worktree" | "direct";

export interface CodingComposerConfig {
  target: CodingTarget | null;
  agent: string | null;
  mode: CodingMode;
  workspaceMode: CodingWorkspaceMode;
}

export const INITIAL_CODING_CONFIG: CodingComposerConfig = {
  target: null,
  agent: null,
  mode: "build",
  workspaceMode: "worktree",
};

const MODE_OPTIONS: readonly { value: CodingMode; label: string }[] = [
  { value: "plan", label: "Plan" },
  { value: "build", label: "Build" },
  { value: "auto", label: "Auto" },
];

export function CodingComposerBar({
  config,
  disabled,
  onChange,
  onTriggerSkills,
}: {
  config: CodingComposerConfig;
  disabled: boolean;
  onChange: (next: CodingComposerConfig) => void;
  onTriggerSkills: () => void;
}) {
  const engine = useEngine();
  const [pickerOpen, setPickerOpen] = useState(false);
  const [search, setSearch] = useState("");

  const projectsRead = useQuery({
    ...codingProjectsQuery(engine),
    enabled: pickerOpen,
  });
  const harnessesRead = useQuery({
    ...codingHarnessesQuery(engine),
    enabled: config.target !== null,
  });

  const query = search.trim().toLowerCase();
  const projects = (projectsRead.data?.projects ?? []).filter(
    (item) =>
      !query ||
      item.name.toLowerCase().includes(query) ||
      item.path.toLowerCase().includes(query) ||
      (item.repo ?? "").toLowerCase().includes(query),
  );
  const repositories = (projectsRead.data?.repositories ?? []).filter(
    (repo) => !query || repo.toLowerCase().includes(query),
  );

  const selectTarget = (target: CodingTarget) => {
    setPickerOpen(false);
    setSearch("");
    onChange({ ...config, target });
  };

  const harnesses = harnessesRead.data?.harnesses ?? [];
  const activeAgentId =
    config.agent ?? harnessesRead.data?.default_agent ?? harnesses[0]?.id ?? "pi";
  const activeHarness = harnesses.find((item) => item.id === activeAgentId) ?? harnesses[0] ?? null;

  return (
    <div className="relative flex flex-wrap items-center gap-1.5 border-t border-hair-2 px-3 py-1.5">
      {pickerOpen && (
        <DismissableLayer
          asChild
          onEscapeKeyDown={(event) => {
            if (event.isComposing || event.repeat) return;
            event.preventDefault();
            setPickerOpen(false);
          }}
          onPointerDownOutside={() => setPickerOpen(false)}
        >
          <div
            role="region"
            aria-label="Attach repository"
            className="absolute bottom-full left-2 z-40 mb-2 flex w-[min(360px,calc(100vw-2rem))] flex-col gap-1.5 rounded-[14px] border border-hair bg-paper-2 p-2 shadow-(--shadow-pop)"
          >
            <div className="flex items-center gap-2 rounded-inset border border-hair-2 bg-paper px-2.5 py-1.5">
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
              {projectsRead.isLoading && (
                <p className="m-0 px-2 py-2 text-faint text-ink-3">Loading projects…</p>
              )}
              {projects.length > 0 && (
                <>
                  <span className="px-2 pt-1 pb-0.5 text-faint font-medium text-ink-3">
                    Local folders
                  </span>
                  {projects.map((project) => (
                    <button
                      key={project.path}
                      data-raw="row"
                      type="button"
                      onClick={() =>
                        selectTarget({
                          kind: "folder",
                          path: project.path,
                          name: project.name,
                          branch: project.branch,
                          repo: project.repo,
                        })
                      }
                      className="flex w-full items-center gap-2 rounded-inset px-2 py-1.5 text-left text-meta text-ink transition-colors hover:bg-paper"
                    >
                      <Icon name="folder" size="xs" className="flex-none text-ink-3" />
                      <span className="flex min-w-0 flex-1 flex-col">
                        <span className="truncate font-medium text-ink">{project.name}</span>
                        <span className="truncate font-mono text-faint text-ink-3">
                          {project.path}
                        </span>
                      </span>
                      {project.branch && (
                        <span className="max-w-[96px] flex-none truncate rounded-full border border-hair-2 bg-paper px-2 py-0.5 font-mono text-faint text-ink-3">
                          {project.branch}
                        </span>
                      )}
                    </button>
                  ))}
                </>
              )}
              {repositories.length > 0 && (
                <>
                  <span className="px-2 pt-1.5 pb-0.5 text-faint font-medium text-ink-3">
                    GitHub repositories
                  </span>
                  {repositories.map((repo) => (
                    <button
                      key={repo}
                      data-raw="row"
                      type="button"
                      onClick={() => selectTarget({ kind: "repo", repo, name: repo })}
                      className="flex w-full items-center gap-2 rounded-inset px-2 py-1.5 text-left text-meta text-ink transition-colors hover:bg-paper"
                    >
                      <Icon name="eng" size="xs" className="flex-none text-ink-3" />
                      <span className="min-w-0 flex-1 truncate font-medium text-ink">{repo}</span>
                    </button>
                  ))}
                </>
              )}
              {!projectsRead.isLoading &&
                projects.length === 0 &&
                repositories.length === 0 &&
                query && (
                  <p className="m-0 px-2 py-2 text-faint text-ink-3">
                    No projects match "{search.trim()}".
                  </p>
                )}
              <div className="mt-0.5 border-t border-hair-2 pt-1">
                <button
                  data-raw="row"
                  type="button"
                  onClick={() => selectTarget({ kind: "new_repo", name: "New project" })}
                  className="flex w-full items-center gap-2 rounded-inset px-2 py-1.5 text-left text-meta font-medium text-ink-2 transition-colors hover:bg-paper hover:text-ink"
                >
                  <Icon name="plus" size="xs" className="flex-none text-ink-3" />
                  <span>New project</span>
                </button>
              </div>
            </div>
          </div>
        </DismissableLayer>
      )}

      {config.target === null ? (
        <Button
          type="button"
          variant="ghost"
          size="sm"
          disabled={disabled}
          aria-expanded={pickerOpen}
          onClick={() => setPickerOpen((was) => !was)}
        >
          <Icon name="eng" size="xs" />
          Attach repo
        </Button>
      ) : (
        <>
          <span
            data-coding-target=""
            className="inline-flex max-w-[260px] items-center gap-1.5 rounded-full border border-hair bg-paper py-0.5 pr-1 pl-2.5 text-faint font-medium text-ink"
          >
            <Icon
              name={config.target.kind === "folder" ? "folder" : "eng"}
              size="xs"
              className="flex-none text-ink-3"
            />
            <button
              type="button"
              disabled={disabled}
              onClick={() => setPickerOpen((was) => !was)}
              title="Change attached repository"
              className="min-w-0 truncate text-left text-faint font-medium text-ink hover:underline"
            >
              {config.target.name}
            </button>
            {config.target.kind === "folder" && (
              <button
                data-raw="chip"
                type="button"
                disabled={disabled}
                aria-label="Toggle workspace mode"
                title={
                  config.workspaceMode === "worktree"
                    ? "Running in an isolated git worktree. Click to edit directly."
                    : "Editing the folder directly. Click to use an isolated worktree."
                }
                onClick={() =>
                  onChange({
                    ...config,
                    workspaceMode: config.workspaceMode === "worktree" ? "direct" : "worktree",
                  })
                }
                className="flex-none rounded-full border border-hair-2 bg-paper-2 px-1.5 py-0 text-label font-medium text-ink-2 transition-colors hover:border-hair hover:text-ink"
              >
                {config.workspaceMode === "worktree" ? "Worktree" : "Direct"}
              </button>
            )}
            <Button
              type="button"
              variant="faint"
              size="icon-xs"
              aria-label="Detach repo"
              disabled={disabled}
              onClick={() => onChange({ ...config, target: null })}
            >
              <Icon name="x" size="xs" />
            </Button>
          </span>

          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button
                type="button"
                variant="quiet"
                size="sm"
                disabled={disabled}
                aria-label="Coding harness"
              >
                <Icon name="term" size="xs" />
                <span className="max-w-[140px] truncate">{activeHarness?.name ?? "Pi"}</span>
                <Icon name="down" size="xs" />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="start" className="w-[220px]">
              <DropdownMenuRadioGroup
                value={activeAgentId}
                onValueChange={(nextAgent) => onChange({ ...config, agent: nextAgent })}
              >
                {harnesses.map((harness) => (
                  <DropdownMenuRadioItem key={harness.id} value={harness.id}>
                    <span className="truncate">{harness.name}</span>
                  </DropdownMenuRadioItem>
                ))}
              </DropdownMenuRadioGroup>
            </DropdownMenuContent>
          </DropdownMenu>

          <div
            role="radiogroup"
            aria-label="Coding mode"
            className="inline-flex items-center gap-0.5 rounded-full border border-hair bg-paper p-0.5"
          >
            {MODE_OPTIONS.map((option) => {
              const active = config.mode === option.value;
              return (
                <button
                  key={option.value}
                  type="button"
                  role="radio"
                  aria-checked={active}
                  disabled={disabled}
                  onClick={() => onChange({ ...config, mode: option.value })}
                  className={cn(
                    "rounded-full px-2 py-0.5 text-faint font-medium transition-colors",
                    active
                      ? "bg-paper-2 text-ink shadow-(--shadow-sheet)"
                      : "text-ink-3 hover:text-ink",
                  )}
                >
                  {option.label}
                </button>
              );
            })}
          </div>

          <Button
            type="button"
            variant="ghost"
            size="sm"
            disabled={disabled}
            onMouseDown={(event) => event.preventDefault()}
            onClick={onTriggerSkills}
          >
            / Skills
          </Button>
        </>
      )}
    </div>
  );
}
