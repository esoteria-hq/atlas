// Operations' board: vendors and time; today's meetings stand before it. What is still
// open (a table of Atlas's open items, `OpenTable`), the vendors as faces, what was made, and the
// reads Operations' skills wrote with today's meeting briefs.
import { useState } from "react";
import { useRestOfOpenItems } from "../../../api/open-items";
import { useNavigator } from "../../../store/nav";
import type { BoardProps } from "./board-data";
import { SHELF } from "./board-words";
import { OpenHead, OpenLine } from "./OpenTable";
import { usePersonTile } from "./PersonTile";
import { MadeShelf, ReadsShelf } from "./shared-shelves";
import { Shelf } from "./Shelf";

export function OperationsBoard({ reads, shelves, arrived, roomy = false }: BoardProps) {
  const navigator = useNavigator();
  const { now } = reads;
  const personTile = usePersonTile(now, reads.zone, shelves.vendors.length > 0);
  const [all, setAll] = useState(false);
  const first = shelves.open;
  const rest = useRestOfOpenItems(first.length, all && (reads.open?.total ?? 0) > first.length);
  const open = all
    ? [...new Map([...first, ...(rest.data ?? [])].map((item) => [item.id, item])).values()]
    : first;
  const readsShelf = <ReadsShelf key="reads" reads={shelves.reads} now={now} arrived={arrived} />;
  return (
    <>
      <Shelf
        id="open"
        label={SHELF.open}
        count
        items={open}
        total={reads.open?.total}
        keyOf={(item) => item.id}
        sheet={{ head: <OpenHead />, className: "w-[640px]", light: "lake" }}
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
      {/* A read fits under the table where the vendors, a column of faces, never do. */}
      {roomy && readsShelf}
      <Shelf
        id="vendors"
        label={SHELF.vendors}
        count
        items={shelves.vendors}
        total={reads.listed?.vendors}
        keyOf={(entry) => entry.path}
        all={() => navigator.go("rolodex", { tab: "vendors" })}
      >
        {personTile}
      </Shelf>
      <MadeShelf made={shelves.made} now={now} documents={reads.documents} />
      {!roomy && readsShelf}
    </>
  );
}
