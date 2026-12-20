// Shared read-cursor and unread state across both Team and Chats in the left rail.
import { useStore } from "@nanostores/react";
import { use, useEffect, useState } from "react";
import type { SessionListEntry } from "../../../contract/generated";
import { MARKS_EVERY_MS, useSessionMarks } from "../../api/chat-extras";
import { EngineContext } from "../../api/engine-context";
import { every } from "../../lib/timers";
import { useNavigator } from "../../store/nav";
import { isFresh, loadSeen, saveSeen, type Seen, seenNow } from "../../store/seen";
import {
  mergeRemoteSeen,
  usePublishUnreadConversations,
  useRemoteSeen,
  useSyncActiveRead,
} from "../../store/sync-state";
import { useChatStores } from "./chat-context";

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
  const openSessionId = useStore(stores.chat.$sessionId);
  const remoteSeen = useRemoteSeen();
  const here = nav.section === "session" ? openSessionId : null;
  const [seen, setSeen] = useState(loadSeen);
  const merged = mergeRemoteSeen(seen, remoteSeen);
  const next = seenNow(merged, list.sessions, here);
  if (!seenEqual(seen, next)) setSeen(next);
  useEffect(() => saveSeen(seen), [seen]);

  const hereEntry = here ? list.sessions.find((session) => session.id === here) : null;
  useSyncActiveRead(engine, here, hereEntry ? hereEntry.last_activity_at : null, next.since);

  const { marks, outOfDate } = useSessionMarks();
  const marksSaid = marks && JSON.stringify(marks);
  const refreshList = stores.sessions.refresh;
  useEffect(() => {
    if (marksSaid) refreshList();
  }, [marksSaid, refreshList]);
  const working = marks !== null && Object.values(marks).includes("working");
  useEffect(() => {
    if (!working) return;
    return every(MARKS_EVERY_MS, refreshList);
  }, [working, refreshList]);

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
