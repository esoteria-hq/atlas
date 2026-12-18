// Unified Library data model: maps published artifacts, apps, and external links into one
// searchable, filterable, paginated list.
import type { ArtifactView } from "../../../contract/generated";
import { chatOf } from "../../api/published-files";
import { dayKeyOf } from "../../lib/time";
import { sizeOf } from "../files/file-words";
import { areaLabel } from "../work";
import type { PieceKind } from "./kinds";
import type { MadeHere } from "./made-here";
import { MAKE_WORDS, PIECE_KIND_WORD } from "./make-words";
import { type Piece, pieceKindOf, titleOf } from "./pieces";

export type LibraryTab = "all" | "apps" | "canvases" | "docs" | "media" | "files" | "links";

export const LIBRARY_TABS: readonly { key: LibraryTab; label: string }[] = [
  { key: "all", label: "All" },
  { key: "apps", label: "Apps" },
  { key: "canvases", label: "Canvases" },
  { key: "docs", label: "Docs" },
  { key: "media", label: "Media" },
  { key: "files", label: "Files" },
  { key: "links", label: "Links" },
];

export const LIBRARY_PAGE_SIZE = 24;

export interface LibrarySiteInput {
  name: string;
  at?: number;
  subtitle?: string;
  visibility?: "Shared" | "Private";
}

export type LibraryItem =
  | {
      kind: "piece";
      id: string;
      tab: Exclude<LibraryTab, "all" | "apps" | "links">;
      piece: Piece;
      title: string;
      subtitle: string;
      searchText: string;
      visibility: "Shared" | "Private";
      at: number;
      thumbnail: string | null;
      isVideo: boolean;
    }
  | {
      kind: "app";
      id: string;
      tab: "apps";
      siteName: string;
      title: string;
      subtitle: string;
      searchText: string;
      visibility: "Shared" | "Private";
      at: number;
    }
  | {
      kind: "link";
      id: string;
      tab: "links";
      url: string;
      domain: string;
      title: string;
      subtitle: string;
      searchText: string;
      visibility: "Shared" | "Private";
      at: number;
    };

interface LibraryShelf {
  label: string;
  items: LibraryItem[];
}

const HTTP_URL = /^https?:\/\/\S+$/i;
const LINK_FILE = /\.(url|webloc)$/i;

function tabForPieceKind(kind: PieceKind): Exclude<LibraryTab, "all" | "apps" | "links"> {
  if (kind === "canvas") return "canvases";
  if (kind === "document" || kind === "deck" || kind === "sheet") return "docs";
  if (kind === "picture" || kind === "video" || kind === "audio") return "media";
  return "files";
}

function thumbnailOf(file: ArtifactView): string | null {
  const value: unknown = Reflect.get(file, "thumbnail");
  return typeof value === "string" && value.trim() ? value.trim() : null;
}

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

function isLinkOnlyArtifact(file: ArtifactView, url: string | null): boolean {
  if (!url) return false;
  if (file.drive_file) return false;
  return file.media_type === "text/uri-list" || LINK_FILE.test(file.name);
}

function domainOf(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./, "") || url;
  } catch {
    return url;
  }
}

const fits = (made: MadeHere, kind: PieceKind) => made.kind === "any" || made.kind === kind;

export function buildLibraryItems({
  files,
  madeHere,
  siteNames,
  siteFileIds,
}: {
  files: readonly ArtifactView[];
  madeHere: readonly MadeHere[];
  siteNames: readonly (string | LibrarySiteInput)[];
  siteFileIds?: ReadonlySet<string> | null;
}): LibraryItem[] {
  const bySession = new Map<string, MadeHere>();
  for (const made of [...madeHere].reverse()) if (made.session) bySession.set(made.session, made);

  const grouped = new Map<
    string,
    { id: string; made: MadeHere | null; kind: PieceKind; files: ArtifactView[] }
  >();
  const linkItems: LibraryItem[] = [];
  const seenUrls = new Set<string>();

  for (const file of files) {
    if (file.storyboard) continue;
    const url = linkUrlOf(file);
    if (url && !seenUrls.has(url)) {
      seenUrls.add(url);
      const domain = domainOf(url);
      const title = titleOf(file.name) || domain;
      const appLabel = file.drive_file?.app?.trim();
      const subtitle = appLabel ? `${appLabel} · ${domain}` : domain;
      linkItems.push({
        kind: "link",
        id: `link:${url}`,
        tab: "links",
        url,
        domain,
        title,
        subtitle,
        searchText: [
          title,
          file.name,
          url,
          domain,
          appLabel ?? "",
          file.drive_file?.provider ?? "",
          "link",
        ]
          .filter(Boolean)
          .join(" "),
        visibility: "Shared",
        at: file.created_at * 1000,
      });
    }

    if (siteFileIds?.has(file.id) || isLinkOnlyArtifact(file, url)) continue;

    const kind: PieceKind = pieceKindOf(file) ?? "other";
    const found = bySession.get(chatOf(file));
    const made = found && fits(found, kind) ? found : null;
    const key = file.version_of
      ? `of:${file.version_of}`
      : made
        ? `${made.id}:${kind}`
        : `${chatOf(file)}/${file.name}`;
    const group = grouped.get(key) ?? { id: key, made, kind, files: [] };
    group.made ??= made;
    group.files.push(file);
    grouped.set(key, group);
  }

  const pieceItems: LibraryItem[] = [];
  for (const group of grouped.values()) {
    const versions = [...group.files].sort((a, b) => b.created_at - a.created_at);
    const face = versions[0];
    const first = versions.at(-1);
    if (!face || !first) continue;
    const id = group.made || face.version_of ? group.id : first.id;
    const at = face.created_at * 1000;
    const piece: Piece = { id, kind: group.kind, versions, made: group.made, at };
    const tab = tabForPieceKind(group.kind);
    const title = tab === "files" || face.name.startsWith(".") ? face.name : titleOf(face.name);
    const sizeText = face.size ? sizeOf(face.size) : null;
    const areaText = face.area && face.area !== "make" ? areaLabel(face.area) : null;
    const kindWord = PIECE_KIND_WORD[group.kind];
    const subtitle = [kindWord, sizeText, areaText].filter(Boolean).join(" · ");
    const visibility: "Shared" | "Private" = face.drive_file ? "Shared" : "Private";
    const searchText = [
      title,
      face.name,
      kindWord,
      tab,
      group.made?.words ?? "",
      areaText ?? "",
      face.source_path ?? "",
      face.drive_file?.link ?? "",
      visibility,
    ]
      .filter(Boolean)
      .join(" ");

    pieceItems.push({
      kind: "piece",
      id,
      tab,
      piece,
      title,
      subtitle,
      searchText,
      visibility,
      at,
      thumbnail: thumbnailOf(face),
      isVideo: group.kind === "video",
    });
  }

  const appItems: LibraryItem[] = [];
  const seenSites = new Set<string>();
  for (const entry of siteNames) {
    const site: LibrarySiteInput = typeof entry === "string" ? { name: entry } : entry;
    const name = site.name.trim();
    if (!name || seenSites.has(name)) continue;
    seenSites.add(name);
    const subtitle = site.subtitle?.trim() || "App";
    const visibility = site.visibility ?? "Private";
    appItems.push({
      kind: "app",
      id: `app:${name}`,
      tab: "apps",
      siteName: name,
      title: name,
      subtitle,
      searchText: [name, subtitle, "app", "site", visibility].filter(Boolean).join(" "),
      visibility,
      at: site.at ?? 0,
    });
  }

  return [...pieceItems, ...appItems, ...linkItems].sort((a, b) => b.at - a.at);
}

export function filterLibraryItems(
  items: readonly LibraryItem[],
  tab: LibraryTab,
  query: string,
): LibraryItem[] {
  const byTab = tab === "all" ? items : items.filter((item) => item.tab === tab);
  const terms = query.toLowerCase().trim().split(/\s+/).filter(Boolean);
  if (terms.length === 0) return [...byTab];
  return byTab.filter((item) => {
    const haystack = item.searchText.toLowerCase();
    return terms.every((term) => haystack.includes(term));
  });
}

export function paginateLibraryItems(
  items: readonly LibraryItem[],
  visibleCount: number,
): { shown: LibraryItem[]; remaining: number } {
  const limit = Math.max(0, visibleCount);
  const shown = items.slice(0, limit);
  return { shown, remaining: Math.max(0, items.length - shown.length) };
}

export function libraryShelvesOf(items: readonly LibraryItem[], now: number): LibraryShelf[] {
  const today = dayKeyOf(now);
  const todayItems: LibraryItem[] = [];
  const earlierItems: LibraryItem[] = [];
  for (const item of items) {
    if (item.at > 0 && dayKeyOf(item.at) === today) todayItems.push(item);
    else earlierItems.push(item);
  }
  const shelves: LibraryShelf[] = [];
  if (todayItems.length > 0) shelves.push({ label: MAKE_WORDS.today, items: todayItems });
  if (earlierItems.length > 0) shelves.push({ label: MAKE_WORDS.earlier, items: earlierItems });
  return shelves;
}
