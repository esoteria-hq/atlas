// Operations' board (FIX-SPEC-AREAS 6; RULINGS-AREAS S-9): vendors and time; today's meetings are
// the page's right column. What is still open (a table of Atlas's open items, `OpenTable`), the
// vendors as faces, what was made, and the reads Operations' skills wrote with today's meeting
// briefs.
import { useState } from "react";
import { useRestOfOpenItems } from "../../../api/open-items";
import { useNavigator } from "../../../store/nav";
import { useOpenPage } from "../../rolodex";
import type { BoardProps } from "./board-data";
import { SHELF } from "./board-words";
import { OpenHead, OpenLine } from "./OpenTable";
import { PersonTile } from "./PersonTile";
import { MadeShelf, ReadsShelf } from "./shared-shelves";
import { Shelf } from "./Shelf";

/** How many open items the table shows before `All N`. */
const OPEN_ROWS = 5;

export function OperationsBoard({ reads, shelves, arrived }: BoardProps) {
  const navigator = useNavigator();
  const openPage = useOpenPage();
  const { now } = reads;
  const [all, setAll] = useState(false);
  const first = shelves.open;
  const rest = useRestOfOpenItems(first.length, all && (reads.open?.total ?? 0) > first.length);
  const open = all
    ? [...new Map([...first, ...(rest.data ?? [])].map((item) => [item.id, item])).values()]
    : first;
  return (
    <>
      <Shelf
        id="open"
        label={SHELF.open}
        count
        items={open}
        total={reads.open?.total}
        keyOf={(item) => item.id}
        table={{ head: <OpenHead />, rows: OPEN_ROWS }}
        onAll={setAll}
      >
        {(item) => (
          <OpenLine
            item={item}
            now={now}
            onOpen={() => {
              if (item.session_id) navigator.go("session", { id: item.session_id });
            }}
          />
        )}
      </Shelf>
      <Shelf
        id="vendors"
        label={SHELF.vendors}
        count
        items={shelves.vendors}
        total={reads.listed?.vendors}
        keyOf={(entry) => entry.path}
        all={() => navigator.go("rolodex", { tab: "vendors" })}
      >
        {(entry) => (
          <PersonTile
            entry={entry}
            now={now}
            zone={reads.zone}
            onOpen={() => openPage(entry.path)}
          />
        )}
      </Shelf>
      <MadeShelf made={shelves.made} now={now} documents={reads.documents} />
      <ReadsShelf reads={shelves.reads} now={now} arrived={arrived} />
    </>
  );
}
