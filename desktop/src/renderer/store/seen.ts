// Which of the user's sessions hold a reply of Atlas's the user hasn't seen, kept on this computer
// (ported from old Atlas apps/desktop/src/renderer/paper/sessions.ts).
import { atom } from "nanostores";
import type { SessionListEntry } from "../../contract/generated";
import { isRecord, readJson } from "../../shared/narrow";

export interface OpenedUnreadMark {
  sessionId: string;
  /** The prior read cursor (ms) captured at the moment this unread session was opened. */
  afterMs: number;
}

export const $openedUnreadMark = atom<OpenedUnreadMark | null>(null);

export function setOpenedUnreadMark(mark: OpenedUnreadMark | null): void {
  const prev = $openedUnreadMark.get();
  if (prev?.sessionId === mark?.sessionId && prev?.afterMs === mark?.afterMs) return;
  $openedUnreadMark.set(mark);
}

export function clearOpenedUnreadMark(sessionId?: string | null): void {
  const prev = $openedUnreadMark.get();
  if (!prev) return;
  if (sessionId && prev.sessionId !== sessionId) return;
  $openedUnreadMark.set(null);
}

export interface Seen {
  /** The newest activity listed when this computer started keeping count; null until then. */
  since: number | null;
  /** Session id to its last activity when the user last had it in front of them. */
  at: Readonly<Record<string, number>>;
}

const KEY = "atlas.sessions.seen";
const FRESH_START: Seen = { since: null, at: {} };

/** Atlas has something there the user hasn't seen, and it isn't the one in front of them: a message
 * or finished reply, or the question or card it waits on. `waits` is the session's mark, null where
 * this Atlas doesn't mark sessions. */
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

/** What has been seen once the user sees `listed` with `here` in front of them; an empty list
 * changes nothing unless `here` already has a known timestamp. The same object when nothing
 * changed. */
export function seenNow(
  seen: Seen,
  listed: readonly SessionListEntry[],
  here: string | null,
  hereSeenAt: number | null = null,
): Seen {
  if (listed.length === 0 && (here === null || hereSeenAt === null)) return seen;
  const maxListed =
    listed.length > 0 ? Math.max(...listed.map((entry) => entry.last_activity_at)) : null;
  const since =
    seen.since ??
    (maxListed !== null && hereSeenAt !== null
      ? Math.max(maxListed, hereSeenAt)
      : (maxListed ?? hereSeenAt));
  const at: Record<string, number> = {};
  let changed = since !== seen.since;
  for (const entry of listed) {
    const was = seen.at[entry.id];
    const now =
      entry.id === here
        ? Math.max(entry.last_activity_at, hereSeenAt ?? -Infinity, was ?? -Infinity)
        : was;
    if (now === undefined) continue;
    at[entry.id] = now;
    if (now !== was) changed = true;
  }
  if (here !== null && hereSeenAt !== null && at[here] === undefined) {
    const was = seen.at[here];
    const nextHere = was === undefined ? hereSeenAt : Math.max(was, hereSeenAt);
    at[here] = nextHere;
    if (nextHere !== was) changed = true;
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
