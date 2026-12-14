// Compact segmented version switcher (v1, v2, v3) and Changes toggle for Docs and Canvases.
import { ROVING_ROW, useRovingList } from "../../components/use-roving-list";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";

export interface VersionItem {
  readonly version: number;
  readonly updated_at: number;
}

export function VersionHistoryBar({
  versions,
  currentVersion,
  showingDiff,
  compareFrom,
  onSelectVersion,
  onToggleDiff,
  onChangeCompareFrom,
}: {
  versions: readonly VersionItem[];
  currentVersion: number;
  showingDiff: boolean;
  compareFrom: number;
  onSelectVersion: (version: number) => void;
  onToggleDiff: () => void;
  onChangeCompareFrom: (version: number) => void;
}) {
  const { ref, onKeyDown, onFocus } = useRovingList<HTMLDivElement>({ columns: true });
  if (versions.length <= 1) return null;
  const ordered = [...versions].sort((a, b) => a.version - b.version);
  const compareChoices = ordered.filter((entry) => entry.version !== currentVersion);
  return (
    <div className="flex flex-wrap items-center gap-2">
      <div
        ref={ref}
        role="group"
        aria-label="Versions"
        onKeyDown={onKeyDown}
        onFocus={onFocus}
        className="inline-flex items-center gap-0.5 rounded-full bg-paper-3 p-[2px]"
      >
        {ordered.map((entry) => {
          const active = entry.version === currentVersion;
          return (
            <button
              key={entry.version}
              type="button"
              data-raw="chip"
              {...ROVING_ROW}
              aria-label={`Version ${entry.version}`}
              aria-pressed={active}
              onClick={() => onSelectVersion(entry.version)}
              className={cn(
                "inline-flex h-6 items-center justify-center rounded-full px-2.5 text-label font-medium tabular-nums transition-colors duration-150 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink",
                active
                  ? "bg-paper-2 text-ink shadow-(--shadow-sheet)"
                  : "text-ink-3 hover:text-ink",
              )}
            >
              v{entry.version}
            </button>
          );
        })}
      </div>
      <Button
        type="button"
        variant="quiet"
        size="sm"
        aria-pressed={showingDiff}
        onClick={onToggleDiff}
      >
        Changes
      </Button>
      {showingDiff && ordered.length > 2 && compareChoices.length > 0 && (
        <select
          aria-label="Compare from version"
          value={compareFrom}
          onChange={(event) => {
            const parsed = Number(event.target.value);
            if (Number.isInteger(parsed)) onChangeCompareFrom(parsed);
          }}
          className="h-7 rounded-inset border border-hair-2 bg-paper-2 px-2 text-label text-ink tabular-nums outline-none focus-visible:border-ink"
        >
          {compareChoices.map((entry) => (
            <option key={entry.version} value={entry.version}>
              From v{entry.version}
            </option>
          ))}
        </select>
      )}
    </div>
  );
}
