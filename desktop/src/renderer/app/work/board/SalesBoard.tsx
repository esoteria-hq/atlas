// Sales' board (FIX-SPEC-AREAS 6; RULINGS-AREAS S-9, S-23, A-R25, A-R29): pipeline and people.
// Today's meetings with a prospect or client lead it, then `Under way`, the routines added here,
// then the campaigns as funnels, the lists as their first rows, the people as faces with their
// deals, what was made for a deal, and last what Atlas wrote (`Reads`, drawn only when it holds
// something). `Deals` by stage sits after `People` once the Rolodex list sends a deal's stage
// (areas ask 8, V67). Round 6's campaign rows became the campaign tiles.
import { useNavigator } from "../../../store/nav";
import { dayOf, useOpenPage } from "../../rolodex";
import type { BoardProps } from "./board-data";
import { SHELF } from "./board-words";
import { CampaignTile } from "./CampaignTile";
import { ListTile } from "./ListTile";
import { PersonTile } from "./PersonTile";
import {
  MadeShelf,
  ReadsShelf,
  RoutinesShelf,
  TodayShelf,
  UnderWayShelf,
  useOpenPiece,
} from "./shared-shelves";
import { Shelf } from "./Shelf";

export function SalesBoard({ reads, shelves, arrived }: BoardProps) {
  const navigator = useNavigator();
  const openPage = useOpenPage();
  const openPiece = useOpenPiece(reads.documents);
  const { now } = reads;
  return (
    <>
      <TodayShelf meetings={shelves.today} now={now} />
      <UnderWayShelf area={reads.area} running={shelves.underWay} progress={reads.progress} />
      <RoutinesShelf routines={shelves.routines} now={now} />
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
        keyOf={(entry) => entry.path}
        all={() => navigator.go("rolodex")}
      >
        {(entry) => (
          <PersonTile
            entry={entry}
            now={now}
            line={[
              entry.open_deal.stage,
              entry.open_deal.close ? `closes ${dayOf(entry.open_deal.close, now)}` : null,
            ]
              .filter(Boolean)
              .join(" · ")}
            onOpen={() => openPage(entry.path)}
          />
        )}
      </Shelf>
      <MadeShelf made={shelves.made} now={now} documents={reads.documents} />
      <ReadsShelf reads={shelves.reads} now={now} arrived={arrived} />
    </>
  );
}
