// Bounded unified diff between two saved versions of a Doc or Canvas.
import type { VersionDiffLine, VersionDiffResult } from "../../../contract/generated";
import { Skeleton } from "../../components/page";
import { Button } from "../../components/ui/button";

function formatDiffLine(line: VersionDiffLine): { text: string; className: string } {
  switch (line.kind) {
    case "add":
      return { text: `+${line.text}`, className: "text-done" };
    case "remove":
      return { text: `-${line.text}`, className: "text-ink" };
    case "hunk":
      return { text: line.text, className: "text-ink-3" };
    case "context":
      return { text: ` ${line.text}`, className: "text-ink-2" };
    default: {
      const _exhaustive: never = line.kind;
      return { text: _exhaustive, className: "text-ink-2" };
    }
  }
}

export function VersionDiffView({
  fromVersion,
  toVersion,
  diff,
  isLoading,
  isError,
  onRetry,
  onBack,
}: {
  fromVersion: number;
  toVersion: number;
  diff: VersionDiffResult | null | undefined;
  isLoading: boolean;
  isError: boolean;
  onRetry: () => void;
  onBack: () => void;
}) {
  const from = diff?.from_version ?? fromVersion;
  const to = diff?.to_version ?? toVersion;
  return (
    <div className="flex min-h-0 flex-1 flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2 text-meta">
        <span className="font-medium text-ink tabular-nums">
          v{from} to v{to}
        </span>
        {diff && (
          <span className="inline-flex items-center gap-1.5 text-faint tabular-nums">
            {diff.added > 0 && <span className="text-done">+{diff.added}</span>}
            {diff.removed > 0 && <span className="text-ink">−{diff.removed}</span>}
          </span>
        )}
        <Button type="button" variant="quiet" size="sm" className="ml-auto" onClick={onBack}>
          Back to view
        </Button>
      </div>
      {isError ? (
        <div role="alert" className="flex flex-wrap items-center gap-2 text-meta text-ink-2">
          <span>
            Atlas couldn&apos;t load changes between v{from} and v{to}.
          </span>
          <Button type="button" variant="quiet" size="sm" onClick={onRetry}>
            Retry
          </Button>
        </div>
      ) : isLoading || diff === undefined ? (
        <Skeleton />
      ) : diff === null || diff.lines.length === 0 ? (
        <p className="m-0 text-meta text-ink-3">
          No differences between v{from} and v{to}.
        </p>
      ) : (
        <div className="flex flex-col gap-2">
          {diff.truncated && (
            <p className="m-0 text-faint text-ink-3">
              Diff output was shortened to keep this view fast.
            </p>
          )}
          <pre
            aria-label="Version changes"
            className="m-0 overflow-x-auto rounded-paper border border-hair bg-paper p-3 font-mono text-faint leading-relaxed"
          >
            {diff.lines.map((line, index) => {
              const formatted = formatDiffLine(line);
              return (
                <div key={index} className={formatted.className}>
                  {formatted.text || " "}
                </div>
              );
            })}
          </pre>
        </div>
      )}
    </div>
  );
}
