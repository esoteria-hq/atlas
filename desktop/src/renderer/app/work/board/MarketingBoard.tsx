// Marketing's board (FIX-SPEC-AREAS 6; RULINGS-AREAS S-9): pieces. What was made (pictures and
// decks, as Make draws them), what is going out (rows: each a card waiting on a yes) and the reads
// Marketing's skills wrote. Its channels are the page's right column. Round 6's Marketing rows
// became `Going out` here and `Reads` placed by skill.
import type { BoardProps } from "./board-data";
import { GoingOutRows } from "./GoingOutRows";
import { MadeShelf, ReadsShelf } from "./shared-shelves";

export function MarketingBoard({ reads, shelves, arrived }: BoardProps) {
  const { now } = reads;
  return (
    <>
      <MadeShelf made={shelves.made} now={now} documents={reads.documents} />
      <GoingOutRows going={shelves.goingOut} />
      <ReadsShelf reads={shelves.reads} now={now} arrived={arrived} />
    </>
  );
}
