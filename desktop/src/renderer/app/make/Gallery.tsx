// What Atlas made (FIX-SPEC-R6 S12; REDESIGN-R6 5.2): R24's one segmented control (All, Pictures,
// Decks, then More), Today and Earlier, and the grid: 200 px columns that fill the wide frame (3
// across at 1024, 4 at 1280, 5 at 1440), one roving grid across the shelves that ArrowDown from
// the box enters. Making tiles lead it. With more than 60 pieces, Earlier is by month and the one
// search field shows. When the engine says the space is nearly full, one line and Manage.
import { useEffect, useState } from "react";
import { Empty, ReadFailed, SectionLabel, SKELETON_AFTER_MS, Tabs } from "../../components/page";
import { SearchField } from "../../components/ui/search-field";
import { Button } from "../../components/ui/button";
import { useRovingList } from "../../components/use-roving-list";
import { after } from "../../lib/timers";
import type { MadeHere } from "./made-here";
import { MAKE_WORDS } from "./make-words";
import { MakingTile } from "./MakingTile";
import { PieceTile, TileCell } from "./PieceTile";
import { SitesShelf, useSiteFiles } from "./sites";
import {
  bySize,
  type Filter,
  filtered,
  filtersFor,
  MANY_PIECES,
  type Piece,
  searched,
  shelvesOf,
} from "./pieces";

const GRID = "m-0 grid list-none grid-cols-[repeat(auto-fill,minmax(200px,1fr))] gap-4 p-0";

export type GalleryRead = "loading" | "failed" | "ready";

export function Gallery({
  read,
  onRetry,
  pieces: allPieces,
  waiting,
  warning,
  now,
  onOpen,
  onEnded,
  onTryAgain,
}: {
  read: GalleryRead;
  onRetry: () => void;
  pieces: readonly Piece[];
  /** Makes with no file yet, newest first. */
  waiting: readonly MadeHere[];
  /** The engine says the file space is nearly full. */
  warning: boolean;
  now: number;
  onOpen: (piece: Piece) => void;
  onEnded: (id: string) => Promise<unknown>;
  onTryAgain: (made: MadeHere) => void;
}) {
  const [filter, setFilter] = useState<Filter>("all");
  const [find, setFind] = useState("");
  const [manage, setManage] = useState(false);
  // The makes that were waiting at the last draw: one that became a piece opens into its place.
  const waitingIds = waiting.map((made) => made.id).join(" ");
  const [lastWaiting, setLastWaiting] = useState(waitingIds);
  const [arrived, setArrived] = useState<ReadonlySet<string>>(new Set());
  if (lastWaiting !== waitingIds) {
    const now = new Set(waiting.map((made) => made.id));
    setArrived(new Set(lastWaiting.split(" ").filter((id) => id && !now.has(id))));
    setLastWaiting(waitingIds);
  }
  const { ref: gridRef, onKeyDown, onFocus } = useRovingList<HTMLDivElement>({ columns: true });
  // One thing once on the page (Fable's ruling 3): while `Sites and apps` is drawn, a file a job
  // saved is on its site and left out of Make's own shelves; matched by the file's id only.
  const siteFiles = useSiteFiles();
  const pieces = siteFiles
    ? allPieces.filter((piece) => !piece.versions.some((file) => siteFiles.has(file.id)))
    : allPieces;
  const many = pieces.length > MANY_PIECES;
  const offered = filtersFor(pieces);
  const shown = offered.some((one) => one.key === filter) ? filter : "all";
  const picked = searched(filtered(pieces, shown), many ? find : "");
  const shelves = manage
    ? [{ label: MAKE_WORDS.earlier, pieces: bySize(picked) }]
    : shelvesOf(picked, now, many);

  if (read === "failed" && !pieces.length)
    return <ReadFailed what={MAKE_WORDS.readFailed} onRetry={onRetry} />;
  if (read === "loading" && !pieces.length && !waiting.length) return <LoadingTiles />;
  if (!pieces.length && !waiting.length)
    return (
      <div className="flex flex-col gap-6">
        {/* A user with sites and no pieces still finds them (FIX-SPEC-CODING-1 C1-R4). */}
        <SitesShelf now={now} />
        <Empty inline title={MAKE_WORDS.empty} />
      </div>
    );

  return (
    <section aria-label={MAKE_WORDS.galleryLabel} className="flex flex-col gap-6">
      {(many || offered.length > 0) && (
        <div className="flex flex-col gap-3">
          {many && (
            <SearchField
              value={find}
              onValue={setFind}
              placeholder="Find a piece"
              label="Find a piece"
              className="max-w-[360px]"
            />
          )}
          {offered.length > 0 && (
            <Tabs
              tabs={offered}
              current={shown}
              onPick={setFilter}
              label={MAKE_WORDS.kindsLabel}
              moreLabel={MAKE_WORDS.moreKinds}
            />
          )}
        </div>
      )}
      <div ref={gridRef} onKeyDown={onKeyDown} onFocus={onFocus} className="flex flex-col gap-6">
        {waiting.length > 0 && (
          <ul className={GRID} aria-label={MAKE_WORDS.today}>
            {waiting.map((made, i) => (
              <MakingTile
                key={made.id}
                made={made}
                lit={i === 0}
                onEnded={onEnded}
                onTryAgain={onTryAgain}
              />
            ))}
          </ul>
        )}
        {/* Sites and apps (FIX-SPEC-CODING-1 C1-R4): above the first shelf, in the same grid. */}
        <SitesShelf now={now} />
        {shelves.map((shelf) => (
          <section key={shelf.label} className="flex flex-col gap-3" aria-label={shelf.label}>
            <SectionLabel as="h2">{shelf.label}</SectionLabel>
            <ul className={GRID}>
              {shelf.pieces.map((piece) => (
                <PieceTile
                  key={piece.id}
                  piece={piece}
                  now={now}
                  showSize={manage}
                  onOpen={onOpen}
                  arrived={!!piece.made && arrived.has(piece.made.id)}
                />
              ))}
            </ul>
          </section>
        ))}
      </div>
      {warning && (
        <p className="m-0 flex flex-wrap items-center gap-3 text-body text-ink">
          {MAKE_WORDS.spaceNearlyFull}
          <Button
            variant="ghost"
            size="sm"
            aria-pressed={manage}
            onClick={() => setManage(!manage)}
          >
            {MAKE_WORDS.manage}
          </Button>
        </p>
      )}
    </section>
  );
}

/** Loading, after 300 ms: four 4:3 tiles, breathing. */
function LoadingTiles() {
  const [shown, setShown] = useState(false);
  useEffect(() => after(SKELETON_AFTER_MS, () => setShown(true)), []);
  return (
    <ul aria-busy="true" aria-label="Loading" data-skeleton="" className={GRID}>
      {shown &&
        [0, 1, 2, 3].map((cell) => (
          <li key={cell}>
            <TileCell className="animate-skeleton bg-paper-3 motion-reduce:animate-none">
              {null}
            </TileCell>
          </li>
        ))}
    </ul>
  );
}
