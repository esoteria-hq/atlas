// Whether the window's server is the user's own engine (window.atlas.connection's `selfHosted`,
// marked by `atlas setup`), with no Esoteria gateway in front. False until main answers, so
// Esoteria's server never loses a control while it reads; onboarding reads the query itself, to
// wait for the answer before it chooses its first screen.
import { queryOptions, useQuery } from "@tanstack/react-query";

export const selfHostedQuery = () =>
  queryOptions({
    queryKey: ["self-hosted"],
    queryFn: async () => (await window.atlas.connection())?.selfHosted === true,
  });

export function useSelfHosted(): boolean {
  return useQuery(selfHostedQuery()).data ?? false;
}
