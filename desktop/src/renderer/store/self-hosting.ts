// How setting Atlas up on this computer, and updating it, goes, as main tells the window.
import { type QueryClient, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { PICTURE_KEY } from "../api/finance-picture";
import { selfHosting } from "../api/self-hosting";
import type { EngineClient } from "../../shared/engine-client";
import type { EngineUpdate, SetUp } from "../../shared/self-hosting";

const SET_UP = ["self-hosting", "set-up"] as const;
const NOT_STARTED: SetUp = { phase: "idle" };
const ENGINE_UPDATE_KEY = ["self-hosting", "engine-update"] as const;
const ENGINE_UPDATE_SETTLED_KEY = ["self-hosting", "engine-update-settled"] as const;
const NOTHING_TO_UPDATE: EngineUpdate = { phase: "none" };
const CHECKING_ENGINE_UPDATE: EngineUpdate = { phase: "checking" };

const engineUpdateListeners = new WeakMap<QueryClient, { count: number; stop: () => void }>();

function subscribeEngineUpdate(
  queries: QueryClient,
  bridge: NonNullable<typeof window.atlas.selfHosting>,
): () => void {
  const existing = engineUpdateListeners.get(queries);
  if (existing) {
    existing.count += 1;
  } else {
    const stop = bridge.onEngineUpdate((state) => {
      if (state.phase === "running") queries.setQueryData(ENGINE_UPDATE_SETTLED_KEY, null);
      void queries.cancelQueries({ queryKey: ENGINE_UPDATE_KEY });
      queries.setQueryData(ENGINE_UPDATE_KEY, state);
    });
    engineUpdateListeners.set(queries, { count: 1, stop });
  }
  return () => {
    const entry = engineUpdateListeners.get(queries);
    if (!entry) return;
    entry.count -= 1;
    if (entry.count <= 0) {
      entry.stop();
      engineUpdateListeners.delete(queries);
    }
  };
}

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
  useEffect(() => (bridge ? subscribeEngineUpdate(queries, bridge) : undefined), [bridge, queries]);
  const query = useQuery({
    queryKey: ENGINE_UPDATE_KEY,
    queryFn: () => selfHosting().engineUpdateNow(),
    enabled: !!bridge,
  });
  if (!bridge) return NOTHING_TO_UPDATE;
  return query.data ?? (query.isPending ? CHECKING_ENGINE_UPDATE : NOTHING_TO_UPDATE);
}

/** True while an engine update is running or waiting for the first reconnect after `"updated"`. */
export function useEngineUpdateTransitioning(): boolean {
  const engineUpdate = useEngineUpdate();
  const settledTo = useQuery<string | null>({
    queryKey: ENGINE_UPDATE_SETTLED_KEY,
    queryFn: () => null,
    enabled: false,
    initialData: null,
  }).data;
  if (engineUpdate.phase === "running") return true;
  return engineUpdate.phase === "updated" && settledTo !== engineUpdate.to;
}

/** True when a transient offline drop belongs to an in-flight engine check or update transition. */
export function isEngineUpdateTransitioning(queries: QueryClient): boolean {
  if (!window.atlas.selfHosting) return false;
  const update = queries.getQueryData<EngineUpdate>(ENGINE_UPDATE_KEY);
  if (!update) return true;
  if (update.phase === "checking" || update.phase === "running") return true;
  if (update.phase !== "updated") return false;
  const settledTo = queries.getQueryData<string | null>(ENGINE_UPDATE_SETTLED_KEY);
  return settledTo !== update.to;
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
  onUpgrade?: () => void,
): void {
  const engineUpdate = useEngineUpdate();
  const lastUpdatedTo = useRef<string | null>(null);
  const pendingVersion = useRef<string | null>(null);

  useEffect(() => {
    let everOpen = engine.state === "open";
    let wasOpen = everOpen;
    return engine.onState((state) => {
      if (state === "open") {
        if (pendingVersion.current !== null) {
          const settled = pendingVersion.current;
          pendingVersion.current = null;
          queries.setQueryData(ENGINE_UPDATE_SETTLED_KEY, settled);
          onForgetAbsent();
          onUpgrade?.();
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
  }, [engine, queries, onForgetAbsent, onUpgrade]);

  useEffect(() => {
    if (engineUpdate.phase !== "updated") return;
    if (lastUpdatedTo.current === engineUpdate.to) return;
    lastUpdatedTo.current = engineUpdate.to;
    onForgetAbsent();
    engine.reachable();
    if (engine.state === "open") {
      pendingVersion.current = null;
      queries.setQueryData(ENGINE_UPDATE_SETTLED_KEY, engineUpdate.to);
      onUpgrade?.();
      invalidateAfterUpgrade(queries);
    } else {
      pendingVersion.current = engineUpdate.to;
    }
  }, [engineUpdate, engine, queries, onForgetAbsent, onUpgrade]);
}
