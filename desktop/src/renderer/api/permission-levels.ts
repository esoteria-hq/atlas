// A connected account's actions as its Connectors page lists them, and each change the user makes
// there.
import { queryOptions, useQuery, useQueryClient } from "@tanstack/react-query";
import type { PermissionLevelSetParams, PermissionLevelsView } from "../../contract/generated";
import { AlreadyDone, type EngineClient } from "../../shared/engine-client";
import { useEngine } from "./engine-context";

export const permissionLevelsKey = (connectionId: string) =>
  ["permission-levels", connectionId] as const;

export const permissionLevelsQuery = (engine: EngineClient, connectionId: string) =>
  queryOptions({
    queryKey: permissionLevelsKey(connectionId),
    queryFn: () => engine.request("permission_levels.read", { connection_id: connectionId }),
  });

export function usePermissionLevels(connectionId: string) {
  return useQuery(permissionLevelsQuery(useEngine(), connectionId));
}

/** Sends one row's change and keeps what the engine answers; throws when it wasn't saved. */
export function usePermissionLevelChange() {
  const engine = useEngine();
  const queries = useQueryClient();
  return async (params: PermissionLevelSetParams) => {
    const view = await engine.once("permission_levels.set", params);
    if (view instanceof AlreadyDone) return;
    queries.setQueryData<PermissionLevelsView>(permissionLevelsKey(params.connection_id), view);
    if (params.scope !== "account") {
      void queries.invalidateQueries({ queryKey: ["permission-levels"] });
    }
  };
}
