// An opened piece's versions (FIX-SPEC-R6 S13; REDESIGN-R6 5.4): 64 px tiles, newest first, each
// numbered at its corner (the oldest is 1) in 11 px grey; ↑ and ↓ walk them and the one selected
// shows large at the left. While a change is made, a skeleton tile leads the column.
import type { ArtifactView } from "../../../contract/generated";
import { useSources } from "../../api/sources";
import { Icon } from "../../components/icon";
import { SectionLabel } from "../../components/page";
import { useRovingList, ROVING_ROW } from "../../components/use-roving-list";
import { cn } from "../../lib/utils";
import { usePicture } from "../files/PictureViewer";
import { viewedPicture } from "../files/viewed-pictures";
import { KIND_MARK, type PieceKind } from "./kinds";
import { MAKE_WORDS } from "./make-words";

export function Versions({
  versions,
  kind,
  selected,
  onSelect,
  changing,
}: {
  /** Newest first. */
  versions: readonly ArtifactView[];
  kind: PieceKind;
  selected: string;
  onSelect: (id: string) => void;
  /** A change asked of the piece is being made: its tile leads, raised. */
  changing: boolean;
}) {
  const { ref, onKeyDown, onFocus } = useRovingList<HTMLUListElement>();
  return (
    <section aria-label={MAKE_WORDS.versions} className="flex flex-col gap-3">
      <SectionLabel as="h2" count={versions.length}>
        {MAKE_WORDS.versions}
      </SectionLabel>
      <ul
        ref={ref}
        onKeyDown={onKeyDown}
        onFocus={onFocus}
        className="m-0 flex list-none flex-col gap-2 p-0"
      >
        {changing && (
          <li data-version-making="" className="size-16 rounded-[10px] raise">
            <span className="block size-full animate-skeleton rounded-[10px] bg-paper-3 motion-reduce:animate-none" />
          </li>
        )}
        {versions.map((version, i) => {
          const number = versions.length - i;
          const on = version.id === selected;
          return (
            <li key={version.id}>
              <button
                type="button"
                data-raw="tile"
                {...ROVING_ROW}
                aria-label={`Version ${number}, ${version.name}`}
                aria-pressed={on}
                // Moving to a version shows it, as the arrows walk them.
                onFocus={() => onSelect(version.id)}
                onClick={() => onSelect(version.id)}
                className={cn(
                  "relative block size-16 overflow-hidden rounded-[10px] outline-offset-2",
                  on ? "raise" : "shadow-(--shadow-line)",
                )}
              >
                <VersionFace version={version} kind={kind} />
                <span
                  aria-hidden="true"
                  className="absolute right-1 bottom-0.5 text-label text-ink-3 tabular-nums"
                >
                  {number}
                </span>
              </button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

function VersionFace({ version, kind }: { version: ArtifactView; kind: PieceKind }) {
  const sources = useSources();
  const { attach, bytes } = usePicture(
    kind === "picture"
      ? viewedPicture(sources, {
          id: version.id,
          name: version.name,
          mediaType: version.media_type,
        })
      : null,
  );
  if (kind === "picture" && bytes)
    return <img ref={attach} alt="" className="size-full bg-paper-3 object-contain" />;
  return (
    <span className="flex size-full items-center justify-center bg-paper-2">
      <Icon name={KIND_MARK[kind]} size="xs" className="size-3.5 text-ink-3" />
    </span>
  );
}
