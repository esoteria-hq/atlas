// Unified Library data model: combines Documents briefs/reports, published Make artifacts, apps,
// and external links into one searchable, filterable, shelved view.
import type { ArtifactView, CodingJobCard } from "../../../contract/generated";
import type { DocSummary } from "../../api/documents";
import { chatOf } from "../../api/published-files";
import type { IconName } from "../../components/icon";
import { dayKeyOf } from "../../lib/time";
import { docIcon, headingOf, kindName, topLine } from "../documents";
import { sizeOf } from "../files/file-words";
import { type Piece, pieceKindOf, projectsOf, siteFileIds, titleOf } from "../make";

export type UnifiedLibraryTab = "all" | "briefs" | "canvases" | "docs" | "apps" | "media" | "files";

export const UNIFIED_LIBRARY_TABS: readonly { key: UnifiedLibraryTab; label: string }[] = [
  { key: "all", label: "All" },
  { key: "briefs", label: "Briefs" },
  { key: "canvases", label: "Canvases" },
  { key: "docs", label: "Docs & Decks" },
  { key: "apps", label: "Apps" },
  { key: "media", label: "Media" },
  { key: "files", label: "Files & Links" },
];

interface MakeNewChip {
  kind: string;
  label: string;
  icon: IconName;
}

export const MAKE_NEW_CHIPS: readonly MakeNewChip[] = [
  { kind: "document", label: "Doc", icon: "doc" },
  { kind: "deck", label: "Deck", icon: "computer" },
  { kind: "sheet", label: "Sheet", icon: "grid" },
  { kind: "canvas", label: "Canvas", icon: "dashboard" },
  { kind: "picture", label: "Picture", icon: "camera" },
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
      tab: "canvases" | "docs" | "media" | "files";
      piece: Piece;
      title: string;
      subtitle: string;
      kindLabel: string;
      icon: IconName;
      searchText: string;
      at: number;
      thumbnail: string | null;
      isPicture: boolean;
    }
  | {
      kind: "app";
      id: string;
      tab: "apps";
      siteName: string;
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

interface LibraryShelf {
  label: string;
  items: UnifiedLibraryItem[];
}

const HTTP_URL = /^https?:\/\/\S+$/i;
const LINK_FILE = /\.(url|webloc)$/i;

const KIND_LABEL: Record<Piece["kind"], string> = {
  picture: "Picture",
  deck: "Deck",
  document: "Doc",
  sheet: "Sheet",
  canvas: "Canvas",
  video: "Video",
  audio: "Audio",
  other: "File",
};

const KIND_ICON: Record<Piece["kind"], IconName> = {
  picture: "camera",
  deck: "computer",
  document: "doc",
  sheet: "grid",
  canvas: "dashboard",
  video: "play",
  audio: "wave",
  other: "file",
};

function tabForPiece(kind: Piece["kind"]): "canvases" | "docs" | "media" | "files" {
  if (kind === "canvas") return "canvases";
  if (kind === "document" || kind === "deck" || kind === "sheet") return "docs";
  if (kind === "picture" || kind === "video" || kind === "audio") return "media";
  return "files";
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

function thumbnailOf(file: ArtifactView): string | null {
  const value: unknown = Reflect.get(file, "thumbnail");
  return typeof value === "string" && value.trim() ? value.trim() : null;
}

function jobStateLabel(state: CodingJobCard["state"]): string {
  if (state === "working" || state === "starting") return "Building";
  if (state === "waiting") return "Queued";
  if (state === "failed") return "Needs a look";
  return "Ready";
}

function appItemsFrom(jobs: readonly CodingJobCard[]): UnifiedLibraryItem[] {
  const byProject = new Map<string, CodingJobCard>();
  for (const job of jobs) {
    const project = job.project?.trim();
    if (!project) continue;
    const prev = byProject.get(project);
    if (!prev || (job.started_at ?? 0) > (prev.started_at ?? 0)) byProject.set(project, job);
  }
  return [...byProject.entries()].map(([name, newest]) => {
    const status = jobStateLabel(newest.state);
    const subtitle = `App · ${status}`;
    return {
      kind: "app",
      id: `app:${name}`,
      tab: "apps",
      siteName: name,
      title: name,
      subtitle,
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

function pieceAndLinkItemsFrom(files: readonly ArtifactView[]): UnifiedLibraryItem[] {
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
    const label = KIND_LABEL[entry.kind];
    const size = face?.size ? sizeOf(face.size) : null;
    const driveApp = face?.drive_file?.app || null;
    const subtitle = [driveApp ? `Saved in ${driveApp}` : null, size].filter(Boolean).join(" · ");
    const title = face ? titleOf(face.name) : entry.id;
    return {
      kind: "piece",
      id: `piece:${piece.id}`,
      tab: tabForPiece(entry.kind),
      piece,
      title,
      subtitle: subtitle || "Made by Atlas",
      kindLabel: label,
      icon: KIND_ICON[entry.kind],
      searchText: `${title} ${face?.name ?? ""} ${label} ${subtitle}`.toLowerCase(),
      at,
      thumbnail: face ? thumbnailOf(face) : null,
      isPicture: entry.kind === "picture",
    };
  });

  return [...pieceItems, ...links];
}

export function buildUnifiedLibrary({
  files,
  docs,
  jobs,
}: {
  files: readonly ArtifactView[];
  docs: readonly DocSummary[];
  jobs: readonly CodingJobCard[];
}): UnifiedLibraryItem[] {
  // An app's own screenshots are its face, not files of their own.
  const apps = siteFileIds(projectsOf(jobs));
  const loose = files.filter((file) => !apps.has(file.id));
  return [...briefItemsFrom(docs), ...appItemsFrom(jobs), ...pieceAndLinkItemsFrom(loose)].sort(
    (a, b) => b.at - a.at || a.title.localeCompare(b.title),
  );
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

const DAY_MS = 86_400_000;

function shelfLabelOf(at: number, now: number): string {
  if (at <= 0) return "Earlier";
  const itemDay = dayKeyOf(at);
  if (itemDay === dayKeyOf(now)) return "Today";
  if (itemDay === dayKeyOf(now - DAY_MS)) return "Yesterday";
  if (now - at < 7 * DAY_MS) return "This week";
  return "Earlier";
}

export function groupIntoShelves(
  items: readonly UnifiedLibraryItem[],
  now: number,
): LibraryShelf[] {
  const order = ["Today", "Yesterday", "This week", "Earlier"];
  const buckets = new Map<string, UnifiedLibraryItem[]>();
  for (const item of items) {
    const label = shelfLabelOf(item.at, now);
    const list = buckets.get(label);
    if (list) list.push(item);
    else buckets.set(label, [item]);
  }
  return order
    .map((label) => ({ label, items: buckets.get(label) ?? [] }))
    .filter((shelf) => shelf.items.length > 0);
}
