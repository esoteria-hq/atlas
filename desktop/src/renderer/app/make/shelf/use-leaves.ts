// The leaves of one thing on the shelf, read when it is near: a file's own pages, slides or rows, a
// PDF's pages as they print, a brief's sections, an app's screens, a picture's versions.
import { useQuery } from "@tanstack/react-query";
import type { PDFDocumentProxy } from "pdfjs-dist";
import type { ArtifactView, CodingJobArtifact } from "../../../../contract/generated";
import type { DocSummary } from "../../../api/documents";
import { useDocumentsApi } from "../../../api/engine-documents";
import { PREVIEW_READ } from "../../../api/files";
import { useFilesApi } from "../../../api/published-files";
import { type Opening, useOpened } from "../../../lib/use-opened";
import type { IconName } from "../../../components/icon";
import { lightOfIcon } from "../../../components/icon-light";
import type { Light } from "../../../lib/lights";
import type { PieceKind } from "../kinds";
import { hostOf, newestOf, picturesOf, type Project } from "../sites/sites";
import { briefLeaves, type Leaf, leavesOf, rowLeaves } from "./leaves";

/** What stands on the shelf. */
export type Source =
  | {
      readonly as: "file";
      readonly kind: PieceKind;
      /** The newest first. */
      readonly versions: readonly ArtifactView[];
    }
  | { readonly as: "brief"; readonly doc: DocSummary }
  | { readonly as: "app"; readonly project: Project }
  | { readonly as: "link"; readonly domain: string }
  /** A blank of a thing to ask for. */
  | { readonly as: "blank"; readonly kind: PieceKind; readonly leaf: DrawnLeaf };

/** Its outline, which says what kind of thing it is before a word of it is read. */
export type Shape =
  "page" | "slide" | "sheet" | "window" | "canvas" | "picture" | "film" | "sound" | "card" | "link";

/** What an app's window says where there is no picture of it. */
export interface AppCover {
  readonly name: string;
  readonly host: string | null;
  /** What its newest job was asked. */
  readonly last: string | null;
}

export const coverOf = (project: Project): AppCover => ({
  name: project.name,
  host: hostOf(project),
  last: newestOf(project)?.title ?? null,
});

export type DrawnLeaf =
  | Leaf
  | { readonly as: "picture"; readonly file: ArtifactView }
  | { readonly as: "still"; readonly src: string }
  | { readonly as: "shot"; readonly artifact: CodingJobArtifact; readonly app: AppCover }
  | { readonly as: "print"; readonly pdf: PDFDocumentProxy; readonly number: number }
  /** An app with no picture of it: its name, where its code is, and what its last job said. */
  | { readonly as: "cover"; readonly app: AppCover }
  /** Its words are on their way, or it has none that can be shown. */
  | { readonly as: "waiting" }
  | { readonly as: "bare" };

const SHAPES: Readonly<Record<PieceKind, Shape>> = {
  document: "page",
  deck: "slide",
  sheet: "sheet",
  canvas: "canvas",
  picture: "picture",
  video: "film",
  audio: "sound",
  other: "page",
};

/** How wide each stands for its height. */
export const RATIOS: Readonly<Record<Shape, number>> = {
  page: 0.77,
  slide: 1.6,
  sheet: 1.35,
  window: 1.5,
  canvas: 1.3,
  picture: 4 / 3,
  film: 16 / 9,
  sound: 1,
  card: 0.9,
  link: 1,
};

const TABLE = /\.(csv|tsv)$/i;
const WORDS = /\.(docx?|pptx?|pdf|md|markdown|txt|csv|tsv|html?|json|odt|odp|rtf)$/i;
const PRINTS = /\.(pdf|docx?|pptx?|odt|odp|rtf)$/i;
/** Past this a file is not read for its leaves. */
const MOST_BYTES = 8_000_000;

export function shapeOf(source: Source): Shape {
  if (source.as === "brief") return "card";
  if (source.as === "app") return "window";
  if (source.as === "link") return "link";
  if (source.as === "blank") return SHAPES[source.kind];
  if (TABLE.test(source.versions[0]?.name ?? "")) return "sheet";
  return SHAPES[source.kind];
}

/** The ink of each kind of piece, so a shelf is told apart from across a room: a page is read, a
 * sheet is records, a deck and a film are shown, what runs is an app's. */
const INKS: Readonly<Record<PieceKind, Light>> = {
  document: "lake",
  sheet: "pine",
  deck: "night",
  canvas: "dusk",
  picture: "lake",
  video: "night",
  audio: "dusk",
  other: "night",
};

export function lightOf(source: Source, icon: IconName): Light {
  if (source.as === "brief") return lightOfIcon(icon) ?? "dawn";
  if (source.as === "app") return "dusk";
  if (source.as === "link") return "night";
  if (source.as === "file" && TABLE.test(source.versions[0]?.name ?? "")) return INKS.sheet;
  return INKS[source.kind];
}

const thumbnailOf = (file: object): string | null => {
  const raw: unknown = Reflect.get(file, "thumbnail");
  if (typeof raw !== "string" || !raw.trim()) return null;
  return /^(data:|https?:\/\/)/.test(raw) ? raw : `data:image/png;base64,${raw}`;
};

/** `near`: read it now. `held`: the hand is on it, so read what only leafing needs. `large`: shown
 * large, so its pages as they print take the place of its words once they come. */
export function useLeaves(
  source: Source,
  { near, held = false, large = false }: { near: boolean; held?: boolean; large?: boolean },
): readonly DrawnLeaf[] {
  const file = source.as === "file" ? source.versions[0] : undefined;
  const kind = source.as === "file" ? source.kind : "other";
  const files = useFilesApi();
  const documents = useDocumentsApi();
  const light = !!file && file.size <= MOST_BYTES;
  const table = !!file && TABLE.test(file.name);
  const ownPdf = !!file && light && file.kind === "pdf";
  const prints = !!file && light && canPaint() && (ownPdf || (large && PRINTS.test(file.name)));
  const pdf = usePdf(file?.id ?? "", near && prints);
  const readable = !!file && light && WORDS.test(file.name) && (kind !== "sheet" || table);
  const words = useQuery({
    queryKey: ["cover-words", file?.id ?? ""],
    queryFn: async () => (await files.fileText(file?.id ?? "")).text,
    // A PDF is shown as it prints; its words stand in only where that fails.
    enabled: near && readable && (!ownPdf || !canPaint() || pdf === "failed"),
    staleTime: Infinity,
    retry: false,
  });
  const workbook = kind === "sheet" && !table;
  const sheets = useQuery({
    queryKey: ["leaf-sheets", file?.id ?? ""],
    queryFn: async () => (await files.fileSheets(file?.id ?? "")).sheets.map((sheet) => sheet.rows),
    enabled: near && !!file && workbook,
    staleTime: 5 * 60_000,
    retry: false,
  });
  const doc = source.as === "brief" ? source.doc : null;
  const whole = useQuery({
    queryKey: ["document", doc?.id ?? ""],
    queryFn: () => documents.document(doc?.id ?? ""),
    enabled: !!doc && (held || large),
    staleTime: 60_000,
    retry: false,
  });
  const project = source.as === "app" ? source.project : null;
  const shots = project ? picturesOf(project) : [];
  if (doc) {
    const leaves = briefLeaves(doc.line, doc.points ?? [], whole.data?.sections);
    return leaves.length > 0 ? leaves : BARE;
  }
  if (project) {
    const app = coverOf(project);
    if (shots.length > 0 && !near) return WAITING;
    if (shots.length > 0) return shots.map((artifact) => ({ as: "shot", artifact, app }));
    return [{ as: "cover", app }];
  }
  if (source.as === "blank") return [source.leaf];
  if (!file || source.as !== "file") return BARE;
  const still = thumbnailOf(file);
  if (still) return [{ as: "still", src: still }];
  if (kind === "picture" && !near) return WAITING;
  if (kind === "picture") return source.versions.map((one) => ({ as: "picture", file: one }));
  if (pdf && pdf !== "failed")
    return Array.from({ length: Math.min(pdf.numPages, MOST_PRINTS) }, (_, i) => ({
      as: "print",
      pdf,
      number: i + 1,
    }));
  if (workbook) return sheets.isPending ? WAITING : orBare(rowLeaves(sheets.data ?? []));
  if (!readable) return BARE;
  if (words.isPending) return WAITING;
  return orBare(leavesOf(words.data ?? "", file.name));
}

const MOST_PRINTS = 40;
const WAITING: readonly DrawnLeaf[] = [{ as: "waiting" }];
const BARE: readonly DrawnLeaf[] = [{ as: "bare" }];
const orBare = (leaves: readonly Leaf[]): readonly DrawnLeaf[] =>
  leaves.length > 0 ? leaves : BARE;

/** Where pages can be painted: a window, not a page drawn without one. */
const canPaint = () => typeof DOMMatrix === "function";

/** A file's pages, opened while wanted: null until then, "failed" when it can't be drawn. */
function usePdf(id: string, wanted: boolean): PDFDocumentProxy | "failed" | null {
  const files = useFilesApi();
  const read = useQuery({
    queryKey: ["file-pdf", id],
    queryFn: () => files.filePdf(id),
    enabled: wanted,
    retry: false,
    ...PREVIEW_READ,
  });
  const opened = useOpened(wanted ? read.data?.pdf : undefined, openPdf);
  if (!wanted) return null;
  return read.isError ? "failed" : opened;
}

/** pdf.js comes with the first PDF there is to show. */
function openPdf(bytes: Uint8Array): Opening<PDFDocumentProxy> {
  let closed = false;
  let close: () => void = () => undefined;
  const ready = import("../../files/pdf-doc").then(({ startPdf }) => {
    if (closed) throw new Error("Closed before it opened.");
    const task = startPdf(bytes);
    close = () => void task.destroy();
    return task.promise;
  });
  return {
    ready,
    close: () => {
      closed = true;
      close();
    },
  };
}
