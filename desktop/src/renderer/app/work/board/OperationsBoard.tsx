// Operations' board: vendors and time.
import { useNavigator } from "../../../store/nav";
import { useOpenPage } from "../../rolodex";
import type { BoardProps } from "./board-data";
import { SHELF } from "./board-words";
import { OpenRows } from "./OpenRows";
import { PersonTile } from "./PersonTile";
import { MadeShelf, ReadsShelf, RoutinesShelf, TodayShelf, UnderWayShelf } from "./shared-shelves";
import { Shelf } from "./Shelf";

export function OperationsBoard({ reads, shelves, arrived }: BoardProps) {
  const navigator = useNavigator();
  const openPage = useOpenPage();
  const { now } = reads;
  return (
    <>
      <UnderWayShelf area={reads.area} running={shelves.underWay} progress={reads.progress} />
      <RoutinesShelf routines={shelves.routines} now={now} />
      <TodayShelf meetings={shelves.today} now={now} />
      <OpenRows items={shelves.open} />
      <Shelf
        id="vendors"
        label={SHELF.vendors}
        count
        items={shelves.vendors}
        total={reads.listed?.vendors}
        keyOf={(entry) => entry.path}
        all={() => navigator.go("rolodex", { tab: "vendors" })}
      >
        {(entry) => <PersonTile entry={entry} now={now} onOpen={() => openPage(entry.path)} />}
      </Shelf>
      <MadeShelf made={shelves.made} now={now} documents={reads.documents} />
      <ReadsShelf reads={shelves.reads} now={now} arrived={arrived} />
    </>
  );
}
