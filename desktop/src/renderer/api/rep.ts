// The rep as the main window names them: Home's greeting, the rail's account chip and Settings'
// Account read it.
import { queryOptions, useQuery } from "@tanstack/react-query";
import { kept } from "./page-copy";
import { type AtlasSources, useSources } from "./sources";

/** The rep's read, for a rename to read again. */
export const REP_KEY = ["rep"] as const;

export function useRep() {
  return useQuery(repQuery(useSources()));
}

export const repQuery = (sources: Pick<AtlasSources, "rep">) =>
  queryOptions({ queryKey: REP_KEY, queryFn: () => sources.rep(), ...kept });
