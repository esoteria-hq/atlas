// The order of `Start something` (FIX-SPEC-AREAS A-R12): pinned (in the order pinned), then new,
// then used (the newest result first), then table order; a starter that needs an app the user has
// not connected comes last whatever else holds. "Used" is a start made from this page with it
// (started-here.ts) or a document its skill wrote (`last made`). The documents' `skillId` arrives
// with Builder B's mapping of `document.list`'s `skill_id` (api/engine-documents.ts); until then it
// is read defensively and none is found. With areas ask 2 (V30) `can.list`'s `last_used_at` and
// `pinned` replace these local reads.
import type { ArtifactView } from "../../../contract/generated";
import type { DocSummary } from "../../api/documents";
import { chatOf } from "../../api/published-files";
import type { ListedStarter } from "./areas";
import type { StartedHere } from "./started-here";

/** A document as ordering reads it. */
export interface MadeDoc {
  /** When Atlas wrote it (ISO). */
  at: string;
}

/** The skill that wrote `doc`, `bundled:<name>` or the bare name, as its name; null when the
 * document says none. */
export function skillOfDoc(doc: object): string | null {
  const id: unknown = Reflect.get(doc, "skillId");
  if (typeof id !== "string" || !id) return null;
  const at = id.lastIndexOf(":");
  return at >= 0 ? id.slice(at + 1) : id;
}

/** When `skill` last wrote a document, in ms; null when it never did. */
export function lastMadeAt(skill: string, documents: readonly (MadeDoc & object)[]): number | null {
  let newest: number | null = null;
  for (const doc of documents) {
    if (skillOfDoc(doc) !== skill) continue;
    const at = Date.parse(doc.at);
    if (Number.isFinite(at) && (newest === null || at > newest)) newest = at;
  }
  return newest;
}

/** When the user last used `starter`: a start made with it here, or a document its skill wrote. */
export function lastUsedAt(
  starter: Pick<ListedStarter, "id" | "skill">,
  started: readonly StartedHere[],
  documents: readonly (MadeDoc & object)[],
): number | null {
  const here = started.find((one) => one.starterId === starter.id)?.at ?? null;
  const made = lastMadeAt(starter.skill, documents);
  if (here === null) return made;
  return made === null ? here : Math.max(here, made);
}

export function orderStarters<T extends ListedStarter>(
  starters: readonly T[],
  {
    pinned,
    isNew,
    usedAt,
  }: {
    pinned: readonly string[];
    isNew: (id: string) => boolean;
    usedAt: (starter: T) => number | null;
  },
): T[] {
  const tableAt = new Map(starters.map((one, i) => [one.id, i]));
  const rank = (one: T): [number, number] => {
    if (!one.canRun) return [4, 0];
    const pin = pinned.indexOf(one.id);
    if (pin >= 0) return [0, pin];
    if (isNew(one.id)) return [1, 0];
    const used = usedAt(one);
    if (used !== null) return [2, -used];
    return [3, 0];
  };
  return [...starters].sort((a, b) => {
    const [ra, sa] = rank(a);
    const [rb, sb] = rank(b);
    return ra - rb || sa - sb || (tableAt.get(a.id) ?? 0) - (tableAt.get(b.id) ?? 0);
  });
}

/** What a start made the last time the user used it here (FIX-SPEC-VISUAL V-R5): the newest
 * document or published file whose chat a `started-here` record of this starter opened. A picture
 * leads its tile; a document leads with its first lines. */
export type LastMade =
  | { kind: "picture"; file: { id: string; name: string; media_type: string }; at: number }
  | { kind: "lines"; lines: readonly string[]; at: number };

/** `starterId`'s last result here, or null when none of its starts made a picture or a document. */
export function lastMadeOf(
  starterId: string,
  started: readonly StartedHere[],
  documents: readonly Pick<DocSummary, "at" | "line" | "points" | "session" | "title">[],
  files: readonly Pick<
    ArtifactView,
    "id" | "name" | "media_type" | "session_id" | "root_session_id" | "created_at"
  >[],
): LastMade | null {
  const chats = new Set(
    started.flatMap((one) => (one.starterId === starterId && one.session ? [one.session] : [])),
  );
  if (!chats.size) return null;
  let best: LastMade | null = null;
  for (const file of files) {
    if (!chats.has(chatOf(file)) || !file.media_type.startsWith("image/")) continue;
    const at = file.created_at * 1000;
    if (!best || at > best.at) best = { kind: "picture", file, at };
  }
  for (const doc of documents) {
    if (!doc.session || !chats.has(doc.session)) continue;
    const at = Date.parse(doc.at);
    if (!Number.isFinite(at) || (best && at <= best.at)) continue;
    const lines = [doc.line || doc.title, ...(doc.points ?? [])].filter(Boolean);
    best = { kind: "lines", lines, at };
  }
  return best;
}
