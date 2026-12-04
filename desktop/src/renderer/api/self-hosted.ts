// Whether the window's server is the user's own engine (window.atlas.connection's `selfHosted`,
// marked by `atlas setup`), with no Esoteria gateway in front. False until main answers, so
// Esoteria's server never loses a control while it reads; onboarding reads the query itself, to
// wait for the answer before it chooses its first screen. And what the copy calls the computer
// that engine runs on: this Mac when it answers on this computer's own address.
import { queryOptions, useQuery } from "@tanstack/react-query";
import { deviceWord } from "../lib/platform";

export const selfHostedQuery = () =>
  queryOptions({
    queryKey: ["self-hosted"],
    queryFn: async () => (await window.atlas.connection())?.selfHosted === true,
  });

export function useSelfHosted(): boolean {
  return useQuery(selfHostedQuery()).data ?? false;
}

const LOOPBACK = new Set(["127.0.0.1", "localhost", "[::1]"]);

const engineHereQuery = () =>
  queryOptions({
    queryKey: ["engine-here"],
    queryFn: async () => {
      const serverUrl = (await window.atlas.connection())?.serverUrl;
      return serverUrl !== undefined && LOOPBACK.has(new URL(serverUrl).hostname);
    },
  });

/** The computer the engine runs on, where its programs (Claude Code, Codex) and a model server
 * beside it are: "this Mac" (on Windows "this PC", on Linux "this computer", `deviceWord`) when
 * the engine answers on this computer's own address; "this computer" for one elsewhere, and until main answers. */
export function useEngineComputer(): string {
  const here = useQuery(engineHereQuery()).data ?? false;
  return here ? `this ${deviceWord()}` : "this computer";
}
