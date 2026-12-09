// An opened piece's versions: inline segmented switcher (v1, v2, v3) beside the title.
import type { ArtifactView } from "../../../contract/generated";
import { ROVING_ROW, useRovingList } from "../../components/use-roving-list";
import { cn } from "../../lib/utils";
import { MAKE_WORDS } from "./make-words";

export function Versions({
  versions,
  selected,
  onSelect,
  changing,
}: {
  versions: readonly ArtifactView[];
  selected: string;
  onSelect: (id: string) => void;
  changing: boolean;
}) {
  const { ref, onKeyDown, onFocus } = useRovingList<HTMLDivElement>({ columns: true });
  // versions arrive newest-first; display v1..vN left-to-right so progression reads naturally.
  const ordered = [...versions].reverse();
  return (
    <section aria-label={MAKE_WORDS.versions} className="inline-flex flex-none items-center">
      <div
        ref={ref}
        onKeyDown={onKeyDown}
        onFocus={onFocus}
        className="inline-flex items-center gap-0.5 rounded-full bg-paper-3 p-[2px]"
      >
        {ordered.map((version, i) => {
          const number = i + 1;
          const on = version.id === selected;
          return (
            <button
              key={version.id}
              type="button"
              data-raw="chip"
              {...ROVING_ROW}
              aria-label={`Version ${number}, ${version.name}`}
              aria-pressed={on}
              onClick={() => onSelect(version.id)}
              className={cn(
                "inline-flex h-6 items-center justify-center rounded-full px-2.5 text-label font-medium tabular-nums transition-colors duration-150 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink",
                on ? "bg-paper-2 text-ink shadow-(--shadow-sheet)" : "text-ink-3 hover:text-ink",
              )}
            >
              v{number}
            </button>
          );
        })}
        {changing && (
          <span
            data-version-making=""
            aria-label={MAKE_WORDS.changing}
            className="inline-flex h-6 w-8 animate-skeleton rounded-full bg-paper-2 motion-reduce:animate-none"
          />
        )}
      </div>
    </section>
  );
}
