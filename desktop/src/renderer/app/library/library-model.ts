// Unified Library data model: combines Documents briefs/reports, published Make artifacts, apps,
// and external links into one searchable, filterable, shelved view.
import type { ArtifactView, CodingJobCard } from "../../../contract/generated";
import type { DocSummary } from "../../api/documents";
import { chatOf } from "../../api/published-files";
import type { IconName } from "../../components/icon";
import { type DayNamed, dayNamed, inWeek, monthNamed } from "../../lib/shelf-days";
import { dayKeyIn } from "../../lib/time";
import { docIcon, headingOf, kindName, topLine } from "../documents";
import { sizeOf } from "../files/file-words";
import {
  KIND_MARK,
  PIECE_KIND_WORD,
  type Piece,
  type Project,
  type Source,
  pieceKindOf,
  projectsOf,
  siteFileIds,
  titleOf,
} from "../make";

type PieceTab = "docs" | "decks" | "sheets" | "pictures" | "canvases" | "media" | "files";
export type UnifiedLibraryTab = "all" | "briefs" | "apps" | PieceTab;

export const UNIFIED_LIBRARY_TABS: readonly { key: UnifiedLibraryTab; label: string }[] = [
  { key: "all", label: "All" },
  { key: "briefs", label: "Briefs" },
  { key: "docs", label: "Documents" },
  { key: "decks", label: "Decks" },
  { key: "sheets", label: "Sheets" },
  { key: "pictures", label: "Pictures" },
  { key: "canvases", label: "Canvases" },
  { key: "apps", label: "Apps" },
  { key: "media", label: "Video & audio" },
  { key: "files", label: "Files & links" },
];

export const isLibraryTab = (key: string | null | undefined): key is UnifiedLibraryTab =>
  UNIFIED_LIBRARY_TABS.some((tab) => tab.key === key);

interface Creatable {
  kind: string;
  label: string;
  icon: IconName;
}

/** What Create starts, each named as Make names it. */
export const CREATE: readonly Creatable[] = [
  ...(["document", "deck", "sheet", "canvas", "picture"] as const).map((kind) => ({
    kind,
    label: PIECE_KIND_WORD[kind],
    icon: KIND_MARK[kind],
  })),
  { kind: "site", label: "App", icon: "browser" },
];

export const LIBRARY_PAGE_SIZE = 24;

export type UnifiedLibraryItem =
  | {
      kind: "brief";
      id: string;
      tab: "briefs";
      doc: DocSummary;
      title: string;
      subtitle: string;
      kindLabel: string;
      icon: IconName;
      unread: boolean;
      searchText: string;
      at: number;
    }
  | {
      kind: "piece";
      id: string;
      tab: PieceTab;
      piece: Piece;
      title: string;
      subtitle: string;
      kindLabel: string;
      icon: IconName;
      searchText: string;
      at: number;
      area: ArtifactView["area"];
      size: number;
      /** The document it is in Documents, while the user hasn't read it. */
      unreadAs: string | null;
    }
  | {
      kind: "app";
      id: string;
      tab: "apps";
      siteName: string;
      project: Project;
      title: string;
      subtitle: string;
      kindLabel: string;
      icon: IconName;
      searchText: string;
      at: number;
    }
  | {
      kind: "link";
      id: string;
      tab: "files";
      url: string;
      domain: string;
      title: string;
      subtitle: string;
      kindLabel: string;
      icon: IconName;
      searchText: string;
      at: number;
    };

export interface LibraryShelf {
  key: string;
  label: string;
  /** What its leaf says; none for a stretch of many days. */
  leaf: DayNamed["leaf"] | null;
  items: UnifiedLibraryItem[];
}

const HTTP_URL = /^https?:\/\/\S+$/i;
const LINK_FILE = /\.(url|webloc)$/i;

const TAB_OF: Readonly<Record<Piece["kind"], PieceTab>> = {
  document: "docs",
  deck: "decks",
  sheet: "sheets",
  picture: "pictures",
  canvas: "canvases",
  video: "media",
  audio: "media",
  other: "files",
};

function linkUrlOf(file: ArtifactView): string | null {
  const drive = file.drive_file;
  if (drive) {
    if (typeof drive.link === "string" && drive.link.trim()) return drive.link.trim();
    for (const key of ["web_view_link", "url"] as const) {
      const value: unknown = Reflect.get(drive, key);
      if (typeof value === "string" && value.trim()) return value.trim();
    }
  }
  const source = file.source_path?.trim();
  if (source && HTTP_URL.test(source)) return source;
  return null;
}

function isLinkOnly(file: ArtifactView, url: string | null): boolean {
  if (!url || file.drive_file) return false;
  return file.media_type === "text/uri-list" || LINK_FILE.test(file.name);
}

function domainOf(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./, "") || url;
  } catch {
    return url;
  }
}

function jobStateLabel(state: CodingJobCard["state"]): string {
  if (state === "working" || state === "starting") return "Building";
  if (state === "waiting") return "Queued";
  if (state === "failed") return "Needs a look";
  return "Ready";
}

function appItemsFrom(jobs: readonly CodingJobCard[]): UnifiedLibraryItem[] {
  return projectsOf(jobs).flatMap((project) => {
    const newest = project.jobs[0];
    if (!newest) return [];
    const { name } = project;
    const status = jobStateLabel(newest.state);
    return {
      kind: "app",
      id: `app:${name}`,
      tab: "apps",
      siteName: name,
      project,
      title: name,
      subtitle: `App · ${status}`,
      kindLabel: "App",
      icon: "browser",
      searchText: `${name} app ${status} ${newest.title}`.toLowerCase(),
      at: (newest.started_at ?? 0) * 1000,
    };
  });
}

function briefItemsFrom(docs: readonly DocSummary[]): UnifiedLibraryItem[] {
  return docs.map((doc) => {
    const title = headingOf(doc);
    const subtitle = topLine(doc);
    const label = kindName(doc);
    const ts = Date.parse(doc.at);
    return {
      kind: "brief",
      id: `brief:${doc.id}`,
      tab: "briefs",
      doc,
      title,
      subtitle,
      kindLabel:
        label === "Morning brief" ? "Brief" : label === "Routine report" ? "Report" : "Brief",
      icon: docIcon(doc),
      unread: doc.readAt === null,
      searchText: `${title} ${subtitle} ${doc.line} brief document report`.toLowerCase(),
      at: Number.isFinite(ts) ? ts : 0,
    };
  });
}

function pieceAndLinkItemsFrom(
  files: readonly ArtifactView[],
  askedFor: ReadonlyMap<string, string>,
  readAs: ReadonlyMap<string, DocSummary>,
): UnifiedLibraryItem[] {
  const grouped = new Map<string, { id: string; kind: Piece["kind"]; versions: ArtifactView[] }>();
  const links: UnifiedLibraryItem[] = [];
  const seenUrls = new Set<string>();

  for (const file of files) {
    if (file.storyboard) continue;
    const url = linkUrlOf(file);
    if (url && !seenUrls.has(url)) {
      seenUrls.add(url);
      const domain = domainOf(url);
      const title = titleOf(file.name) || domain;
      const appLabel = file.drive_file?.app?.trim();
      links.push({
        kind: "link",
        id: `link:${url}`,
        tab: "files",
        url,
        domain,
        title,
        subtitle: appLabel ? `${appLabel} · ${domain}` : domain,
        kindLabel: "Link",
        icon: "link",
        searchText: `${title} ${file.name} ${domain} ${url} ${appLabel ?? ""} link`.toLowerCase(),
        at: (file.created_at ?? 0) * 1000,
      });
    }
    if (isLinkOnly(file, url)) continue;

    const kind: Piece["kind"] = pieceKindOf(file) ?? "other";
    const key = file.version_of ? `of:${file.version_of}` : `${chatOf(file)}/${file.name}`;
    const existing = grouped.get(key);
    if (existing) existing.versions.push(file);
    else grouped.set(key, { id: file.version_of ?? file.id, kind, versions: [file] });
  }

  const pieceItems: UnifiedLibraryItem[] = [...grouped.values()].map((entry) => {
    const versions = [...entry.versions].sort((a, b) => (b.created_at ?? 0) - (a.created_at ?? 0));
    const face = versions[0];
    const at = (face?.created_at ?? 0) * 1000;
    const piece: Piece = {
      id: entry.id,
      kind: entry.kind,
      versions,
      at,
      made: null,
    };
    const label = PIECE_KIND_WORD[entry.kind];
    const size = face?.size ? sizeOf(face.size) : null;
    const driveApp = face?.drive_file?.app || null;
    const subtitle = [driveApp ? `Saved in ${driveApp}` : null, size].filter(Boolean).join(" · ");
    const title = face ? titleOf(face.name) : entry.id;
    return {
      kind: "piece",
      id: `piece:${piece.id}`,
      tab: TAB_OF[entry.kind],
      piece,
      title,
      subtitle: subtitle || "Made by Atlas",
      kindLabel: label,
      icon: KIND_MARK[entry.kind],
      searchText:
        `${title} ${face?.name ?? ""} ${label} ${subtitle} ${(face && askedFor.get(chatOf(face))) ?? ""}`.toLowerCase(),
      at,
      area: face?.area ?? null,
      size: face?.size ?? 0,
      unreadAs:
        versions.map((one) => readAs.get(one.id)).find((doc) => doc?.readAt === null)?.id ?? null,
    };
  });

  return [...pieceItems, ...links];
}

/** What it stands on the shelf as. */
export function sourceOf(item: UnifiedLibraryItem): Source {
  if (item.kind === "brief") return { as: "brief", doc: item.doc };
  if (item.kind === "app") return { as: "app", project: item.project };
  if (item.kind === "link") return { as: "link", domain: item.domain };
  return { as: "file", kind: item.piece.kind, versions: item.piece.versions };
}

/** Which side of its meeting a brief is on: two of one meeting go by one name. */
export const besideMeeting = (item: UnifiedLibraryItem): string | null =>
  item.kind === "brief" &&
  (item.doc.kind === "pre" || item.doc.kind === "post") &&
  !item.doc.meeting?.notAMeeting
    ? kindName(item.doc)
    : null;

/** Whether the user hasn't read it yet. */
export const isUnread = (item: UnifiedLibraryItem): boolean =>
  item.kind === "brief" ? item.unread : item.kind === "piece" && item.unreadAs !== null;

export function buildUnifiedLibrary({
  files,
  docs,
  jobs,
  askedFor = new Map(),
}: {
  files: readonly ArtifactView[];
  docs: readonly DocSummary[];
  jobs: readonly CodingJobCard[];
  /** What the user asked for in Make, by the chat it was asked in: Find reads it too. */
  askedFor?: ReadonlyMap<string, string>;
}): UnifiedLibraryItem[] {
  // An app's own screenshots are its face, not files of their own.
  const apps = siteFileIds(projectsOf(jobs));
  const loose = files.filter((file) => !apps.has(file.id));
  // A file and the document Documents lists it as are one thing on the shelf: a page or a report is
  // the document, any other the file, which keeps the document's unread mark.
  const listed = new Set(loose.map((file) => file.id));
  const twins = docs.filter((doc) => listed.has(doc.attachment?.file ?? ""));
  const asFiles = new Set(twins.filter((doc) => doc.kind === "document" && !doc.attachment?.page));
  const readAs = new Map([...asFiles].map((doc) => [doc.attachment?.file ?? "", doc] as const));
  const asDocs = new Set(
    twins.filter((doc) => !asFiles.has(doc)).map((doc) => doc.attachment?.file ?? ""),
  );
  const written = docs.filter((doc) => !asFiles.has(doc));
  const shelved = loose.filter((file) => !asDocs.has(file.id));
  return [
    ...briefItemsFrom(written),
    ...appItemsFrom(jobs),
    ...pieceAndLinkItemsFrom(shelved, askedFor, readAs),
  ].sort((a, b) => b.at - a.at || a.title.localeCompare(b.title));
}

export function filterUnifiedLibrary(
  items: readonly UnifiedLibraryItem[],
  tab: UnifiedLibraryTab,
  query: string,
): UnifiedLibraryItem[] {
  const needle = query.trim().toLowerCase();
  return items.filter(
    (item) => (tab === "all" || item.tab === tab) && (!needle || item.searchText.includes(needle)),
  );
}

/** The work areas the pieces are of, for the area filter; none where it would be no choice. */
export function areasIn(items: readonly UnifiedLibraryItem[]): NonNullable<ArtifactView["area"]>[] {
  const pieces = items.filter((item) => item.kind === "piece");
  const areas = [...new Set(pieces.flatMap((item) => item.area ?? []))].sort();
  return areas.length > 1 || pieces.some((item) => !item.area) ? areas : [];
}

type Day = Omit<LibraryShelf, "items">;

/** Each day of the last week by its name, then the months before it, on the user's own clock. */
function dayOf(at: number, now: number, zone: string | undefined): Day {
  if (at <= 0) return { key: "earlier", label: "Earlier", leaf: null };
  const key = dayKeyIn(at, zone);
  const today = dayKeyIn(now, zone);
  if (inWeek(at, now, zone)) return { key, ...dayNamed(key, today) };
  const label = monthNamed(key, today);
  return { key: label, label, leaf: null };
}

/** The shelf by day, in the order the items come. */
export function groupIntoShelves(
  items: readonly UnifiedLibraryItem[],
  now: number,
  zone?: string,
): LibraryShelf[] {
  const shelves = new Map<string, LibraryShelf>();
  for (const item of items) {
    const day = dayOf(item.at, now, zone);
    const shelf = shelves.get(day.key);
    if (shelf) shelf.items.push(item);
    else shelves.set(day.key, { ...day, items: [item] });
  }
  return [...shelves.values()];
}
