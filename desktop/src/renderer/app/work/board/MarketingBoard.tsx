// Marketing's board: pieces and channels.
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
