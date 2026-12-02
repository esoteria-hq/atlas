// Finance's board (FIX-SPEC-AREAS 6; RULINGS-AREAS S-9): money. `Under way`, then the money as
// figures in their books' colours (and the three balances once `finance.picture` answers, areas
// ask 6, V34), the money apps as their own marks (connect tiles lead when none is connected, so
// the page needs no connect sentence), what was made, and the reads Finance's skills wrote. Round
// 6's money app rows and its Now figures became the app and figure tiles.
import { useNavigator } from "../../../store/nav";
import type { BoardProps } from "./board-data";
import { AppTile } from "./AppTile";
import { SHELF } from "./board-words";
import { FigureTile } from "./FigureTile";
import { MadeShelf, ReadsShelf, RoutinesShelf, UnderWayShelf } from "./shared-shelves";
import { Shelf } from "./Shelf";

export function FinanceBoard({ reads, shelves, offline, arrived }: BoardProps) {
  const navigator = useNavigator();
  const { now } = reads;
  return (
    <>
      <UnderWayShelf area={reads.area} running={shelves.underWay} progress={reads.progress} />
      <RoutinesShelf routines={shelves.routines} now={now} />
      <Shelf id="money" label={SHELF.money} items={shelves.money} keyOf={(f) => f.id}>
        {(figure) => (
          <FigureTile
            figure={figure}
            // Grow and Save open What Atlas did; a balance opens nothing.
            {...("book" in figure ? { onOpen: () => navigator.go("trail") } : {})}
          />
        )}
      </Shelf>
      <Shelf
        id="moneyApps"
        label={SHELF.moneyApps}
        count
        items={shelves.moneyApps}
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
      <MadeShelf made={shelves.made} now={now} documents={reads.documents} />
      <ReadsShelf reads={shelves.reads} now={now} arrived={arrived} />
    </>
  );
}
