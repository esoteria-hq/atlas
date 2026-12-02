// Marketing's board (FIX-SPEC-AREAS 6; RULINGS-AREAS S-9): pieces and channels. `Under way`, then
// what was made (pictures and decks, as Make draws them), what is going out (rows: each a card
// waiting on a yes), the reads Marketing's skills wrote, and the marketing apps connected. Round
// 6's Marketing rows became `Going out` here and `Reads` placed by skill.
import { useNavigator } from "../../../store/nav";
import type { BoardProps } from "./board-data";
import { AppTile } from "./AppTile";
import { SHELF } from "./board-words";
import { GoingOutRows } from "./OpenRows";
import { MadeShelf, ReadsShelf, RoutinesShelf, UnderWayShelf } from "./shared-shelves";
import { Shelf } from "./Shelf";

export function MarketingBoard({ reads, shelves, offline, arrived }: BoardProps) {
  const navigator = useNavigator();
  const { now } = reads;
  return (
    <>
      <UnderWayShelf area={reads.area} running={shelves.underWay} progress={reads.progress} />
      <RoutinesShelf routines={shelves.routines} now={now} />
      <MadeShelf made={shelves.made} now={now} documents={reads.documents} />
      <GoingOutRows going={shelves.goingOut} />
      <ReadsShelf reads={shelves.reads} now={now} arrived={arrived} />
      <Shelf
        id="channels"
        label={SHELF.channels}
        count
        items={shelves.channels}
        keyOf={(a) => a.id}
      >
        {(app) => (
          <AppTile
            app={app}
            offline={offline}
            now={now}
            onOpen={() => navigator.go("connectors", { id: app.id })}
          />
        )}
      </Shelf>
    </>
  );
}
