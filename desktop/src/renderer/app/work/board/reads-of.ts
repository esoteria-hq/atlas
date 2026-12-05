// An area's reads (FIX-SPEC-AREAS 6; RULINGS-AREAS S-10): the documents the engine says are this
// area's (`area`, its chat's), as `Lists` and `Made` are placed; a document another area holds is
// that area's alone, never shown twice. With no area: on Sales, one from a campaign's chat; else,
// kept for areas ticket 04, a document whose `skill_id` names a skill the area's own starters rest
// on (`bundled:<skill>` or the bare name). A brief is never placed by its skill: it is about a
// meeting or the day, not an area's work, and a write-up's skill is also Sales' "A call written
// up". Today the engine sets a skill id only on briefs, so that rule feeds nothing yet. Never by
// words in a title. Operations' meeting briefs for today are added by the board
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

/** Whether `doc` is this area's: by the engine's area on it; with none, on Sales, from one of
 * `campaignChats`; else, not a brief, by the skill that wrote it. */
export function isAreaRead(
  area: Pick<Area, "id" | "starters">,
  doc: Pick<DocSummary, "kind" | "session" | "skillId" | "area">,
  campaignChats: ReadonlySet<string>,
): boolean {
  if (doc.area) return doc.area === area.id;
  if (doc.session && campaignChats.has(doc.session)) return area.id === "sales";
  if (BRIEFS.has(doc.kind)) return false;
  const skill = skillOf(doc.skillId);
  return skill !== null && skillsOf(area).has(skill);
}

export function readsOf(
  area: Pick<Area, "id" | "starters">,
  documents: readonly DocSummary[],
  campaignChats: ReadonlySet<string>,
): DocSummary[] {
  return documents.filter((doc) => isAreaRead(area, doc, campaignChats)).sort(newestUnreadFirst);
}
