// Finance's board: money.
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
