// The apps on the user's Mac they always allow Atlas to use, as Settings › Auto-review lists
// them (`mac_app_grants.list`), and Remove (`mac_app_grants.remove`), which answers the apps left.
// Always allow pressed on an app permission card in a chat adds one: the list is read again once
// that card went, so an open Settings shows it at once.
import { queryOptions, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import type { EngineClient } from "../../shared/engine-client";
import { useEngine } from "./engine-context";
import { kept } from "./page-copy";

export const MAC_APP_GRANTS_KEY = ["mac-app-grants"] as const;

const macAppGrantsQuery = (engine: EngineClient) =>
  queryOptions({
    queryKey: MAC_APP_GRANTS_KEY,
    queryFn: () => engine.request("mac_app_grants.list", {}),
    ...kept,
  });

export function useMacAppGrants() {
  const engine = useEngine();
  const queries = useQueryClient();
  useEffect(
    () =>
      engine.on("approval.update", ({ payload: { card } }) => {
        if (card.kind === "mac_app.use" && card.always_allowed)
          void queries.invalidateQueries({ queryKey: MAC_APP_GRANTS_KEY });
      }),
    [engine, queries],
  );
  return useQuery(macAppGrantsQuery(engine));
}

/** Removes one app's Always allow and keeps the apps the engine answers are left; throws when it
 * wasn't removed. */
export function useRemoveMacAppGrant() {
  const engine = useEngine();
  const queries = useQueryClient();
  return async (bundleId: string) => {
    const left = await engine.once("mac_app_grants.remove", { bundle_id: bundleId });
    queries.setQueryData(MAC_APP_GRANTS_KEY, left);
  };
}
