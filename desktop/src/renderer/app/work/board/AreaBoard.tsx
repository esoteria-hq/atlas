// An area's board: the area's own shelves of tiles, each tile a small live picture of the user's
// own work, between `Atlas noticed` and `Start something`. The page wraps the board in its one
// roving grid (`useRovingList({ columns: true })`), so every tile is one `button` that carries no
// keys, and arrows walk across shelves. A shelf with nothing is not drawn; an area with
// nothing on its board draws nothing at all.
import { useStore } from "@nanostores/react";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useCampaigns } from "../../../api/campaigns";
import { useDocuments } from "../../../api/documents";
import { useEngine } from "../../../api/engine-context";
import { useFinancePicture } from "../../../api/finance-picture";
import { useMeetings } from "../../../api/meetings";
import { useOpenItems } from "../../../api/open-items";
import { useProspectLists } from "../../../api/prospect-lists";
import { useSalesCampaignsHealth, useSalesSummary } from "../../../api/sales";
import { allPublishedQuery } from "../../../api/published-files";
import { useGuestPages, useListRows } from "../../../api/rolodex-pages";
import { useRoutines } from "../../../api/routines";
import { useRepZone } from "../../../api/settings";
import { useNow } from "../../../lib/use-now";
import { useReachNow } from "../../../store/reach";
import { useAddedHere } from "../added-here";
import type { Area } from "../areas";
import { useChatStores } from "../../session";
import { type AreaView, MOST_NEEDS, useArea } from "../use-area";
import {
  type BoardProps,
  type BoardReads,
  boardCount,
  boardHolds,
  boardShelves,
  hasSalesAnalytics,
  ofCategory,
  onBoardCount,
  type BoardShelves,
} from "./board-data";
import { BoardAreaContext } from "./board-folds";
import type { PictureRead } from "./FigureTile";
import { FinanceBoard } from "./FinanceBoard";
import { MarketingBoard } from "./MarketingBoard";
import { OperationsBoard } from "./OperationsBoard";
import { goingOutOf } from "./GoingOutRows";
import { useWorking } from "./RunningBar";
import { SalesBoard } from "./SalesBoard";

export interface AreaBoardProps {
  area: Area;
  view: AreaView;
  /** Pre-read board data and shelves when the caller (`WorkPage`) already read them. */
  reads?: BoardReads;
  shelves?: BoardShelves;
}

/** How many of each Rolodex list a board reads: a shelf shows a row of them and counts the rest. */
const BOARD_ROWS = 24;

function restOfDay(now: number): [number, number] {
  const day = new Date(now);
  const start = new Date(day.getFullYear(), day.getMonth(), day.getDate()).getTime();
  return [start, new Date(day.getFullYear(), day.getMonth(), day.getDate() + 1).getTime()];
}

/** What the board reads, from the queries the window already has (each kept by the page copy).
 * Only the board on screen (`drawn`) asks the money apps; any other reader, the page judging day
 * one under the first-run screen among them, sees the picture that board read. */
export function useBoardReads(
  { area, view }: AreaBoardProps,
  { drawn = false }: { drawn?: boolean } = {},
): BoardReads {
  const engine = useEngine();
  const now = useNow(60_000);
  const zone = useRepZone();
  const chats = useStore(useChatStores().sessions.$sessions).sessions.filter(
    (chat) => chat.area === area.id,
  );
  const { working, progress } = useWorking(chats.map((chat) => chat.id));
  const added = useAddedHere(area.id);
  const routines = useRoutines().data?.routines ?? [];
  const campaigns = useCampaigns().data ?? [];
  const files = useQuery(allPublishedQuery(engine)).data?.files ?? [];
  const documentsRead = useDocuments().data;
  const [from, to] = restOfDay(now);
  const meetingsRead = useMeetings(from, to, area.id === "operations" || area.id === "sales").data;
  // Atlas's open items are Operations' alone, read only while it is open.
  const openRead = useOpenItems(area.id === "operations").data;
  // The money apps are read only where Finance's Money is drawn, and only with one connected.
  const pictureRead = useFinancePicture(
    drawn && area.id === "finance" && ofCategory(view.connected, "finance").length > 0,
  );
  // The lists Atlas fills are Sales' alone; a failed read leaves only the sheets on `Lists`.
  const prospectLists = useProspectLists(area.id === "sales").data ?? null;
  // The Rolodex's rows the board draws: the pipeline, the vendors, whoever waits on the user (a
  // start's faces) and the people today's meetings are, each list's first rows and its count.
  const pipeline = useListRows("pipeline", BOARD_ROWS).data;
  const vendors = useListRows("vendors", BOARD_ROWS).data;
  const waiting = useListRows("waiting", BOARD_ROWS).data;
  const guests = useGuestPages(meetingsRead?.meetings.flatMap((m) => m.attendees) ?? []).data;
  const pages = [
    ...new Map(
      [pipeline?.rows, vendors?.rows, waiting?.rows, guests]
        .flatMap((rows) => rows ?? [])
        .map((page) => [page.path, page]),
    ).values(),
  ];
  return {
    area,
    now,
    zone,
    chats,
    working,
    progress,
    added,
    routines,
    campaigns,
    files,
    documents: documentsRead?.documents ?? [],
    today: documentsRead?.today ?? "",
    pages,
    listed: { pipeline: pipeline?.count ?? 0, vendors: vendors?.count ?? 0 },
    connected: view.connected,
    notConnected: view.notConnected,
    money: view.money,
    meetings: meetingsRead && meetingsRead.calendar === "connected" ? meetingsRead.meetings : null,
    // Needs you on the same page shows the first of them; Going out lists the rest.
    going: goingOutOf(view.needs.slice(MOST_NEEDS), area.id),
    open: openRead ?? null,
    picture: pictureOf(pictureRead),
    prospectLists,
  };
}

/** The picture as the board has it: nothing while it is not asked or its read failed. */
function pictureOf(read: ReturnType<typeof useFinancePicture>): PictureRead | null {
  if (read.data) return { state: "read", picture: read.data, again: read.isFetching };
  return read.isFetching ? { state: "reading" } : null;
}

/** How many tiles `area`'s board draws now; 0 when it draws nothing. The page reads it for day one
 * (no need, nothing noticed, nothing on the board and nothing done). */
export function useBoardTiles(props: AreaBoardProps): number {
  return boardCount(boardShelves(useBoardReads(props)));
}

export function useBoardHolds(area: Area): boolean {
  return boardHolds(useBoardReads({ area, view: useArea(area.id) }));
}

function useArrived(shelves: BoardShelves, reads: BoardReads): ReadonlySet<string> {
  const runningNow = shelves.underWay.map((chat) => chat.id).join(" ");
  const [last, setLast] = useState(runningNow);
  const [ended, setEnded] = useState<ReadonlySet<string>>(new Set());
  if (last !== runningNow) {
    const still = new Set(runningNow.split(" "));
    setEnded(new Set(last.split(" ").filter((chat) => chat && !still.has(chat))));
    setLast(runningNow);
  }
  return new Set(
    reads.documents.flatMap((doc) =>
      doc.attachment?.session && ended.has(doc.attachment.session) ? [doc.id] : [],
    ),
  );
}

export function AreaBoard({ area, view, reads, shelves }: AreaBoardProps) {
  if (reads && shelves) return <BoardDrawn reads={reads} shelves={shelves} />;
  return <AreaBoardOwn area={area} view={view} />;
}

function AreaBoardOwn({ area, view }: { area: Area; view: AreaView }) {
  const reads = useBoardReads({ area, view }, { drawn: true });
  return <BoardDrawn reads={reads} shelves={boardShelves(reads)} />;
}

function BoardDrawn({ reads, shelves }: { reads: BoardReads; shelves: BoardShelves }) {
  const arrived = useArrived(shelves, reads);
  const offline = useReachNow() === "offline";
  const isSales = reads.area.id === "sales";
  const salesSummary = useSalesSummary(isSales).data ?? null;
  const salesHealth = useSalesCampaignsHealth(isSales).data ?? null;
  if (onBoardCount(shelves) === 0 && !hasSalesAnalytics(reads.area.id, salesSummary, salesHealth))
    return null;
  return (
    <BoardView
      reads={reads}
      shelves={shelves}
      offline={offline}
      arrived={arrived}
      salesSummary={salesSummary}
      salesHealth={salesHealth}
    />
  );
}

export function BoardView(props: BoardProps) {
  const id = props.reads.area.id;
  return (
    <BoardAreaContext value={id}>
      <div data-board={id} className="flex flex-col gap-8">
        {id === "sales" ? (
          <SalesBoard {...props} />
        ) : id === "marketing" ? (
          <MarketingBoard {...props} />
        ) : id === "finance" ? (
          <FinanceBoard {...props} />
        ) : id === "operations" ? (
          <OperationsBoard {...props} />
        ) : null}
      </div>
    </BoardAreaContext>
  );
}
