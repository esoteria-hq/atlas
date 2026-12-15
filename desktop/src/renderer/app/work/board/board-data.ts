// What the board shows, from what the window reads: pure, so the tests can feed it. Each shelf's
// things, in its order; a shelf with nothing is drawn nowhere. What only a read of its own feeds
// (`Still open`, the money picture) arrives here as null and draws nothing until its read answers.
import type {
  ArtifactView,
  CampaignView,
  OpenDeal,
  OpenItemView,
  ProspectListView,
  RolodexPageEntry,
  SalesCampaignsHealth,
  SalesSummary,
  SessionListEntry,
  TaskProgressTone,
} from "../../../../contract/generated";
import type { Connector } from "../../../api/connectors";
import type { DocSummary } from "../../../api/documents";
import type { CalendarMeeting } from "../../../api/meetings";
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

/** Each area's shelves, in order: Sales leads with `Today`, has `Deals` after `People` and ends
 * with `Reads`; `Routines` comes after `Under way` on every area. */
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
  connectors?: readonly string[];
  tone?: TaskProgressTone;
  metricLabel?: string | null;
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
  meetings: readonly CalendarMeeting[] | null;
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
  today: CalendarMeeting[];
  open: OpenItemView[];
  vendors: RolodexPageEntry[];
  routines: Routine[];
}

/** A file Atlas wrote to be read: a `.doc.md`, a text document, a PDF. */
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
  reads: Pick<BoardReads, "area" | "files">,
  readFiles: ReadonlySet<string> = new Set(),
): { lists: Piece[]; made: Piece[] } {
  const mine = reads.files.filter(
    (file) => file.area === reads.area.id && !(isWritten(file) && readFiles.has(file.id)),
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

function readsFor(reads: BoardReads): DocSummary[] {
  const placed = readsOf(reads.area, reads.documents);
  if (reads.area.id !== "operations") return placed;
  const isBrief = (doc: DocSummary) => doc.kind === "pre" && doc.forDate === reads.today;
  const briefs = reads.documents.filter(isBrief).sort(newestUnreadFirst);
  return [...briefs, ...placed.filter((doc) => !isBrief(doc))];
}

/** Whether one on the meeting is a prospect or client on the Rolodex, by name or address. */
export function withPipeline(
  m: Pick<CalendarMeeting, "attendees">,
  pages: readonly RolodexPageEntry[],
) {
  const fold = (words: string) => words.trim().toLowerCase();
  const known = new Set(
    pages.flatMap((p) =>
      PIPELINE_TABS.has(p.tab ?? "") ? [fold(p.name), ...p.emails.map(fold)] : [],
    ),
  );
  return m.attendees.some((one) => known.has(fold(one)));
}

const folded = (name: string) => name.trim().toLowerCase().replace(/\s+/g, " ");

/** Routines placed in `areaId`: first those matched by an added-here record (by the built-in it
 * turns on, else by name, newest first), then any routine the engine filed under `areaId`. */
export function routinesOf(
  added: readonly AddedHere[],
  routines: readonly Routine[],
  areaId?: AreaId,
): Routine[] {
  const placed: Routine[] = [];
  for (const record of added) {
    const routine = routines.find((r) =>
      record.turnsOn ? r.id === record.turnsOn : folded(r.name) === folded(record.name),
    );
    if (routine && !placed.includes(routine)) placed.push(routine);
  }
  if (areaId) {
    for (const routine of routines) {
      if (routine.display?.area === areaId && !placed.includes(routine)) placed.push(routine);
    }
  }
  return placed;
}

export const ofCategory = (apps: readonly Connector[], category: string) =>
  apps.filter((app) => connectorCategory(app) === category);

const whyFirst = (apps: readonly Connector[]) =>
  [...apps].sort((a, b) => Number(!!b.copy?.why) - Number(!!a.copy?.why));

function channelsOf(reads: Pick<BoardReads, "connected" | "notConnected">): Connector[] {
  const on = ofCategory(reads.connected, "marketing");
  return on.length > 0 ? on : whyFirst(ofCategory(reads.notConnected, "marketing"));
}

/** Every shelf's things for `reads.area`; the shelves the area does not hold are empty. */
export function boardShelves(reads: BoardReads): BoardShelves {
  const order: readonly ShelfKey[] = reads.area.id === "make" ? [] : SHELF_ORDER[reads.area.id];
  const holds = (key: ShelfKey) => order.includes(key);
  const placedReads = holds("reads") ? readsFor(reads) : [];
  const readFiles = new Set(
    placedReads.flatMap((doc) => (doc.attachment?.file ? [doc.attachment.file] : [])),
  );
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
    underWay: holds("underWay") ? reads.chats.filter((chat) => reads.working.has(chat.id)) : [],
    campaigns: holds("campaigns") ? campaignsUnderWay(reads.campaigns) : [],
    prospectLists: holds("lists") ? [...(reads.prospectLists ?? [])] : [],
    lists: holds("lists") ? lists : [],
    people: holds("people") ? peopleOf(reads.pages) : [],
    deals: holds("deals") ? dealsOf(reads.pages, reads.now, reads.zone) : [],
    made: holds("made") ? made : [],
    goingOut: holds("goingOut") ? [...reads.going].sort((a, b) => a.at - b.at) : [],
    reads: placedReads.filter((doc) => !doc.attachment?.file || !shown.has(doc.attachment.file)),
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
    routines: holds("routines")
      ? routinesOf(reads.added ?? [], reads.routines ?? [], reads.area.id)
      : [],
  };
}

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

/** Whether Sales has live command-center analytics worth drawing on the board. */
export function hasSalesAnalytics(
  areaId: AreaId,
  summary: SalesSummary | null,
  health: SalesCampaignsHealth | null,
): boolean {
  if (areaId !== "sales") return false;
  if (
    summary &&
    ((summary.currencies ?? []).some((c) => c.open_deal_count > 0) ||
      (summary.active_campaigns ?? 0) > 0 ||
      (summary.replies_booked ?? 0) > 0 ||
      summary.enrichment !== null ||
      (summary.sequence_guard ?? []).length > 0)
  )
    return true;
  return Boolean(
    health && ((health.trajectory ?? []).length > 0 || (health.deliverability.total_sent ?? 0) > 0),
  );
}

/** Whether the board holds any tile. An app offered but not connected is an invitation, not
 * the user's work: day one offers it in `Start something` instead. */
export function boardHolds(reads: BoardReads): boolean {
  const shelves = boardShelves(reads);
  const offered = [...shelves.channels, ...shelves.moneyApps].filter((app) => app.status === "off");
  return boardCount(shelves) - offered.length > 0;
}

export interface BoardProps {
  reads: BoardReads;
  shelves: BoardShelves;
  offline: boolean;
  arrived: ReadonlySet<string>;
  salesSummary?: SalesSummary | null;
  salesHealth?: SalesCampaignsHealth | null;
}
