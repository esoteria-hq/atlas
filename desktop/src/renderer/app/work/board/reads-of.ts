// An area's reads (FIX-SPEC-AREAS 6; RULINGS-AREAS S-10): the documents the engine says are this
// area's (`area`, its chat's), as `Lists` and `Made` are placed; a document another area holds is
// that area's alone, never shown twice. Never by words in a title. Operations' meeting briefs for
// today are added by the board (`board-data.ts`). Newest first; among documents written at the
// same moment, an unread one first.
import type { DocSummary } from "../../../api/documents";
import type { Area } from "../areas";

/** Newest first, then unread first among equals. */
export const newestUnreadFirst = (a: DocSummary, b: DocSummary) =>
  Date.parse(b.at) - Date.parse(a.at) || Number(a.readAt !== null) - Number(b.readAt !== null);

export function readsOf(area: Pick<Area, "id">, documents: readonly DocSummary[]): DocSummary[] {
  return documents.filter((doc) => doc.area === area.id).sort(newestUnreadFirst);
}
