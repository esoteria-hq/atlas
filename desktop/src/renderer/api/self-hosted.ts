// Whether the window's server is the user's own engine, with no Esoteria gateway in front.
import { queryOptions, useQuery } from "@tanstack/react-query";
import { onThisComputer } from "../../shared/where-atlas-runs";
import { deviceWord } from "../lib/platform";

export const selfHostedQuery = () =>
  queryOptions({
    queryKey: ["self-hosted"],
    queryFn: async () => (await window.atlas.connection())?.selfHosted === true,
  });

export function useSelfHosted(): boolean {
  return useQuery(selfHostedQuery()).data ?? false;
}

const engineHereQuery = () =>
  queryOptions({
    queryKey: ["engine-here"],
    queryFn: async () => {
      const serverUrl = (await window.atlas.connection())?.serverUrl;
      return serverUrl !== undefined && onThisComputer(serverUrl);
    },
  });

/** The computer the engine runs on: this computer's word (`deviceWord`) when the engine answers on
 * this computer's own address; "this computer" for one elsewhere, and until main answers. */
export function useEngineComputer(): string {
  const here = useQuery(engineHereQuery()).data ?? false;
  return here ? `this ${deviceWord()}` : "this computer";
}
