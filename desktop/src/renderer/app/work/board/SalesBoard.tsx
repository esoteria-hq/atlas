// Sales' board: pipeline and people. Today's meetings with a prospect or client and the routines
// added here are the page's right column. The campaigns as funnels, the lists Atlas fills by how
// full their columns are and then its sheets by their first rows, the people as faces with their
// deals, the open deals as a table (`DealsTable`), what was made for a deal, and last what Atlas
// wrote (`Reads`, drawn only when it holds something). Round 6's campaign rows became the campaign
// tiles.
import type { ProspectListView } from "../../../../contract/generated";
import { useNavigator } from "../../../store/nav";
import type { Piece } from "../../make";
import { useOpenPage } from "../../rolodex";
import type { BoardProps } from "./board-data";
import { SHELF } from "./board-words";
import { CampaignTile } from "./CampaignTile";
import { DealLine, DealsHead } from "./DealsTable";
import { FilledListTile } from "./FilledListTile";
import { ListTile } from "./ListTile";
import { PersonTile } from "./PersonTile";
import { SalesHealthShelf } from "./SalesHealthShelf";
import { SalesPipelineShelf, SalesSequenceGuardBanner } from "./SalesPipelineShelf";
import { MadeShelf, ReadsShelf, useOpenPiece } from "./shared-shelves";
import { Shelf } from "./Shelf";

/** How many deals the table shows before `All N`. */
const DEAL_ROWS = 5;

/** One thing on `Lists`: a list Atlas fills, or a sheet it published. */
type OnLists = { filled: ProspectListView } | { sheet: Piece };

export function SalesBoard({ reads, shelves, arrived, salesSummary, salesHealth }: BoardProps) {
  const navigator = useNavigator();
  const openPage = useOpenPage();
  const openPiece = useOpenPiece(reads.documents);
  const { now } = reads;
  const lists: OnLists[] = [
    ...shelves.prospectLists.map((filled) => ({ filled })),
    ...shelves.lists.map((sheet) => ({ sheet })),
  ];
  const summary = salesSummary ?? null;
  const health = salesHealth ?? null;
  const hygieneByKey = new Map((summary?.deal_hygiene ?? []).map((item) => [item.deal_key, item]));
  return (
    <>
      <SalesSequenceGuardBanner warnings={summary?.sequence_guard ?? []} />
      <SalesPipelineShelf summary={summary} />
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
      <SalesHealthShelf health={health} />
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
        {(entry) => (
          <PersonTile
            entry={entry}
            now={now}
            zone={reads.zone}
            onOpen={() => openPage(entry.path)}
          />
        )}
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
        {(row) => (
          <DealLine
            row={row}
            now={now}
            zone={reads.zone}
            hygiene={hygieneByKey.get(row.key)}
            onOpen={() => openPage(row.entry.path)}
          />
        )}
      </Shelf>
      <MadeShelf made={shelves.made} now={now} documents={reads.documents} />
      <ReadsShelf reads={shelves.reads} now={now} arrived={arrived} />
    </>
  );
}
