// The order of `Start something` (FIX-SPEC-AREAS A-R12): pinned (in the order pinned), then new,
// then used (the newest result first), then table order; a starter that needs an app the user has
// not connected comes last whatever else holds. "Used" is a chat started with it (`can.list`'s
// `last_used_at`, area-starts.ts) or a document its skill wrote (`last made`).
import type { ArtifactView, SessionListEntry } from "../../../contract/generated";
import type { DocSummary } from "../../api/documents";
import { chatOf } from "../../api/published-files";
import type { ListedStarter } from "./areas";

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

/** When the user last used `starter`: a chat started with it (`chatsAt`, in ms by id), or a
 * document its skill wrote. */
export function lastUsedAt(
  starter: Pick<ListedStarter, "id" | "skill">,
  chatsAt: ReadonlyMap<string, number>,
  documents: readonly (MadeDoc & object)[],
): number | null {
  const here = chatsAt.get(starter.id) ?? null;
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

/** What a start made the last time the user used it (FIX-SPEC-VISUAL V-R5): the newest document or
 * published file of a chat started with it. A picture leads its tile; a document leads with its
 * first lines. */
export type LastMade =
  | { kind: "picture"; file: { id: string; name: string; media_type: string }; at: number }
  | { kind: "lines"; lines: readonly string[]; at: number };

/** `starterId`'s last result here, or null when none of its starts made a picture or a document. */
export function lastMadeOf(
  starterId: string,
  chats: readonly Pick<SessionListEntry, "id" | "starter">[],
  documents: readonly Pick<DocSummary, "at" | "line" | "points" | "session" | "title">[],
  files: readonly Pick<
    ArtifactView,
    "id" | "name" | "media_type" | "session_id" | "root_session_id" | "created_at"
  >[],
): LastMade | null {
  const its = new Set(chats.flatMap((one) => (one.starter === starterId ? [one.id] : [])));
  if (!its.size) return null;
  let best: LastMade | null = null;
  for (const file of files) {
    if (!its.has(chatOf(file)) || !file.media_type.startsWith("image/")) continue;
    const at = file.created_at * 1000;
    if (!best || at > best.at) best = { kind: "picture", file, at };
  }
  for (const doc of documents) {
    if (!doc.session || !its.has(doc.session)) continue;
    const at = Date.parse(doc.at);
    if (!Number.isFinite(at) || (best && at <= best.at)) continue;
    const lines = [doc.line || doc.title, ...(doc.points ?? [])].filter(Boolean);
    best = { kind: "lines", lines, at };
  }
  return best;
}
