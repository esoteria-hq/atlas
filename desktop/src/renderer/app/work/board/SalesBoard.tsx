// Sales' board: the open deals by stage (`DealsBoard`), the campaigns as funnels, the lists Atlas
// fills by how full their columns are and then its sheets by their first rows, the people as faces
// with their deals, what was made for a deal, and last what Atlas wrote. Today's meetings with a
// prospect or client and the routines added here are the page's own stretches.
import type { ProspectListView } from "../../../../contract/generated";
import { useNavigator } from "../../../store/nav";
import type { Piece } from "../../make";
import { useOpenPage } from "../../rolodex";
import type { BoardProps } from "./board-data";
import { SHELF } from "./board-words";
import { CampaignTile } from "./CampaignTile";
import { DealsBoard } from "./DealsBoard";
import { FilledListTile } from "./FilledListTile";
import { ListTile } from "./ListTile";
import { usePersonTile } from "./PersonTile";
import { MadeShelf, ReadsShelf, useOpenPiece } from "./shared-shelves";
import { Shelf, ShelfStop } from "./Shelf";

/** One thing on `Lists`: a list Atlas fills, or a sheet it published. */
type OnLists = { filled: ProspectListView } | { sheet: Piece };

export function SalesBoard({ reads, shelves, arrived, offline }: BoardProps) {
  const navigator = useNavigator();
  const openPage = useOpenPage();
  const openPiece = useOpenPiece(reads.documents);
  const { now } = reads;
  const personTile = usePersonTile(now, reads.zone, shelves.people.length > 0);
  const lists: OnLists[] = [
    ...shelves.prospectLists.map((filled) => ({ filled })),
    ...shelves.lists.map((sheet) => ({ sheet })),
  ];
  return (
    <>
      {shelves.deals.length > 0 && (
        <ShelfStop id="deals" label={SHELF.deals} count={shelves.deals.length} whole>
          <DealsBoard
            rows={shelves.deals}
            now={now}
            zone={reads.zone}
            offline={offline}
            onOpen={(row) => openPage(row.entry.path)}
          />
        </ShelfStop>
      )}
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
      <Shelf
        id="lists"
        label={SHELF.lists}
        count
        items={lists}
        keyOf={(one) => ("filled" in one ? one.filled.id : one.sheet.id)}
      >
        {(one) =>
          "filled" in one ? (
            <FilledListTile
              list={one.filled}
              now={now}
              onOpen={() => navigator.remember({ list: one.filled.id })}
            />
          ) : (
            <ListTile piece={one.sheet} now={now} onOpen={() => openPiece(one.sheet)} />
          )
        }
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
        {personTile}
      </Shelf>
      <MadeShelf made={shelves.made} now={now} documents={reads.documents} />
      <ReadsShelf reads={shelves.reads} now={now} arrived={arrived} />
    </>
  );
}
