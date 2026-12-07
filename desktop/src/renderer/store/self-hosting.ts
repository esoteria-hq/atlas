// How setting Atlas up on this computer, and updating it, goes, as main tells the window.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { selfHosting } from "../api/self-hosting";
import type { EngineUpdate, SetUp } from "../../shared/self-hosting";

const SET_UP = ["self-hosting", "set-up"] as const;
const NOT_STARTED: SetUp = { phase: "idle" };
const ENGINE_UPDATE = ["self-hosting", "engine-update"] as const;
const NOTHING_TO_UPDATE: EngineUpdate = { phase: "none" };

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
        void queries.cancelQueries({ queryKey: ENGINE_UPDATE });
        queries.setQueryData(ENGINE_UPDATE, state);
      }),
    [bridge, queries],
  );
  return (
    useQuery({
      queryKey: ENGINE_UPDATE,
      queryFn: () => selfHosting().engineUpdateNow(),
      enabled: !!bridge,
    }).data ?? NOTHING_TO_UPDATE
  );
}
