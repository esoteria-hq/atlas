// What Atlas wrote for the user: the documents list, Home's unread ones, one open in the reader,
// and
// the read stamp (ported from old Atlas apps/desktop/src/renderer/lib/api/documents.ts).
import { queryOptions, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type Backs, useBacks } from "./backs";
import { useDocumentsApi } from "./engine-documents";
import { followed } from "./followed-pages";
import { useReachNow } from "../store/reach";
import type { DocumentSummary, PrimaryDeliveryLink } from "../../contract/generated";
import type { Link } from "./trail";

/** What Atlas wrote: a morning brief, a meeting's brief (pre) or write-up (post), a routine's report, or a
 * document from a chat. */
export type DocKind = "morning" | "document" | "routine" | "atlas" | "pre" | "post";

/** Meeting metadata on a meeting brief or write-up document. */
interface DocMeeting {
  /** The meeting a brief or write-up is for (its calendar entry, for one that was no meeting). */
  id?: string | null;
  /** A meeting document's meeting start (ISO). */
  startsAt?: string;
  /** A brief Atlas wrote for something that turned out to be no meeting: it reads as a Document. */
  notAMeeting?: boolean;
}

/** Where a document came from: its chat, routine, work area, task, or skill. */
interface DocOrigin {
  /** Where it came from, as the user knows it: its chat's name, its routine's, or the heading of
   * the card of Atlas's own work that made it. */
  from?: string;
  /** The work that wrote it (a brief's run), whose result card carries it. */
  taskId?: string;
  /** The routine whose run made a routine report. */
  routine?: { id: string; name: string };
  /** The skill that wrote it, as the engine names it: an area page places the document by it. Never
   * shown. */
  skillId?: string;
  /** The work area of that work's chat, as the engine says; absent for none. */
  area?: NonNullable<DocumentSummary["area"]>;
}

/** Published file or session attachment carried by a document. */
interface DocAttachment {
  /** The published file behind a chat or routine document, previewed in the reader. */
  file?: string;
  /** The session of the work a file document belongs to: a chat document's chat, which Open the
   * chat opens even when a Subagent of that chat made the file. */
  session?: string;
  /** A web page or a Canvas (a dashboard), which has its own icon. */
  page?: boolean;
  /** Link to the Primary teammate chat message that delivered this brief, when surfaced there. */
  primaryDelivery?: PrimaryDeliveryLink;
}

export interface DocSummary {
  id: string;
  kind: DocKind;
  /** Its heading: the title inside it, never a file name with its ending nor its kind again. */
  title: string;
  /** One line under the title on what it says; may be empty. */
  line: string;
  /** Up to three points Home's card shows. */
  points?: string[];
  /** When Atlas wrote it (ISO). */
  at: string;
  /** The user's day it is for, YYYY-MM-DD. */
  forDate: string;
  /** When the user first opened it (ISO); null while unread. */
  readAt: string | null;
  /** Meeting metadata when the document is a meeting brief or write-up. */
  meeting?: DocMeeting;
  /** Origin metadata: source label, task, routine, skill, and work area. */
  origin?: DocOrigin;
  /** Published file, chat session, and page flag for file-backed documents. */
  attachment?: DocAttachment;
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
  /** Why it can't be opened from here, in the user's words. */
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
  /** The user's today, YYYY-MM-DD. */
  today: string;
  /** Written today, and unread from the last seven days. */
  counts: { today: number; unread: number };
  /** Some of the user's documents couldn't be read just now, so the list is missing some. */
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

export interface DocumentsApi {
  documents(): Promise<DocumentsList>;
  /** One document for the reader; null when it isn't kept any more. */
  document(id: string): Promise<OpenDocument | null>;
  /** Stamps it read; resolves with when (ISO). */
  markDocumentRead(id: string): Promise<string>;
}

export function useDocuments() {
  const open = useReachNow() === "open";
  return useQuery({ ...documentsQuery(useDocumentsApi(), useBacks()), enabled: open });
}

export const documentsQuery = (api: Pick<DocumentsApi, "documents">, backs: Backs) =>
  queryOptions({
    queryKey: ["documents"],
    queryFn: () => api.documents(),
    ...followed("documents", backs.briefs ? 5000 : false),
  });

/** One document for the reader; null data when it isn't kept any more. */
export function useDocument(id: string) {
  const api = useDocumentsApi();
  const backs = useBacks();
  const open = useReachNow() === "open";
  return useQuery({
    queryKey: ["document", id],
    queryFn: () => api.document(id),
    enabled: open,
    refetchInterval: backs.briefs ? 5000 : false,
  });
}

/** Stamp a document read: every list says so at once, and Home lets it go. A stamp that fails
 * (offline) leaves it unread until it is opened again. */
export function useMarkRead() {
  const api = useDocumentsApi();
  const queries = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.markDocumentRead(id),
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
