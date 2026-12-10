// Whole-disk chat file reach on self-hosted Windows and Linux engines, as Settings › Auto-review
// shows it.
import { queryOptions, useQuery, useQueryClient } from "@tanstack/react-query";
import type { EngineClient } from "../../shared/engine-client";
import { useEngine } from "./engine-context";
import { kept } from "./page-copy";

const FILES_REACH_KEY = ["files-reach"] as const;

const filesReachQuery = (engine: EngineClient) =>
  queryOptions({
    queryKey: FILES_REACH_KEY,
    queryFn: () => engine.request("files_reach.get", {}),
    ...kept,
  });

export function useFilesReach() {
  const engine = useEngine();
  return useQuery(filesReachQuery(engine));
}

/** Turns whole-disk chat file reach on or off on a self-hosted Windows or Linux engine. */
export function useSetFilesReach() {
  const engine = useEngine();
  const queries = useQueryClient();
  return async (wholeDisk: boolean) => {
    const updated = await engine.once("files_reach.set", { whole_disk: wholeDisk });
    queries.setQueryData(FILES_REACH_KEY, updated);
  };
}
