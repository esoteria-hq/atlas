// Retained demonstrations through live sources; failed reads wait for retry or reconnect.
import { useQuery } from "@tanstack/react-query";
import type { TeachingListResult, TeachingView } from "../../contract/generated";
import type { EngineClient } from "../../shared/engine-client";
import { defineEngineApi, useEngineApi } from "./engine-api";

export interface TeachingApi {
  demonstrations(sessionId?: string | null): Promise<TeachingListResult>;
  demonstration(id: string): Promise<TeachingView>;
}

export const TEACHING_KEY = ["teaching"] as const;
export const teachingKey = (sessionId?: string | null) => [...TEACHING_KEY, sessionId];

export function teachingSources(engine: EngineClient): TeachingApi {
  return {
    demonstrations: (sessionId) =>
      engine.request("teaching.list", sessionId !== undefined ? { session_id: sessionId } : {}),
    demonstration: (id) => engine.request("teaching.get", { id }),
  };
}

export const teachingApi = defineEngineApi<TeachingApi>("teaching", teachingSources);

function useTeachingApi(): TeachingApi {
  return useEngineApi(teachingApi);
}

/** The chat's newest demonstration (read again while it records, so a recording that ended by
 * itself shows); null before its first. */
export function useDemonstration(sessionId?: string | null) {
  const api = useTeachingApi();
  return useQuery<TeachingView | null>({
    queryKey: teachingKey(sessionId),
    queryFn: async () => {
      const [newest] = (await api.demonstrations(sessionId)).demonstrations;
      if (!newest) return null;
      return newest.state === "recording" ? api.demonstration(newest.id) : newest;
    },
    refetchInterval: (query) => (query.state.status === "error" ? false : 1000),
  });
}
