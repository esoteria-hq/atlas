// Sales' board (FIX-SPEC-AREAS 6; RULINGS-AREAS S-9, S-23): pipeline and people. Today's meetings
// with a prospect or client and the routines added here are the page's right column. The campaigns
// as funnels, the lists as their first rows, the people as faces with their
// deals, the open deals as a table (`DealsTable`), what was made for a deal, and last what Atlas
// wrote (`Reads`, drawn only when it holds something). Round 6's campaign rows became the
// campaign tiles.
import { useNavigator } from "../../../store/nav";
import { useOpenPage } from "../../rolodex";
import type { BoardProps } from "./board-data";
import { SHELF } from "./board-words";
import { CampaignTile } from "./CampaignTile";
import { DealLine, DealsHead } from "./DealsTable";
import { ListTile } from "./ListTile";
import { PersonTile } from "./PersonTile";
import { MadeShelf, ReadsShelf, useOpenPiece } from "./shared-shelves";
import { Shelf } from "./Shelf";

/** How many deals the table shows before `All N`. */
const DEAL_ROWS = 5;

export function SalesBoard({ reads, shelves, arrived }: BoardProps) {
  const navigator = useNavigator();
  const openPage = useOpenPage();
  const openPiece = useOpenPiece(reads.documents);
  const { now } = reads;
  return (
    <>
      <Shelf
        id="campaigns"
        label={SHELF.campaigns}
        count
        items={shelves.campaigns}
        keyOf={(c) => c.id}
      >
        {(campaign) => (
          <CampaignTile
            campaign={campaign}
            now={now}
            onOpen={() => navigator.go("session", { id: campaign.session_id })}
          />
        )}
      </Shelf>
      <Shelf id="lists" label={SHELF.lists} count items={shelves.lists} keyOf={(p) => p.id}>
        {(piece) => <ListTile piece={piece} now={now} onOpen={() => openPiece(piece)} />}
      </Shelf>
      <Shelf
        id="people"
        label={SHELF.people}
        count
        items={shelves.people}
        total={reads.listed?.pipeline}
        keyOf={(entry) => entry.path}
        all={() => navigator.go("rolodex")}
      >
        {(entry) => <PersonTile entry={entry} now={now} onOpen={() => openPage(entry.path)} />}
      </Shelf>
      <Shelf
        id="deals"
        label={SHELF.deals}
        count
        items={shelves.deals}
        keyOf={(row) => row.key}
        all={() => navigator.go("rolodex")}
        table={{ head: <DealsHead />, rows: DEAL_ROWS }}
      >
        {(row) => <DealLine row={row} now={now} onOpen={() => openPage(row.entry.path)} />}
      </Shelf>
      <MadeShelf made={shelves.made} now={now} documents={reads.documents} />
      <ReadsShelf reads={shelves.reads} now={now} arrived={arrived} />
    </>
  );
}
