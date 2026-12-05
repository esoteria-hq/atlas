// Finance's board (FIX-SPEC-AREAS 6; RULINGS-AREAS S-9): money. The money as figures in their
// books' colours (and the three balances once `finance.picture` answers, areas ask 6, V34), what
// was made, and the reads Finance's skills wrote. Its money apps are the page's right column.
// Round 6's Now figures became the figure tiles.
import { useNavigator } from "../../../store/nav";
import type { BoardProps } from "./board-data";
import { SHELF } from "./board-words";
import { FigureTile } from "./FigureTile";
import { MadeShelf, ReadsShelf } from "./shared-shelves";
import { Shelf } from "./Shelf";

export function FinanceBoard({ reads, shelves, arrived }: BoardProps) {
  const navigator = useNavigator();
  const { now } = reads;
  return (
    <>
      <Shelf id="money" label={SHELF.money} items={shelves.money} keyOf={(f) => f.id}>
        {(figure) => (
          <FigureTile
            figure={figure}
            // Grow and Save open What Atlas did; a balance opens nothing.
            {...("book" in figure ? { onOpen: () => navigator.go("trail") } : {})}
          />
        )}
      </Shelf>
      <MadeShelf made={shelves.made} now={now} documents={reads.documents} />
      <ReadsShelf reads={shelves.reads} now={now} arrived={arrived} />
    </>
  );
}
