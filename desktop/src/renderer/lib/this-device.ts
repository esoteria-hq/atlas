// This computer's id on the device line, as main says it: what a card or setting about one computer
// checks to know whether it is this one. The window reads it as it opens (`MainWindow`), so a card
// drawn later knows at once.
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
