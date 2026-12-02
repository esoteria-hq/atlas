// A connected account's actions as its Connectors page lists them (`permission_levels.read`), each
// with its toggle, its level and, on a row that makes drafts, Drafts off, and each change the user
// makes there (`permission_levels.set`), which answers the account's actions as the engine now
// keeps them and replaces what the window holds.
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
    // Done before, its answer gone: every page reads again (`onLanded`).
    if (view instanceof AlreadyDone) return;
    queries.setQueryData<PermissionLevelsView>(permissionLevelsKey(params.connection_id), view);
  };
}
