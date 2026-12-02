// An area's reads (FIX-SPEC-AREAS 6; RULINGS-AREAS S-10): the documents Atlas wrote in a chat
// started on this area's page (or, on Sales, a campaign's chat), as `Lists` and `Made` are placed.
// A document from a chat another area started is that area's alone, never shown twice. The third
// rule, kept for areas ask 1 (V29): a document whose `skill_id` names a skill the area's own
// starters rest on (`bundled:<skill>` or the bare name). A brief is never placed by its skill: it
// is about a meeting or the day, not an area's work, and a write-up's skill is also Sales' "A call
// written up". Today the engine sets a skill id only on briefs, so the rule feeds nothing yet.
// Never by words in a title. Operations' meeting briefs for today are added by the board
// (`board-data.ts`). Newest first; among documents written at the same moment, an unread one first.
import type { DocSummary } from "../../../api/documents";
import type { Area } from "../areas";

const BUNDLED = "bundled:";

const BRIEFS: ReadonlySet<DocSummary["kind"]> = new Set(["morning", "pre", "post"]);

/** The skill a document's `skillId` names, without its `bundled:` prefix; null for none. */
export function skillOf(skillId: string | undefined | null): string | null {
  if (!skillId) return null;
  const bare = skillId.startsWith(BUNDLED) ? skillId.slice(BUNDLED.length) : skillId;
  return bare || null;
}

/** The skills `area`'s starters rest on. */
export const skillsOf = (area: Pick<Area, "starters">): ReadonlySet<string> =>
  new Set(area.starters.map((starter) => starter.skill));

/** Newest first, then unread first among equals. */
export const newestUnreadFirst = (a: DocSummary, b: DocSummary) =>
  Date.parse(b.at) - Date.parse(a.at) || Number(a.readAt !== null) - Number(b.readAt !== null);

/** Where the area's work was started: its own chats, and the chats every other area started. */
export interface ChatsByArea {
  here: ReadonlySet<string>;
  elsewhere: ReadonlySet<string>;
}

/** Whether `doc` is this area's: from one of its chats; else, from no other area's chat and not a
 * brief, by the skill that wrote it. */
export function isAreaRead(
  area: Pick<Area, "starters">,
  doc: Pick<DocSummary, "kind" | "session" | "skillId">,
  chats: ChatsByArea,
): boolean {
  if (doc.session && chats.here.has(doc.session)) return true;
  if (doc.session && chats.elsewhere.has(doc.session)) return false;
  if (BRIEFS.has(doc.kind)) return false;
  const skill = skillOf(doc.skillId);
  return skill !== null && skillsOf(area).has(skill);
}

export function readsOf(
  area: Pick<Area, "starters">,
  documents: readonly DocSummary[],
  chats: ChatsByArea,
): DocSummary[] {
  return documents.filter((doc) => isAreaRead(area, doc, chats)).sort(newestUnreadFirst);
}
