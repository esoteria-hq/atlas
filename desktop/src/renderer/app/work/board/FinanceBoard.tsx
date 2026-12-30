// Finance's board: money. The money picture first (cash, owed to you, overdue, spent this month,
// read from the money apps when Finance opens and on `Read again`), then the figures Atlas found in
// their books' colours, what was made, and the reads Finance's skills wrote. Its money apps end
// the lane.
import { useReadPictureAgain } from "../../../api/finance-picture";
import { useNavigator } from "../../../store/nav";
import type { BoardProps } from "./board-data";
import { PICTURE, SHELF } from "./board-words";
import { FigureTile, type PictureRead } from "./FigureTile";
import { MadeShelf, ReadsShelf } from "./shared-shelves";
import { Shelf } from "./Shelf";

export function FinanceBoard({ reads, shelves, arrived, offline }: BoardProps) {
  const navigator = useNavigator();
  const { now, picture } = reads;
  const failed = picture?.state === "read" ? picture.picture.failed : [];
  const cut = picture?.state === "read" ? picture.picture.cut : [];
  return (
    <>
      <Shelf
        id="money"
        label={SHELF.money}
        items={shelves.money}
        keyOf={(f) => f.id}
        action={<ReadAgain picture={picture} offline={offline} />}
      >
        {(figure) => (
          <FigureTile
            figure={figure}
            // Grow and Save open What Atlas did; the picture's figures open nothing.
            {...("book" in figure ? { onOpen: () => navigator.go("trail") } : {})}
          />
        )}
      </Shelf>
      {(failed.length > 0 || cut.length > 0) && (
        <div className="flex w-[180px] flex-none flex-col justify-center gap-2 text-meta text-ink-3">
          {failed.length > 0 && (
            <p data-picture-failed="" className="m-0">
              {PICTURE.failed(failed)}
            </p>
          )}
          {cut.length > 0 && (
            <p data-picture-cut="" className="m-0">
              {PICTURE.cut(cut)}
            </p>
          )}
        </div>
      )}
      <MadeShelf made={shelves.made} now={now} documents={reads.documents} />
      <ReadsShelf reads={shelves.reads} now={now} arrived={arrived} />
    </>
  );
}

/** The user's refresh of the picture, once it has been read; `Reading…` while it reads again. */
function ReadAgain({ picture, offline }: { picture: PictureRead | null; offline: boolean }) {
  const readAgain = useReadPictureAgain();
  if (picture?.state !== "read") return null;
  // Waiting, not disabled: a disabled key drops the focus it holds.
  const waits = picture.again || offline;
  return (
    <button
      type="button"
      aria-disabled={waits || undefined}
      onClick={() => {
        if (!waits) readAgain();
      }}
      className="text-meta text-ink-3 transition-colors hover:text-ink aria-disabled:hover:text-ink-3"
    >
      {picture.again ? PICTURE.readingAgain : PICTURE.again}
    </button>
  );
}
