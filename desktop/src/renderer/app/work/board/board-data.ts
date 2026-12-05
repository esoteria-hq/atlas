// What the board shows, from what the window reads: pure, so tests can feed it.
import type { ArtifactView, CampaignView, RolodexPageEntry } from "../../../../contract/generated";
import type { Connector } from "../../../api/connectors";
import type { DocSummary } from "../../../api/documents";
import { chatOf } from "../../../api/published-files";
import type { Meeting } from "../../../api/meetings";
import type { Need } from "../../../api/needs";
import type { Routine } from "../../../api/routines";
import { connectorCategory } from "../../connectors";
import { type Piece, pieceKindOf, piecesFrom } from "../../make";
import type { AddedHere } from "../added-here";
import type { AreaMoney } from "../area-money";
import type { Area, AreaId } from "../areas";
import { type StartedHere, startedChats } from "../started-here";
import { campaignsUnderWay } from "./CampaignTile";
import { balancesOf, type Figure, figuresOf, type FinancePicture } from "./FigureTile";
import { meetingsToday } from "./MeetingTile";
import { type OpenItem, openOrder } from "./OpenRows";
import { newestUnreadFirst, readsOf } from "./reads-of";

export type ShelfKey =
  | "underWay"
  | "campaigns"
  | "lists"
  | "people"
  | "deals"
  | "made"
  | "goingOut"
  | "reads"
  | "channels"
  | "money"
  | "moneyApps"
  | "today"
  | "open"
  | "vendors"
  | "routines";

export const SHELF_ORDER: Readonly<Record<Exclude<AreaId, "make">, readonly ShelfKey[]>> = {
  sales: [
    "today",
    "underWay",
    "routines",
    "campaigns",
    "lists",
    "people",
    "deals",
    "made",
    "reads",
  ],
  marketing: ["underWay", "routines", "made", "goingOut", "reads", "channels"],
  finance: ["underWay", "routines", "money", "moneyApps", "made", "reads"],
  operations: ["underWay", "routines", "today", "open", "vendors", "made", "reads"],
};

export interface RunProgress {
  done: number | null;
  total: number | null;
  step: string | null;
}

export interface BoardReads {
  area: Area;
  now: number;
  /** The starts made on this area's page, newest first. */
  started: readonly StartedHere[];
  /** The chats started on every other area's page: what they made is theirs alone. */
  startedElsewhere: ReadonlySet<string>;
  working: ReadonlySet<string>;
  /** How far each working chat has got, when its task says; absent for most. */
  progress?: ReadonlyMap<string, RunProgress>;
  /** The routines added from this area's page, newest first. */
  added?: readonly AddedHere[];
  /** The user's routines (`routine.list`); empty until read. */
  routines?: readonly Routine[];
  campaigns: readonly CampaignView[];
  files: readonly ArtifactView[];
  documents: readonly DocSummary[];
  /** The user's today as Documents says it, YYYY-MM-DD. */
  today: string;
  /** The Rolodex's rows: its lists' first `BOARD_ROWS` and the people today's meetings are. */
  pages: readonly RolodexPageEntry[];
  /** How many the pipeline and the vendors hold in all, past the rows read. */
  listed?: { pipeline: number; vendors: number };
  /** The area's connectors, connected (a stopped one included) and not. */
  connected: readonly Connector[];
  notConnected: readonly Connector[];
  money: AreaMoney | null;
  /** The day's meetings; null with the calendar off. */
  meetings: readonly Meeting[] | null;
  going: readonly Need[];
  /** Open items; null until `open_item.list` answers. */
  open: readonly OpenItem[] | null;
  /** The money picture; null until `finance.picture` answers. */
  picture: FinancePicture | null;
}

export type StagedEntry = RolodexPageEntry & {
  open_deal: NonNullable<RolodexPageEntry["open_deal"]> & { stage: string; close?: string | null };
};

export interface BoardShelves {
  underWay: StartedHere[];
  campaigns: CampaignView[];
  lists: Piece[];
  people: RolodexPageEntry[];
  deals: StagedEntry[];
  made: Piece[];
  goingOut: Need[];
  reads: DocSummary[];
  channels: Connector[];
  money: Figure[];
  moneyApps: Connector[];
  today: Meeting[];
  open: OpenItem[];
  vendors: RolodexPageEntry[];
  routines: Routine[];
}

/** Chats whose files are this area's: its campaigns' on Sales, and those started on its page. */
export function chatsOf(reads: Pick<BoardReads, "area" | "campaigns" | "started">): Set<string> {
  const chats = new Set(startedChats(reads.started));
  if (reads.area.id === "sales") for (const c of reads.campaigns) chats.add(c.session_id);
  return chats;
}

const WRITTEN: ReadonlySet<string> = new Set(["doc", "markdown", "text", "pdf"]);

const SHEET_NAME = /\.(xlsx?|xlsm|ods|numbers|csv|tsv)$/i;
export const isSheetFile = (file: Pick<ArtifactView, "name">): boolean =>
  SHEET_NAME.test(file.name);

export const isWritten = (file: Pick<ArtifactView, "kind" | "name">): boolean =>
  WRITTEN.has(file.kind) && !isSheetFile(file);

const pieceOf = (file: ArtifactView, kind: Piece["kind"]): Piece => ({
  id: file.id,
  kind,
  versions: [file],
  made: null,
  at: file.created_at * 1000,
});

/** The files placed on this area as pieces: a sheet to `Lists`, the rest to `Made`, but a written
 * document this area reads, which is a `Reads` tile. */
export function piecesOf(
  reads: Pick<BoardReads, "area" | "campaigns" | "started" | "files">,
  readFiles: ReadonlySet<string> = new Set(),
): { lists: Piece[]; made: Piece[] } {
  const chats = chatsOf(reads);
  const mine = reads.files.filter(
    (file) => chats.has(chatOf(file)) && !(isWritten(file) && readFiles.has(file.id)),
  );
  const sheets = mine.filter(isSheetFile).map((file) => pieceOf(file, "sheet"));
  const rest = mine.filter((file) => !isSheetFile(file));
  const pieces = piecesFrom(rest, []);
  const unshown = rest
    .filter((file) => isWritten(file) && !pieceKindOf(file))
    .map((file) => pieceOf(file, "document"));
  const all = [...sheets, ...pieces, ...unshown].sort((a, b) => b.at - a.at);
  return {
    lists: all.filter((piece) => piece.kind === "sheet"),
    made: all.filter((piece) => piece.kind !== "sheet"),
  };
}

const PIPELINE_TABS: ReadonlySet<string> = new Set(["prospects", "clients"]);
const dealOf = (entry: RolodexPageEntry) => entry.open_deal?.amount ?? 0;
const newer = (a: RolodexPageEntry, b: RolodexPageEntry) => b.updated.localeCompare(a.updated);

/** Sales' people who wait, are owed or have a deal: waiting first, then larger deal, then newer. */
export function peopleOf(pages: readonly RolodexPageEntry[]): RolodexPageEntry[] {
  return pages
    .filter(
      (p) =>
        p.kind === "person" &&
        PIPELINE_TABS.has(p.tab ?? "") &&
        (p.waiting_on_user || p.user_owes > 0 || p.open_deal !== null),
    )
    .sort(
      (a, b) =>
        Number(b.waiting_on_user || b.user_owes > 0) -
          Number(a.waiting_on_user || a.user_owes > 0) ||
        dealOf(b) - dealOf(a) ||
        newer(a, b),
    );
}

/** Operations' vendors, people or companies: those the user owes first, then the newer page. */
export function vendorsOf(pages: readonly RolodexPageEntry[]): RolodexPageEntry[] {
  return pages
    .filter((p) => p.tab === "vendors")
    .sort((a, b) => Number(b.user_owes > 0) - Number(a.user_owes > 0) || newer(a, b));
}

export function dealsOf(pages: readonly RolodexPageEntry[]): StagedEntry[] {
  return pages
    .filter((p): p is StagedEntry => {
      const stage: unknown = p.open_deal ? Reflect.get(p.open_deal, "stage") : undefined;
      return typeof stage === "string" && stage.trim() !== "";
    })
    .sort((a, b) => a.open_deal.stage.localeCompare(b.open_deal.stage) || dealOf(b) - dealOf(a));
}

function readsFor(reads: BoardReads): DocSummary[] {
  const here = chatsOf(reads);
  const elsewhere = new Set(reads.startedElsewhere);
  if (reads.area.id !== "sales") for (const c of reads.campaigns) elsewhere.add(c.session_id);
  for (const chat of here) elsewhere.delete(chat);
  const placed = readsOf(reads.area, reads.documents, { here, elsewhere });
  if (reads.area.id !== "operations") return placed;
  const isBrief = (doc: DocSummary) => doc.kind === "pre" && doc.forDate === reads.today;
  const briefs = reads.documents.filter(isBrief).sort(newestUnreadFirst);
  return [...briefs, ...placed.filter((doc) => !isBrief(doc))];
}

/** Whether one on the meeting is a prospect or client on the Rolodex, by name or address. */
export function withPipeline(m: Pick<Meeting, "attendees">, pages: readonly RolodexPageEntry[]) {
  const fold = (words: string) => words.trim().toLowerCase();
  const known = new Set(
    pages
      .filter((p) => PIPELINE_TABS.has(p.tab ?? ""))
      .flatMap((p) => [fold(p.name), ...p.emails.map(fold)]),
  );
  return m.attendees.some((one) => known.has(fold(one)));
}

const folded = (name: string) => name.trim().toLowerCase().replace(/\s+/g, " ");

/** Matched by the built-in they turn on, else by name; newest first; unmatched draw nothing. */
export function routinesOf(added: readonly AddedHere[], routines: readonly Routine[]): Routine[] {
  const placed: Routine[] = [];
  for (const record of added) {
    const routine = routines.find((r) =>
      record.turnsOn ? r.id === record.turnsOn : folded(r.name) === folded(record.name),
    );
    if (routine && !placed.includes(routine)) placed.push(routine);
  }
  return placed;
}

const ofCategory = (apps: readonly Connector[], category: string) =>
  apps.filter((app) => connectorCategory(app) === category);

const whyFirst = (apps: readonly Connector[]) =>
  [...apps].sort((a, b) => Number(!!b.why) - Number(!!a.why));

function channelsOf(reads: Pick<BoardReads, "connected" | "notConnected">): Connector[] {
  const on = ofCategory(reads.connected, "marketing");
  return on.length > 0 ? on : whyFirst(ofCategory(reads.notConnected, "marketing"));
}

/** Every shelf's things for `reads.area`; the shelves the area does not hold are empty. */
export function boardShelves(reads: BoardReads): BoardShelves {
  const order: readonly ShelfKey[] = reads.area.id === "make" ? [] : SHELF_ORDER[reads.area.id];
  const holds = (key: ShelfKey) => order.includes(key);
  const placedReads = holds("reads") ? readsFor(reads) : [];
  const readFiles = new Set(placedReads.flatMap((doc) => (doc.file ? [doc.file] : [])));
  const pieces = piecesOf(reads, readFiles);
  const lists = holds("lists") ? pieces.lists : [];
  const made = (holds("lists") ? pieces.made : [...pieces.made, ...pieces.lists]).sort(
    (a, b) => Number(b.kind === "picture") - Number(a.kind === "picture") || b.at - a.at,
  );
  const shown = new Set(
    [...(holds("lists") ? lists : []), ...(holds("made") ? made : [])].flatMap((piece) =>
      piece.versions.map((file) => file.id),
    ),
  );
  const moneyApps = ofCategory(reads.connected, "finance");
  return {
    underWay: holds("underWay")
      ? reads.started.filter((one) => !!one.session && reads.working.has(one.session))
      : [],
    campaigns: holds("campaigns") ? campaignsUnderWay(reads.campaigns) : [],
    lists: holds("lists") ? lists : [],
    people: holds("people") ? peopleOf(reads.pages) : [],
    deals: holds("deals") ? dealsOf(reads.pages) : [],
    made: holds("made") ? made : [],
    goingOut: holds("goingOut") ? [...reads.going].sort((a, b) => a.at - b.at) : [],
    reads: placedReads.filter((doc) => !doc.file || !shown.has(doc.file)),
    channels: holds("channels") ? channelsOf(reads) : [],
    money: holds("money") ? [...figuresOf(reads.money), ...balancesOf(reads.picture)] : [],
    moneyApps: holds("moneyApps")
      ? moneyApps.length > 0
        ? moneyApps
        : whyFirst(ofCategory(reads.notConnected, "finance"))
      : [],
    today:
      holds("today") && reads.meetings
        ? meetingsToday(reads.meetings, reads.now).filter(
            (m) => reads.area.id !== "sales" || withPipeline(m, reads.pages),
          )
        : [],
    open: holds("open") && reads.open ? openOrder(reads.open) : [],
    vendors: holds("vendors") ? vendorsOf(reads.pages) : [],
    routines: holds("routines") ? routinesOf(reads.added ?? [], reads.routines ?? []) : [],
  };
}

export function boardCount(shelves: BoardShelves): number {
  const all: readonly (readonly unknown[])[] = Object.values(shelves);
  return all.reduce((sum, things) => sum + things.length, 0);
}

export const boardHolds = (reads: BoardReads): boolean => boardCount(boardShelves(reads)) > 0;

export interface BoardProps {
  reads: BoardReads;
  shelves: BoardShelves;
  offline: boolean;
  arrived: ReadonlySet<string>;
}
