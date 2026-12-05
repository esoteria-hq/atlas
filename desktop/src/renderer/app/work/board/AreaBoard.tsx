// An area's board: its own shelves of tiles, each a small live picture of the user's own work.
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useCampaigns } from "../../../api/campaigns";
import { useDocuments } from "../../../api/documents";
import { useEngine } from "../../../api/engine-context";
import { useMeetings } from "../../../api/meetings";
import { allPublishedQuery } from "../../../api/published-files";
import { useGuestPages, useListRows } from "../../../api/rolodex-pages";
import { useRoutines } from "../../../api/routines";
import { useNow } from "../../../lib/use-now";
import { useReachNow } from "../../../store/reach";
import { useAddedHere } from "../added-here";
import type { Area } from "../areas";
import { type StartedHere, startedChats, startedHereQuery } from "../started-here";
import { type AreaView, useArea } from "../use-area";
import {
  type BoardProps,
  type BoardReads,
  boardCount,
  boardHolds,
  boardShelves,
  type BoardShelves,
} from "./board-data";
import { BoardAreaContext } from "./board-folds";
import { FinanceBoard } from "./FinanceBoard";
import { MarketingBoard } from "./MarketingBoard";
import { OperationsBoard } from "./OperationsBoard";
import { goingOutOf } from "./OpenRows";
import { useWorking } from "./RunningTile";
import { SalesBoard } from "./SalesBoard";

export interface AreaBoardProps {
  area: Area;
  view: AreaView;
}

const NONE: readonly StartedHere[] = [];
const BOARD_ROWS = 24;

function restOfDay(now: number): [number, number] {
  const day = new Date(now);
  const start = new Date(day.getFullYear(), day.getMonth(), day.getDate()).getTime();
  return [start, new Date(day.getFullYear(), day.getMonth(), day.getDate() + 1).getTime()];
}

export function useBoardReads({ area, view }: AreaBoardProps): BoardReads {
  const engine = useEngine();
  const now = useNow(60_000);
  const startedSet = useQuery(startedHereQuery()).data ?? {};
  const started = startedSet[area.id] ?? NONE;
  const elsewhere = new Set(
    Object.entries(startedSet).flatMap(([id, records]) =>
      id === area.id || !records ? [] : [...startedChats(records)],
    ),
  );
  const { working, progress } = useWorking(started);
  const added = useAddedHere(area.id);
  const routines = useRoutines().data?.routines ?? [];
  const campaigns = useCampaigns().data ?? [];
  const files = useQuery(allPublishedQuery(engine)).data?.files ?? [];
  const documentsRead = useDocuments().data;
  const [from, to] = restOfDay(now);
  const meetingsRead = useMeetings(from, to, area.id === "operations" || area.id === "sales").data;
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
    started,
    startedElsewhere: elsewhere,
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
    going: goingOutOf(view.needs, area.id),
    open: null,
    picture: null,
  };
}

/** How many tiles `area`'s board draws now; 0 when it draws nothing. */
export function useBoardTiles(props: AreaBoardProps): number {
  return boardCount(boardShelves(useBoardReads(props)));
}

export function useBoardHolds(area: Area): boolean {
  return boardHolds(useBoardReads({ area, view: useArea(area.id) }));
}

function useArrived(shelves: BoardShelves, reads: BoardReads): ReadonlySet<string> {
  const runningNow = shelves.underWay
    .flatMap((one) => (one.session ? [one.session] : []))
    .join(" ");
  const [last, setLast] = useState(runningNow);
  const [ended, setEnded] = useState<ReadonlySet<string>>(new Set());
  if (last !== runningNow) {
    const still = new Set(runningNow.split(" "));
    setEnded(new Set(last.split(" ").filter((chat) => chat && !still.has(chat))));
    setLast(runningNow);
  }
  return new Set(
    reads.documents.flatMap((doc) => (doc.session && ended.has(doc.session) ? [doc.id] : [])),
  );
}

export function AreaBoard(props: AreaBoardProps) {
  const reads = useBoardReads(props);
  const shelves = boardShelves(reads);
  const arrived = useArrived(shelves, reads);
  const offline = useReachNow() === "offline";
  if (boardCount(shelves) === 0) return null;
  return <BoardView reads={reads} shelves={shelves} offline={offline} arrived={arrived} />;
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
