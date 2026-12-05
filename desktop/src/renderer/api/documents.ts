// What Atlas wrote for the rep (old Atlas apps/desktop/src/renderer/lib/api/documents.ts and
// views/atlas/DocumentsData.ts): every document for the Documents page, the unread ones Home
// stacks, one document open in the reader, and the read stamp. View models shaped like what the
// pages show.
import { queryOptions, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { followed } from "./followed-pages";
import { type AtlasSources, useSources } from "./sources";
import type { DocumentSummary } from "../../contract/generated";
import type { Link } from "./trail";

/** What Atlas wrote: a morning brief, a meeting's brief (pre) or write-up (post), a routine's report, or a
 * document from a chat. */
export type DocKind = "morning" | "document" | "routine" | "atlas" | "pre" | "post";

export interface DocSummary {
  id: string;
  kind: DocKind;
  /** Its heading: the title inside it, never a file name with its ending nor its kind again. */
  title: string;
  /** One line under the title on what it says; may be empty. */
  line: string;
  /** Where it came from, as the user knows it: its chat's name, its routine's, or the heading of
   * the card of Atlas's own work that made it. */
  from?: string;
  /** A web page or a Canvas (a dashboard), which has its own icon. */
  page?: boolean;
  /** Up to three points Home's card shows. */
  points?: string[];
  /** When Atlas wrote it (ISO). */
  at: string;
  /** The rep's day it is for, YYYY-MM-DD. */
  forDate: string;
  /** When the rep first opened it (ISO); null while unread. */
  readAt: string | null;
  /** A meeting document's meeting start (ISO). */
  startsAt?: string;
  /** A brief Atlas wrote for something that turned out to be no meeting: it reads as a Document. */
  notAMeeting?: boolean;
  /** The meeting a brief or write-up is for (its calendar entry, for one that was no meeting). */
  meetingId?: string | null;
  /** The work that wrote it (a brief's run), whose result card carries it. */
  taskId?: string;
  /** The published file a document from a chat, or a routine's report, is: the reader previews it. */
  file?: string;
  /** The session of the work a file document belongs to: a chat document's chat, which Open the
   * chat opens even when a Subagent of that chat made the file. */
  session?: string;
  /** The work area of that work's chat, as the engine says; absent for none. */
  area?: NonNullable<DocumentSummary["area"]>;
  /** The routine whose run made a routine report. */
  routine?: { id: string; name: string };
  /** The skill that wrote it, as the engine names it (`bundled:<skill>` or the bare name): an area
   * page places the document by it (FIX-SPEC-AREAS 9, `readsOf`). Never shown. */
  skillId?: string;
  /** Where Atlas read it from, how many more besides, and when it last checked. */
  sources?: { records: SourceRecord[]; more: number; checkedAt?: string };
}

/** One record Atlas read a document from: an email, a meeting, a deal. */
export interface SourceRecord {
  title: string;
  /** Who or when, in a few words. */
  detail?: string;
  /** Where it opens: its page on the web, or a place in Atlas. */
  open?: { url: string } | { link: Link };
  /** Why it can't be opened from here, in the rep's words. */
  unavailable?: string;
}

/** A file a document carries. */
export interface DocFile {
  id: string;
  name: string;
}

export interface DocumentsList {
  /** Every document still kept, newest first. */
  documents: DocSummary[];
  /** The rep's today, YYYY-MM-DD. */
  today: string;
  /** Written today, and unread from the last seven days. */
  counts: { today: number; unread: number };
  /** Some of the rep's documents couldn't be read just now, so the list is missing some. */
  unreadable?: boolean;
  keeps?: string;
}

/** One section of an open document, in its writer's words and order. */
export interface ReaderSection {
  /** A brief's sections use its own keys (lead, first_move, needs_you, money, the_day, overnight,
   * watching), which the reader marks with their glyph. */
  key: string;
  label: string;
  /** One paragraph each; the first is the section's takeaway. */
  lines?: string[];
  /** Markdown, drawn as written. */
  md?: string;
  /** The do-not-contact plate, drawn first. */
  alarm?: boolean;
  /** Files a report carries. */
  files?: DocFile[];
}

/** The document before or after this one of the same kind: its id and when it was written (ISO). */
export interface DocumentStep {
  id: string;
  at: string;
}

export interface OpenDocument {
  document: DocSummary;
  sections: ReaderSection[];
  earlier?: DocumentStep;
  later?: DocumentStep;
  /** A meeting write-up's brief from before the meeting. */
  briefId?: string;
}

export function useDocuments() {
  return useQuery(documentsQuery(useSources()));
}

export const documentsQuery = (sources: Pick<AtlasSources, "documents" | "backs">) =>
  queryOptions({
    queryKey: ["documents"],
    queryFn: () => sources.documents(),
    ...followed("documents", sources.backs.briefs ? 5000 : false),
  });

/** One document for the reader; null data when it isn't kept any more. */
export function useDocument(id: string) {
  const sources = useSources();
  return useQuery({
    queryKey: ["document", id],
    queryFn: () => sources.document(id),
    refetchInterval: sources.backs.briefs ? 5000 : false,
  });
}

/** Stamp a document read: every list says so at once, and Home lets it go. A stamp that fails
 * (offline) leaves it unread until it is opened again. */
export function useMarkRead() {
  const sources = useSources();
  const queries = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => sources.markDocumentRead(id),
    onSuccess: (at, id) => {
      queries.setQueryData<DocumentsList>(["documents"], (list) => list && noteRead(list, id, at));
      queries.setQueryData<OpenDocument | null>(["document", id], (open) =>
        open ? { ...open, document: { ...open.document, readAt: at } } : open,
      );
    },
  });
}

const WEEK_MS = 7 * 86_400_000;

/** The list once `id` was read `at`: dimmed on the page and quieter on Home, and one fewer unread
 * when it was within the week the count covers. */
export function noteRead(list: DocumentsList, id: string, at: string): DocumentsList {
  const was = list.documents.find((d) => d.id === id);
  if (!was || was.readAt) return list;
  const counted = Date.parse(at) - Date.parse(was.at) <= WEEK_MS;
  return {
    ...list,
    documents: list.documents.map((d) => (d.id === id ? { ...d, readAt: at } : d)),
    counts: { ...list.counts, unread: Math.max(0, list.counts.unread - (counted ? 1 : 0)) },
  };
}
