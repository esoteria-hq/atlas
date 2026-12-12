import { useEffect, useState } from "react";
import {
  useInfiniteQuery,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import type { SessionEvent } from "../../../desktop/src/contract/generated";
import { useAtlas } from "../runtime";
import { forgetChat, sessionMissing } from "./removal";
import { liveReply, resumeReply } from "./live";

export function useConversation(session_id: string) {
  const { engine, online, cache } = useAtlas();
  const queries = useQueryClient();
  const [reply, set] = useState<ReturnType<typeof resumeReply>>();
  const [issue, setIssue] = useState<unknown>();
  const [retry, reload] = useState(0);
  const [removed, markRemoved] = useState(false);
  const enabled = online && !!session_id && !removed;
  useEffect(() => {
    if (!enabled) return;
    let active = true;
    let queue: SessionEvent[] | null = [];
    const refresh = () =>
      void queries.invalidateQueries({ queryKey: ["chats"] });
    const stop = engine.onSession(session_id, (event) => {
      if (queue) queue.push(event);
      else set((current) => current && liveReply(current, event));
      switch (event.type) {
        case "questions.asked":
        case "message.posted":
        case "message.complete":
        case "message.reaction":
        case "session.title":
        case "approval.update":
        case "approval.request":
          refresh();
          break;
      }
    });
    const stale = engine.onStale((id) => {
      if (id === session_id) reload((n) => n + 1);
    });
    setIssue(null);
    engine.request("session.resume", { session_id }).then(
      (snapshot) => {
        if (!active) return;
        set(queue!.reduce(liveReply, resumeReply(snapshot)));
        queue = null;
        void queries.invalidateQueries({ queryKey: ["chats", session_id] });
      },
      (error) => {
        if (active) setIssue(error);
      },
    );
    return () => {
      active = false;
      stop();
      stale();
    };
  }, [enabled, session_id, engine, queries, retry]);
  const history = useInfiniteQuery({
    queryKey: ["chats", session_id, "history"],
    enabled,
    meta: { cache: true },
    initialPageParam: null as number | null,
    queryFn: ({ pageParam }) =>
      engine.request("session.history", {
        session_id,
        turns: pageParam === null ? 20 : 100,
        before: pageParam,
      }),
    getNextPageParam: (page) => page.older,
  });
  const tasks = useQuery({
    queryKey: ["chats", session_id, "task"],
    enabled,
    queryFn: async () =>
      (
        await engine.request("task.list", { session_id, latest: true })
      ).tasks.filter((t) => !t.parent_id && !t.superseded),
  });
  const missing = sessionMissing(issue) || sessionMissing(history.error);
  useEffect(() => {
    if (!missing || removed) return;
    markRemoved(true);
    forgetChat(queries, cache, session_id);
  }, [missing, removed, queries, cache, session_id]);
  return {
    unavailable: missing || removed,
    history,
    tasks,
    reply,
    issue,
    retry: () => reload((n) => n + 1),
  };
}
