// Finance's board (FIX-SPEC-AREAS 6; RULINGS-AREAS S-9): money. The money picture first (cash,
// owed to you, overdue, spent this month, read from the money apps when Finance opens and on
// `Read again`), then the figures Atlas found in their books' colours, what was made, and the
// reads Finance's skills wrote. Its money apps are the page's right column.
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
      <div className="flex flex-col gap-2">
        <Shelf
          id="money"
          label={SHELF.money}
          items={shelves.money}
          keyOf={(f) => f.id}
          whole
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
        {failed.length > 0 && (
          <p data-picture-failed="" className="m-0 text-meta text-ink-3">
            {PICTURE.failed(failed)}
          </p>
        )}
        {cut.length > 0 && (
          <p data-picture-cut="" className="m-0 text-meta text-ink-3">
            {PICTURE.cut(cut)}
          </p>
        )}
      </div>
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
