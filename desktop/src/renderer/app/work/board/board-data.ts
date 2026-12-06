// What the board shows, from what the window reads (FIX-SPEC-AREAS 6 and 9): pure, so the tests can
// feed it. Each shelf's things, in its order; a shelf with nothing is drawn nowhere. What only a
// read of its own feeds (`Still open`, the money picture, RULINGS-AREAS S-5) arrives here as null
// and draws nothing until its read answers.
import type {
  ArtifactView,
  CampaignView,
  OpenDeal,
  OpenItemView,
  ProspectListView,
  RolodexPageEntry,
  SessionListEntry,
} from "../../../../contract/generated";
import type { Connector } from "../../../api/connectors";
import type { DocSummary } from "../../../api/documents";
import type { Meeting } from "../../../api/meetings";
import type { Need } from "../../../api/needs";
import type { OpenItems } from "../../../api/open-items";
import type { Routine } from "../../../api/routines";
import { connectorCategory } from "../../connectors";
import { type Piece, pieceKindOf, piecesFrom } from "../../make";
import { daysGoneQuiet } from "../../rolodex";
import type { AddedHere } from "../added-here";
import type { AreaMoney } from "../area-money";
import type { Area, AreaId } from "../areas";
import { campaignsUnderWay } from "./CampaignTile";
import { type Figure, figuresOf, type PictureRead, picturesOf } from "./FigureTile";
import { meetingsToday } from "./meetings";
import { newestUnreadFirst, readsOf } from "./reads-of";

/** Every shelf a board can hold. */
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

/** Each area's shelves, in order (RULINGS-AREAS S-9 as S-23 restates it: Sales ends with `Reads`;
 * `Deals` after `People`; A-R25: Sales leads with `Today`; A-R29: `Routines` after
 * `Under way` on every area). */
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

/** How far a running start has got, when the engine sends it (A-R34; V66, V29): read defensively. */
export interface RunProgress {
  done: number | null;
  total: number | null;
  step: string | null;
}

/** A chat the engine says is this area's, as the chat list sends it. */
export type AreaChat = Pick<SessionListEntry, "id" | "title" | "preview">;

/** What the board reads, from the window's queries. */
export interface BoardReads {
  area: Area;
  now: number;
  /** The user's time zone, whose calendar quiet days are counted on; absent until read, when this
   * computer's clock stands in. */
  zone?: string | undefined;
  /** The chats the engine says are this area's (`session.list`'s `area`), newest first. */
  chats: readonly AreaChat[];
  /** The chats whose work goes on now. */
  working: ReadonlySet<string>;
  /** How far each working chat has got, when its task says (A-R34); absent for most. */
  progress?: ReadonlyMap<string, RunProgress>;
  /** The routines added from this area's page (A-R29), newest first. */
  added?: readonly AddedHere[];
  /** The user's routines (`routine.list`); empty until read. */
  routines?: readonly Routine[];
  campaigns: readonly CampaignView[];
  /** Every published file. */
  files: readonly ArtifactView[];
  documents: readonly DocSummary[];
  /** The user's today as Documents says it, YYYY-MM-DD. */
  today: string;
  /** The Rolodex's rows the board draws: its lists' first rows (`BOARD_ROWS` each) and the people
   * today's meetings are. */
  pages: readonly RolodexPageEntry[];
  /** How many the pipeline and the vendors hold in all, past the rows read. */
  listed?: { pipeline: number; vendors: number };
  /** The area's connectors, connected (a stopped one included) and not. */
  connected: readonly Connector[];
  notConnected: readonly Connector[];
  money: AreaMoney | null;
  /** The day's meetings; null with the calendar off. */
  meetings: readonly Meeting[] | null;
  /** Cards waiting on a yes that publish or send, filed under this area by the engine. */
  going: readonly Need[];
  /** Atlas's open items, its first page of them and how many in all (`open_item.list`); null
   * until it answers, and on every page but Operations'. */
  open: OpenItems | null;
  /** Finance's money picture (`finance.picture`); null where it is not asked: off Finance, or with
   * no money app connected. */
  picture: PictureRead | null;
  /** The lists Atlas fills, newest first (`prospect_list.list`); null until it answers or when it
   * fails. */
  prospectLists: readonly ProspectListView[] | null;
}

/** One open deal on Sales' Deals table: the deal as `rolodex.pages` sends it, the row of the
 * person on it the user was last in touch with, and how many days it has gone quiet (null while
 * it has not). */
export interface DealRow {
  /** Its company and name: a deal several people carry is one row. */
  key: string;
  deal: OpenDeal;
  entry: RolodexPageEntry;
  quiet: number | null;
}

/** The board's things, shelf by shelf. */
export interface BoardShelves {
  underWay: AreaChat[];
  campaigns: CampaignView[];
  /** The lists Atlas fills, drawn first in `Lists`. */
  prospectLists: ProspectListView[];
  /** The sheets Atlas published, drawn in `Lists` after the lists it fills. */
  lists: Piece[];
  people: RolodexPageEntry[];
  deals: DealRow[];
  made: Piece[];
  goingOut: Need[];
  reads: DocSummary[];
  channels: Connector[];
  money: Figure[];
  moneyApps: Connector[];
  today: Meeting[];
  open: OpenItemView[];
  vendors: RolodexPageEntry[];
  routines: Routine[];
}

/** A file Atlas wrote to be read: a `.doc.md`, a text document, a PDF (RULINGS-AREAS S-22). */
const WRITTEN: ReadonlySet<string> = new Set(["doc", "markdown", "text", "pdf"]);

/** A spreadsheet, by its name (live run F1, RULINGS-AREAS S-27 (3)): a workbook, or a CSV or TSV,
 * which the engine keeps as a text file and Make's gallery leaves out. Always a List tile (S-23),
 * never a read; Make's own `pieceKindOf` is not touched. */
const SHEET_NAME = /\.(xlsx?|xlsm|ods|numbers|csv|tsv)$/i;
export const isSheetFile = (file: Pick<ArtifactView, "name">): boolean =>
  SHEET_NAME.test(file.name);

export const isWritten = (file: Pick<ArtifactView, "kind" | "name">): boolean =>
  WRITTEN.has(file.kind) && !isSheetFile(file);

/** One file as a piece of its own, for a kind Make's gallery leaves out. */
const pieceOf = (file: ArtifactView, kind: Piece["kind"]): Piece => ({
  id: file.id,
  kind,
  versions: [file],
  made: null,
  at: file.created_at * 1000,
});

/** The files placed on this area, as pieces (RULINGS-AREAS S-22): a sheet goes to `Lists`; a written
 * document whose document row this area reads (`readFiles`, by `file_id`) goes to neither, since it
 * is a `Reads` tile; a written document with no such row goes to `Made` once, as Make's cover; every
 * other kind (picture, deck, canvas, video, other) goes to `Made`, even when `document.list` returns
 * it. Nothing is on the page twice: `boardShelves` drops a read whose file is a piece. */
export function piecesOf(
  reads: Pick<BoardReads, "area" | "files">,
  readFiles: ReadonlySet<string> = new Set(),
): { lists: Piece[]; made: Piece[] } {
  const mine = reads.files.filter(
    (file) => file.area === reads.area.id && !(isWritten(file) && readFiles.has(file.id)),
  );
  // A sheet is a sheet whatever kind the engine gives it (a CSV comes as text).
  const sheets = mine.filter(isSheetFile).map((file) => pieceOf(file, "sheet"));
  const rest = mine.filter((file) => !isSheetFile(file));
  const pieces = piecesFrom(rest, []);
  // Make's gallery leaves markdown and text out; a written one with no read is still drawn, once,
  // as a document's cover.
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

/** Sales' people: prospects and clients who wait on the user, are owed something or have an open
 * deal; waiting first, then the larger deal, then the newer page. */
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

/** Sales' deals: each prospect's or client's open deal once, named by whoever on it was in touch
 * last; the deals gone quiet first, longest quiet first, then the larger. */
export function dealsOf(
  pages: readonly RolodexPageEntry[],
  now: number,
  zone: string | undefined,
): DealRow[] {
  const rows = new Map<string, DealRow>();
  for (const entry of pages) {
    const deal = entry.open_deal;
    if (!deal || entry.kind !== "person" || !PIPELINE_TABS.has(entry.tab ?? "")) continue;
    const key = `${entry.company ?? entry.path}#${deal.name}`;
    const lastOnIt = (one: RolodexPageEntry) => one.last_touch === deal.last_touch;
    const held = rows.get(key);
    if (!held || (lastOnIt(entry) && !lastOnIt(held.entry)))
      rows.set(key, { key, deal, entry, quiet: daysGoneQuiet(deal.last_touch, now, zone) });
  }
  return [...rows.values()].sort(
    (a, b) => (b.quiet ?? -1) - (a.quiet ?? -1) || b.deal.amount - a.deal.amount,
  );
}

/** Operations' reads also hold today's meeting briefs, and lead with them (A-R23): what Atlas
 * wrote unasked for the day comes first, then the rest newest first. */
function readsFor(reads: BoardReads): DocSummary[] {
  const placed = readsOf(reads.area, reads.documents);
  if (reads.area.id !== "operations") return placed;
  const isBrief = (doc: DocSummary) => doc.kind === "pre" && doc.forDate === reads.today;
  const briefs = reads.documents.filter(isBrief).sort(newestUnreadFirst);
  return [...briefs, ...placed.filter((doc) => !isBrief(doc))];
}

/** Whether one on the meeting is a prospect or client on the Rolodex, by name or address (A-R25). */
export function withPipeline(m: Pick<Meeting, "attendees">, pages: readonly RolodexPageEntry[]) {
  const fold = (words: string) => words.trim().toLowerCase();
  const known = new Set(
    pages
      .filter((p) => PIPELINE_TABS.has(p.tab ?? ""))
      .flatMap((p) => [fold(p.name), ...p.emails.map(fold)]),
  );
  return m.attendees.some((one) => known.has(fold(one)));
}

/** A name folded for matching: case and spaces. */
const folded = (name: string) => name.trim().toLowerCase().replace(/\s+/g, " ");

/** The routines added from this area (A-R29): matched by the built-in they turn on, else by name;
 * newest added first; a record with no routine draws nothing. */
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

export const ofCategory = (apps: readonly Connector[], category: string) =>
  apps.filter((app) => connectorCategory(app) === category);

/** Apps offered to connect, those the engine says why to connect first, else in their order. */
const whyFirst = (apps: readonly Connector[]) =>
  [...apps].sort((a, b) => Number(!!b.why) - Number(!!a.why));

/** Marketing's channels: the connected marketing apps, else the offered ones as connect tiles. */
function channelsOf(reads: Pick<BoardReads, "connected" | "notConnected">): Connector[] {
  const on = ofCategory(reads.connected, "marketing");
  return on.length > 0 ? on : whyFirst(ofCategory(reads.notConnected, "marketing"));
}

/** Every shelf's things for `reads.area`; the shelves the area does not hold are empty. */
export function boardShelves(reads: BoardReads): BoardShelves {
  const order: readonly ShelfKey[] = reads.area.id === "make" ? [] : SHELF_ORDER[reads.area.id];
  const holds = (key: ShelfKey) => order.includes(key);
  // The reads this area draws, before pieces: a written document with a row is read, not made.
  const placedReads = holds("reads") ? readsFor(reads) : [];
  const readFiles = new Set(placedReads.flatMap((doc) => (doc.file ? [doc.file] : [])));
  const pieces = piecesOf(reads, readFiles);
  // A sheet is always drawn as a List tile (S-23): in `Lists` where the area draws it, else among
  // `Made`'s pieces. It is never a read and never left off the page.
  const lists = holds("lists") ? pieces.lists : [];
  // Pictures first, then newest (A-R37).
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
    underWay: holds("underWay") ? reads.chats.filter((chat) => reads.working.has(chat.id)) : [],
    campaigns: holds("campaigns") ? campaignsUnderWay(reads.campaigns) : [],
    prospectLists: holds("lists") ? [...(reads.prospectLists ?? [])] : [],
    lists: holds("lists") ? lists : [],
    people: holds("people") ? peopleOf(reads.pages) : [],
    deals: holds("deals") ? dealsOf(reads.pages, reads.now, reads.zone) : [],
    made: holds("made") ? made : [],
    goingOut: holds("goingOut") ? [...reads.going].sort((a, b) => a.at - b.at) : [],
    // A deck or a sheet the engine also lists as a document is shown once, as its piece.
    reads: placedReads.filter((doc) => !doc.file || !shown.has(doc.file)),
    // With no channel connected, the marketing apps offered lead it as connect tiles (A-R38).
    channels: holds("channels") ? channelsOf(reads) : [],
    money: holds("money") ? [...picturesOf(reads.picture), ...figuresOf(reads.money)] : [],
    // With no money app connected, the not-connected ones lead the shelf as connect tiles (7).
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
    open: holds("open") && reads.open ? reads.open.items : [],
    vendors: holds("vendors") ? vendorsOf(reads.pages) : [],
    routines: holds("routines") ? routinesOf(reads.added ?? [], reads.routines ?? []) : [],
  };
}

/** How many things the board draws: what the page counts for day one (A-R4). */
export function boardCount(shelves: BoardShelves): number {
  const all: readonly (readonly unknown[])[] = Object.values(shelves);
  return all.reduce((sum, things) => sum + things.length, 0);
}

/** The shelves the area page draws outside the board: `Under way` over it, and in the page's right
 * column the area's day or apps and its routines. */
export const OFF_BOARD = ["underWay", "today", "channels", "moneyApps", "routines"] as const;

/** How many tiles the board itself draws: every shelf but those the page draws elsewhere. */
export function onBoardCount(shelves: BoardShelves): number {
  return boardCount(shelves) - OFF_BOARD.reduce((sum, key) => sum + shelves[key].length, 0);
}

/** Whether the board holds any tile (A-R23). An app offered but not connected is an invitation, not
 * the user's work: day one offers it in `Start something` instead. */
export function boardHolds(reads: BoardReads): boolean {
  const shelves = boardShelves(reads);
  const offered = [...shelves.channels, ...shelves.moneyApps].filter((app) => app.status === "off");
  return boardCount(shelves) - offered.length > 0;
}

/** What each area's board is drawn from. */
export interface BoardProps {
  reads: BoardReads;
  shelves: BoardShelves;
  offline: boolean;
  /** Reads whose work ended a moment ago: they open into their place. */
  arrived: ReadonlySet<string>;
}
