// Local profiles on this computer, read from main (main/local-profiles.ts). Absent on the web.
import { queryOptions, useQuery } from "@tanstack/react-query";
import type { LocalProfilesState } from "../../shared/local-profiles";

export const LOCAL_PROFILES_KEY = ["local-profiles"] as const;

const localProfilesQuery = () =>
  queryOptions({
    queryKey: LOCAL_PROFILES_KEY,
    queryFn: async (): Promise<LocalProfilesState | null> =>
      (await window.atlas.localProfiles?.list()) ?? null,
  });

export function useLocalProfiles(enabled: boolean) {
  return useQuery({ ...localProfilesQuery(), enabled });
}
