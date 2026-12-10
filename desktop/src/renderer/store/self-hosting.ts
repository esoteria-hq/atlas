// How setting Atlas up on this computer, and updating it, goes, as main tells the window.
import { type QueryClient, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { PICTURE_KEY } from "../api/finance-picture";
import { selfHosting } from "../api/self-hosting";
import type { EngineClient } from "../../shared/engine-client";
import type { EngineUpdate, SetUp } from "../../shared/self-hosting";

const SET_UP = ["self-hosting", "set-up"] as const;
const NOT_STARTED: SetUp = { phase: "idle" };
export const ENGINE_UPDATE_KEY = ["self-hosting", "engine-update"] as const;
const NOTHING_TO_UPDATE: EngineUpdate = { phase: "none" };
const CHECKING_ENGINE_UPDATE: EngineUpdate = { phase: "checking" };

export function useSetUp(): SetUp {
  const queries = useQueryClient();
  const bridge = window.atlas.selfHosting;
  useEffect(
    () =>
      bridge?.onSetUp((state) => {
        void queries.cancelQueries({ queryKey: SET_UP });
        queries.setQueryData(SET_UP, state);
      }),
    [bridge, queries],
  );
  return (
    useQuery({ queryKey: SET_UP, queryFn: () => selfHosting().setUpNow(), enabled: !!bridge })
      .data ?? NOT_STARTED
  );
}

export function useEngineUpdate(): EngineUpdate {
  const queries = useQueryClient();
  const bridge = window.atlas.selfHosting;
  useEffect(
    () =>
      bridge?.onEngineUpdate((state) => {
        void queries.cancelQueries({ queryKey: ENGINE_UPDATE_KEY });
        queries.setQueryData(ENGINE_UPDATE_KEY, state);
      }),
    [bridge, queries],
  );
  const query = useQuery({
    queryKey: ENGINE_UPDATE_KEY,
    queryFn: () => selfHosting().engineUpdateNow(),
    enabled: !!bridge,
  });
  if (!bridge) return NOTHING_TO_UPDATE;
  return query.data ?? (query.isPending ? CHECKING_ENGINE_UPDATE : NOTHING_TO_UPDATE);
}

function invalidateAfterUpgrade(queries: QueryClient): void {
  void queries.invalidateQueries({
    predicate: (query) => query.queryKey[0] !== PICTURE_KEY[0],
  });
}

/** Re-probes absent methods on reconnect and refreshes queries once a self-hosted engine finishes
 * updating, leaving Finance's money picture untouched
 * (docs/adr/2026-11-18-the-round-never-reads-money-apps.md). */
export function useEngineUpgradeRefresh(
  engine: EngineClient,
  queries: QueryClient,
  onForgetAbsent: () => void,
): void {
  const engineUpdate = useEngineUpdate();
  const lastUpdatedTo = useRef<string | null>(null);
  const pendingInvalidate = useRef(false);

  useEffect(() => {
    let everOpen = engine.state === "open";
    let wasOpen = everOpen;
    return engine.onState((state) => {
      if (state === "open") {
        if (pendingInvalidate.current) {
          pendingInvalidate.current = false;
          onForgetAbsent();
          invalidateAfterUpgrade(queries);
        } else if (everOpen && !wasOpen) {
          onForgetAbsent();
          void queries.invalidateQueries({ queryKey: ["make-kinds"] });
        }
        everOpen = true;
        wasOpen = true;
      } else {
        wasOpen = false;
      }
    });
  }, [engine, queries, onForgetAbsent]);

  useEffect(() => {
    if (engineUpdate.phase !== "updated") return;
    if (lastUpdatedTo.current === engineUpdate.to) return;
    lastUpdatedTo.current = engineUpdate.to;
    onForgetAbsent();
    engine.reachable();
    if (engine.state === "open") {
      pendingInvalidate.current = false;
      invalidateAfterUpgrade(queries);
    } else {
      pendingInvalidate.current = true;
    }
  }, [engineUpdate, engine, queries, onForgetAbsent]);
}
