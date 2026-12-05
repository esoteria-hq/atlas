// Whether the window's server is the user's own engine (window.atlas.connection's `selfHosted`,
// marked by `atlas setup`), with no Esoteria gateway in front. False until main answers, so
// Esoteria's server never loses a control while it reads; onboarding reads the query itself, to
// wait for the answer before it chooses its first screen. And what the copy calls the computer
// that engine runs on: this Mac when it answers on this computer's own address, else the other
// computer by the name Settings › Where Atlas runs shows.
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

/** Whether the engine answers on this computer's own address, so its programs (Claude Code,
 * Codex) are this computer's; undefined until main answers. */
export function useEngineHere(): boolean | undefined {
  return useQuery(engineHereQuery()).data;
}

/** Where Atlas runs, as main says it, for Settings › Where Atlas runs and the name of the
 * computer it runs on; null in the website, which has no main. */
export const atlasPlaceQuery = () =>
  queryOptions({
    queryKey: ["where-atlas-runs"],
    queryFn: async () => (await window.atlas.whereAtlasRuns?.place()) ?? null,
  });

/** The computer the engine runs on, where its programs (Claude Code, Codex) and a model server
 * beside it are: "this Mac" (on Windows "this PC", on Linux "this computer", `deviceWord`) when
 * the engine answers on this computer's own address; another computer by the name its engine
 * gives; "this computer" until main answers, and for one elsewhere that gives no name. */
export function useEngineComputer(): string {
  const here = useEngineHere();
  const place = useQuery({ ...atlasPlaceQuery(), enabled: here === false }).data;
  if (here) return `this ${deviceWord()}`;
  return (place?.on === "another-computer" && place.computer) || "this computer";
}
