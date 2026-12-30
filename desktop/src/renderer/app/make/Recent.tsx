// What stands on Make's shelf after the things to ask for: whatever is being made, then the newest
// of what Atlas made, then the sites with something going on. The rest is the Library's, at its
// end.
import { use, useState } from "react";
import { EngineContext } from "../../api/engine-context";
import { useRepZone } from "../../api/settings";
import { Icon } from "../../components/icon";
import { ReadFailed, SKELETON_AFTER_MS } from "../../components/page";
import { Button } from "../../components/ui/button";
import { WalkGroup } from "../../components/walk";
import { useShownAfter } from "../../lib/timers";
import { useNavigator } from "../../store/nav";
import { togglePinnedIds, usePinnedLibrary } from "../../store/sync-state";
import type { MadeHere } from "./made-here";
import { MAKE_WORDS } from "./make-words";
import { MakingTile, makingRatio } from "./MakingTile";
import { type Piece, pinIdsOf } from "./pieces";
import { lookOf, RecentPiece } from "./RecentPiece";
import { QuickLook, RATIOS, shapeOf, ShelfRows, useLook } from "./shelf";
import { SitesShelf, useSiteFiles } from "./sites";

export type GalleryRead = "loading" | "failed" | "ready";

/** The newest few; past these a piece is looked for in the Library. */
const NEWEST = 12;

export function Recent({
  read,
  rows,
  onRetry,
  pieces: allPieces,
  waiting,
  now,
  onOpen,
  onEnded,
  onTryAgain,
  onDismiss,
}: {
  read: GalleryRead;
  /** How many rows the lane has room for. */
  rows: number;
  onRetry: () => void;
  pieces: readonly Piece[];
  waiting: readonly MadeHere[];
  now: number;
  onOpen: (piece: Piece) => void;
  onEnded: (id: string) => Promise<unknown>;
  onTryAgain: (made: MadeHere, past?: string) => void;
  onDismiss: (made: MadeHere) => void;
}) {
  const navigator = useNavigator();
  const waitingIds = waiting.map((made) => made.id).join(" ");
  const [lastWaiting, setLastWaiting] = useState(waitingIds);
  const [arrived, setArrived] = useState<ReadonlySet<string>>(new Set());
  if (lastWaiting !== waitingIds) {
    const still = new Set(waiting.map((made) => made.id));
    setArrived(new Set(lastWaiting.split(" ").filter((id) => id && !still.has(id))));
    setLastWaiting(waitingIds);
  }
  const siteFiles = useSiteFiles();
  const engine = use(EngineContext);
  const pinned = new Set(usePinnedLibrary());
  const look = useLook();
  const zone = useRepZone();
  const pieces = siteFiles
    ? allPieces.filter((piece) => !piece.versions.some((file) => siteFiles.has(file.id)))
    : allPieces;

  if (read === "failed" && !pieces.length)
    return (
      <div className="w-full min-w-0 flex-auto self-center">
        <ReadFailed what={MAKE_WORDS.readFailed} onRetry={onRetry} />
      </div>
    );
  if (read === "loading" && !pieces.length && !waiting.length) return <LoadingPieces />;

  const shown = pieces.slice(0, NEWEST);
  const standing: readonly Standing[] = [
    ...waiting.map((made) => ({ made })),
    ...shown.map((piece) => ({ piece })),
  ];
  return (
    <>
      {standing.length > 0 && (
        <WalkGroup name={MAKE_WORDS.recent} className="shelf-rows">
          <ShelfRows
            items={standing}
            rows={rows}
            ratioOf={(one) => ("made" in one ? makingRatio(one.made) : ratioOfPiece(one.piece))}
          >
            {(one) =>
              "made" in one ? (
                <MakingTile
                  key={one.made.id}
                  made={one.made}
                  lit={one.made === waiting[0]}
                  onEnded={onEnded}
                  onTryAgain={onTryAgain}
                  onDismiss={onDismiss}
                />
              ) : (
                <RecentPiece
                  key={one.piece.id}
                  piece={one.piece}
                  now={now}
                  zone={zone}
                  onOpen={onOpen}
                  arrived={!!one.piece.made && arrived.has(one.piece.made.id)}
                  pinned={pinIdsOf(one.piece).some((id) => pinned.has(id))}
                  lifted={look.at === one.piece.id}
                  onLook={() => look.open(one.piece.id)}
                  onTogglePin={() => void togglePinnedIds(engine, pinIdsOf(one.piece))}
                />
              )
            }
          </ShelfRows>
        </WalkGroup>
      )}
      <SitesShelf now={now} rows={rows} live />
      {pieces.length > NEWEST && (
        <Button
          variant="quiet"
          size="sm"
          className="flex-none self-center"
          onClick={() => navigator.go("library")}
        >
          {MAKE_WORDS.all(pieces.length)}
          <Icon name="right" size="xs" />
        </Button>
      )}
      {look.at && (
        <QuickLook
          items={shown.map((piece) => lookOf(piece, now, zone))}
          look={look}
          onOpen={(id) => {
            const piece = shown.find((one) => one.id === id);
            look.open(null);
            if (piece) onOpen(piece);
          }}
        />
      )}
    </>
  );
}

const ratioOfPiece = ({ kind, versions }: Piece) => RATIOS[shapeOf({ as: "file", kind, versions })];

type Standing = { readonly made: MadeHere } | { readonly piece: Piece };

const LOADING = [RATIOS.page, RATIOS.slide, RATIOS.sheet, RATIOS.page];

function LoadingPieces() {
  const shown = useShownAfter(SKELETON_AFTER_MS);
  return (
    <div className="flex-none pt-11">
      <ul aria-busy="true" aria-label="Loading" data-skeleton="" className="shelf-row h-(--art)">
        {shown &&
          LOADING.map((ratio, i) => (
            <li
              key={i}
              style={{ aspectRatio: ratio }}
              className="h-full flex-none animate-skeleton rounded-[6px] bg-paper-3 motion-reduce:animate-none"
            />
          ))}
      </ul>
    </div>
  );
}
