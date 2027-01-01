// Shared read-cursor and unread state across both Team and Chats in the left rail.
import { useStore } from "@nanostores/react";
import { use, useEffect, useState } from "react";
import type { SessionListEntry } from "../../../contract/generated";
import { MARKS_EVERY_MS, useSessionMarks } from "../../api/chat-extras";
import { EngineContext } from "../../api/engine-context";
import { every } from "../../lib/timers";
import { useNavigator } from "../../store/nav";
import { useReachNow } from "../../store/reach";
import {
  isFresh,
  loadSeen,
  type OpenedUnreadMark,
  saveSeen,
  type Seen,
  seenNow,
} from "../../store/seen";
import {
  mergeRemoteSeen,
  usePublishOpenedUnreadMark,
  usePublishUnreadConversations,
  useRemoteSeen,
  useSyncActiveRead,
} from "../../store/sync-state";
import { useChatStores } from "./chat-context";
import type { TranscriptMessage } from "../../store/chat-transcript";

const STORED_MESSAGE_ID = /^s\d+$/;

function latestStoredMessageSec(messages: readonly TranscriptMessage[]): number | null {
  let latest: number | null = null;
  for (const message of messages) {
    if (
      !STORED_MESSAGE_ID.test(message.id) ||
      message.sentAt === null ||
      !Number.isFinite(message.sentAt)
    )
      continue;
    const sec = message.sentAt / 1000;
    if (latest === null || sec > latest) latest = sec;
  }
  return latest;
}

function maxTimestamp(a: number | null, b: number | null): number | null {
  if (a === null) return b;
  if (b === null) return a;
  return Math.max(a, b);
}

export interface RailSeen {
  here: string | null;
  outOfDate: boolean;
  freshOf: (session: SessionListEntry) => boolean;
  waitsOf: (session: SessionListEntry) => boolean;
  isSessionUnread: (sessionId: string) => boolean;
}

export function useRailSeen(): RailSeen {
  const stores = useChatStores();
  const navigator = useNavigator();
  const engine = use(EngineContext);
  const nav = useStore(navigator.$nav);
  const list = useStore(stores.sessions.$sessions);
  const chat = useStore(stores.chat.$chat);
  const openSessionId = chat.sessionId;
  const remoteSeen = useRemoteSeen();
  const here = nav.section === "session" ? openSessionId : null;
  const hereEntry = here ? list.sessions.find((session) => session.id === here) : null;
  const hereSeenAt = here
    ? maxTimestamp(
        hereEntry ? hereEntry.last_activity_at : null,
        latestStoredMessageSec(chat.messages),
      )
    : null;
  const [seen, setSeen] = useState(loadSeen);
  const merged = mergeRemoteSeen(seen, remoteSeen);
  const next = seenNow(merged, list.sessions, here, hereSeenAt);
  if (!seenEqual(seen, next)) setSeen(next);
  useEffect(() => saveSeen(seen), [seen]);

  useSyncActiveRead(engine, here, hereSeenAt, next.since);

  const { marks, outOfDate } = useSessionMarks();
  const [openedMark, setOpenedMark] = useState<{
    here: string | null;
    mark: OpenedUnreadMark | null;
  }>({ here: null, mark: null });
  if (openedMark.here !== here) {
    let mark: OpenedUnreadMark | null = null;
    if (here && merged.since !== null) {
      const entry = list.sessions.find((session) => session.id === here);
      const looked = merged.at[here] ?? merged.since;
      if (entry && isFresh(entry, merged, null, marks?.[here] ?? null)) {
        mark = { sessionId: here, afterMs: looked * 1000 };
      }
    }
    setOpenedMark({ here, mark });
  }
  usePublishOpenedUnreadMark(openedMark.mark);
  const marksSaid = marks && JSON.stringify(marks);
  const refreshList = stores.sessions.refresh;
  useEffect(() => {
    if (marksSaid) refreshList();
  }, [marksSaid, refreshList]);
  const open = useReachNow() === "open";
  const working = marks !== null && Object.values(marks).includes("working");
  useEffect(() => {
    if (!working || !open) return;
    return every(MARKS_EVERY_MS, refreshList);
  }, [working, open, refreshList]);

  const freshOf = (session: SessionListEntry) =>
    isFresh(session, next, here, marks?.[session.id] ?? null);
  const waitsOf = (session: SessionListEntry) => marks?.[session.id] === "needsYou";
  const byId = new Map(list.sessions.map((session) => [session.id, session]));
  const isSessionUnread = (sessionId: string) => {
    if (sessionId === here) return false;
    const entry = byId.get(sessionId);
    return entry ? freshOf(entry) : false;
  };
  usePublishUnreadConversations(list.sessions.filter(freshOf).length);

  return { here, outOfDate, freshOf, waitsOf, isSessionUnread };
}

function seenEqual(a: Seen, b: Seen): boolean {
  if (a === b) return true;
  if (a.since !== b.since) return false;
  const aKeys = Object.keys(a.at);
  const bKeys = Object.keys(b.at);
  if (aKeys.length !== bKeys.length) return false;
  return aKeys.every((key) => a.at[key] === b.at[key]);
}
