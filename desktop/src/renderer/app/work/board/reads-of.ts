// An area's reads: the documents Atlas wrote in a chat started on this area's page.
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

export const skillsOf = (area: Pick<Area, "starters">): ReadonlySet<string> =>
  new Set(area.starters.map((starter) => starter.skill));

export const newestUnreadFirst = (a: DocSummary, b: DocSummary) =>
  Date.parse(b.at) - Date.parse(a.at) || Number(a.readAt !== null) - Number(b.readAt !== null);

export interface ChatsByArea {
  here: ReadonlySet<string>;
  elsewhere: ReadonlySet<string>;
}

/** From one of the area's chats; else, from no other area's chat and not a brief, by its skill. */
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
