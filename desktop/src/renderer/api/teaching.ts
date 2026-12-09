// Retained demonstrations through live sources; failed reads wait for retry or reconnect.
import { useQuery } from "@tanstack/react-query";
import type { TeachingView } from "../../contract/generated";
import type { EngineClient } from "../../shared/engine-client";
import { useSources, type AtlasSources } from "./sources";

export type TeachingFromEngine = "demonstrations" | "demonstration";
export const TEACHING_KEY = ["teaching"] as const;
export const teachingKey = (sessionId?: string | null) => [...TEACHING_KEY, sessionId];

export function teachingSources(engine: EngineClient): Pick<AtlasSources, TeachingFromEngine> {
  return {
    demonstrations: (sessionId) =>
      engine.request("teaching.list", sessionId !== undefined ? { session_id: sessionId } : {}),
    demonstration: (id) => engine.request("teaching.get", { id }),
  };
}

/** The chat's newest demonstration (read again while it records, so a recording that ended by
 * itself shows); null before its first. */
export function useDemonstration(sessionId?: string | null) {
  const sources = useSources();
  return useQuery<TeachingView | null>({
    queryKey: teachingKey(sessionId),
    queryFn: async () => {
      const [newest] = (await sources.demonstrations(sessionId)).demonstrations;
      if (!newest) return null;
      return newest.state === "recording" ? sources.demonstration(newest.id) : newest;
    },
    refetchInterval: (query) => (query.state.status === "error" ? false : 1000),
  });
}
