// This computer's id on the device line, as main says it.
import { queryOptions, useQuery } from "@tanstack/react-query";

/** This computer's id, which never changes while the window is open. */
export const thisDeviceQuery = queryOptions({
  queryKey: ["this-device"],
  queryFn: () => window.atlas.thisDevice(),
  staleTime: Infinity,
});

/** This computer's id, once main says it; null until then. */
export function useThisDevice(): string | null {
  return useQuery(thisDeviceQuery).data ?? null;
}
