// How far a client has shown each session it follows, so each event is shown once and in order
// (formal/chat_events). A card's events and a title reach every socket of the profile, including
// one that has not caught up on the session yet, so an event can come ahead of the ones a drop
// missed: it is held until the catch-up brings those, as Grok Bot's window holds an event that
// isn't the next one (study DUNE.md, section 5).
import type { SessionEvent } from "../contract/generated";

/** How far one session's events have been shown: through `seq`, numbered in `epoch`, and the
 * events that came ahead of it. */
interface Cursor {
  epoch: string;
  seq: number;
  ahead: Map<number, SessionEvent>;
}

export class FollowedSessions {
  private readonly cursors = new Map<string, Cursor>();

  /** Follow a session from `seq` in `epoch`, or on from there if already further; the events
   * held that are now due, in order. */
  follow(sessionId: string, epoch: string, seq: number): SessionEvent[] {
    const cursor = this.cursors.get(sessionId);
    if (cursor?.epoch !== epoch) {
      this.cursors.set(sessionId, { epoch, seq, ahead: new Map() });
      return [];
    }
    cursor.seq = Math.max(cursor.seq, seq);
    return due(cursor);
  }

  /** The event, and any held after it, when its turn has come; nothing when it was shown, or
   * when it came ahead (held until the events before it come). An event of a session nobody
   * follows is shown as it comes. */
  take(event: SessionEvent): SessionEvent[] {
    const cursor = this.cursors.get(event.session_id);
    if (!cursor) return [event];
    if (event.seq > cursor.seq) cursor.ahead.set(event.seq, event);
    return due(cursor);
  }

  forget(sessionId: string): void {
    this.cursors.delete(sessionId);
  }

  /** Each followed session and how far it was shown, to catch up from. */
  *places(): Iterable<[sessionId: string, epoch: string, seq: number]> {
    for (const [sessionId, { epoch, seq }] of this.cursors) yield [sessionId, epoch, seq];
  }
}

function due(cursor: Cursor): SessionEvent[] {
  for (const seq of cursor.ahead.keys()) if (seq <= cursor.seq) cursor.ahead.delete(seq);
  const shown: SessionEvent[] = [];
  for (let next = cursor.ahead.get(cursor.seq + 1); next; next = cursor.ahead.get(cursor.seq + 1)) {
    cursor.ahead.delete(next.seq);
    cursor.seq = next.seq;
    shown.push(next);
  }
  return shown;
}
