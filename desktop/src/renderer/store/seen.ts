// Which of the user's sessions hold a reply of Atlas's the user hasn't seen, kept on this computer
// (old Atlas apps/desktop/src/renderer/paper/sessions.ts; old Atlas ADR-2015). A session's last
// activity is remembered when the rep has it open; one this computer has never seen is news if it
// moved after this computer started keeping count. Only the engine's own times are compared, never
// this computer's clock.
import type { SessionListEntry } from "../../contract/generated";
import { isRecord, readJson } from "../../shared/narrow";

export interface Seen {
  /** The newest activity listed when this computer started keeping count; null until then. */
  since: number | null;
  /** Session id to its last activity when the rep last had it in front of them. */
  at: Readonly<Record<string, number>>;
}

const KEY = "atlas.sessions.seen";
const FRESH_START: Seen = { since: null, at: {} };

/** Atlas has something for the user there they haven't seen, and it isn't the one in front of them:
 * a message it sent or a reply it finished, while it still works there too, as Grok Bot marks a Bot
 * unread on each new message; or, where it waits on them, its question or card. Its steps never
 * count: they move `last_activity_at`, never `last_reply_at`. `waits` is the session's mark, null
 * where this Atlas doesn't mark sessions. */
export function isFresh(
  entry: SessionListEntry,
  seen: Seen,
  here: string | null,
  waits: "working" | "needsYou" | null,
): boolean {
  if (entry.id === here || seen.since === null) return false;
  const looked = seen.at[entry.id] ?? seen.since;
  if (waits === "needsYou" && entry.last_activity_at > looked) return true;
  return entry.last_reply_at !== null && entry.last_reply_at > looked;
}

/** What has been seen once the rep sees `listed` with `here` in front of them: the one in front
 * as it stands, the rest as they were; sessions gone from the list are let go. An empty list (not
 * loaded yet) changes nothing. The same object when nothing changed. */
export function seenNow(
  seen: Seen,
  listed: readonly SessionListEntry[],
  here: string | null,
): Seen {
  if (listed.length === 0) return seen;
  const since = seen.since ?? Math.max(...listed.map((entry) => entry.last_activity_at));
  const at: Record<string, number> = {};
  let changed = since !== seen.since;
  for (const entry of listed) {
    const was = seen.at[entry.id];
    const now = entry.id === here ? entry.last_activity_at : was;
    if (now === undefined) continue;
    at[entry.id] = now;
    if (now !== was) changed = true;
  }
  if (Object.keys(at).length !== Object.keys(seen.at).length) changed = true;
  return changed ? { since, at } : seen;
}

/** What an older app or a broken copy saved is let go: no sessions starts the count afresh, and a
 * time that isn't a number is dropped. */
export function loadSeen(): Seen {
  let raw: string | null;
  try {
    raw = localStorage.getItem(KEY);
  } catch {
    return FRESH_START;
  }
  const saved = raw ? readJson(raw) : null;
  if (!isRecord(saved) || !isRecord(saved.at)) return FRESH_START;
  const at: Record<string, number> = {};
  for (const [id, time] of Object.entries(saved.at)) if (typeof time === "number") at[id] = time;
  return { since: typeof saved.since === "number" ? saved.since : null, at };
}

export function saveSeen(seen: Seen): void {
  try {
    localStorage.setItem(KEY, JSON.stringify(seen));
  } catch {
    // A convenience only: without storage nothing is marked new.
  }
}
