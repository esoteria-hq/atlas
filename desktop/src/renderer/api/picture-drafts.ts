// A picture Atlas is drawing in code, as its latest draft came out.
import { queryOptions } from "@tanstack/react-query";
import type { EngineClient } from "../../shared/engine-client";

const DRAFT_EVERY_MS = 3_000;

/** A chat's drawing as it comes along, read again every few seconds while `drawing`. */
export const pictureDraftQuery = (engine: EngineClient, session: string | null, drawing: boolean) =>
  queryOptions({
    queryKey: ["picture-draft", session],
    enabled: drawing && !!session,
    queryFn: async () =>
      (await engine.request("artifact.picture_draft", { session_id: session ?? "" })).draft,
    refetchInterval: ({ state }) => (state.status === "error" ? false : DRAFT_EVERY_MS),
    gcTime: 0,
  });
