// Rich read-only GitHub PR card for standalone pull request URLs in chat messages.
import { useQuery } from "@tanstack/react-query";
import { use } from "react";
import type { GitHubPrPreview, GitHubPrState } from "../../../contract/generated";
import { EngineContext } from "../../api/engine-context";
import { Icon } from "../../components/icon";
import { cn } from "../../lib/utils";
import type { PrUrlTarget } from "./pr-links";

const STALE_MS = 5 * 60_000;

const STATE_LABEL: Record<GitHubPrState, string> = {
  open: "Open",
  draft: "Draft",
  merged: "Merged",
  closed: "Closed",
};

function statePillClass(state: GitHubPrState): string {
  if (state === "merged") return "bg-ink text-paper-2";
  if (state === "open") return "bg-paper-3 text-ink shadow-[inset_0_0_0_1px_var(--color-hair)]";
  return "bg-paper text-ink-3 shadow-[inset_0_0_0_1px_var(--color-hair)]";
}

function usePrPreview(target: PrUrlTarget): GitHubPrPreview | null {
  const engine = use(EngineContext);
  const { data } = useQuery({
    queryKey: ["github-pr-preview", target.owner, target.repo, target.number] as const,
    queryFn: async (): Promise<GitHubPrPreview | null> => {
      if (!engine) return null;
      const result = await engine.request("github.pr_preview", {
        owner: target.owner,
        repo: target.repo,
        number: target.number,
      });
      return result.pr ?? null;
    },
    enabled: engine !== null,
    staleTime: STALE_MS,
    retry: false,
  });
  return data ?? null;
}

export function PrLinkCard({
  target,
  className,
}: {
  target: PrUrlTarget;
  className?: string | undefined;
}) {
  const pr = usePrPreview(target);
  const repoLabel = `${target.owner}/${target.repo} #${target.number}`;
  const href = pr?.url || target.url;

  return (
    <a
      href={href}
      target="_blank"
      rel="noreferrer"
      data-raw="tile"
      data-pr-link-card=""
      className={cn(
        "group/pr flex min-w-0 flex-col gap-1.5 rounded-paper bg-paper-2 px-3.5 py-2.5 text-left no-underline shadow-line transition-shadow duration-150 hover:shadow-edge",
        className,
      )}
    >
      {pr ? (
        <>
          <div className="flex min-w-0 flex-wrap items-center gap-1.5">
            <span
              data-pr-state={pr.state}
              className={cn(
                "rounded-[6px] px-2 py-0.5 text-faint font-medium",
                statePillClass(pr.state),
              )}
            >
              {STATE_LABEL[pr.state]}
            </span>
            <span className="truncate font-mono text-faint text-ink-3">{repoLabel}</span>
            <Icon
              name="out"
              size="xs"
              className="ml-auto flex-none text-ink-3 transition-colors group-hover/pr:text-ink"
            />
          </div>
          <span className="text-body font-medium text-ink">{pr.title}</span>
          <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-faint text-ink-3">
            {pr.author && <span className="text-ink-2">@{pr.author}</span>}
            {pr.head_branch && pr.base_branch && (
              <span className="truncate font-mono">
                {pr.head_branch} -&gt; {pr.base_branch}
              </span>
            )}
            <span className="inline-flex items-center gap-1.5 font-mono tabular-nums">
              <span className="text-ink-2">+{pr.additions}</span>
              <span className="text-ink-3">-{pr.deletions}</span>
            </span>
          </div>
        </>
      ) : (
        <div className="flex min-w-0 items-center gap-2">
          <div className="flex min-w-0 flex-1 flex-col gap-0.5">
            <span className="truncate font-mono text-body font-medium text-ink">{repoLabel}</span>
            <span className="text-faint text-ink-3">GitHub pull request</span>
          </div>
          <Icon
            name="out"
            size="xs"
            className="flex-none text-ink-3 transition-colors group-hover/pr:text-ink"
          />
        </div>
      )}
    </a>
  );
}
