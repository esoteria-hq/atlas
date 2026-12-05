// Finance's money picture (`finance.picture`): the money apps read now. Asked when Finance opens
// and when the user presses Read again, never on a timer, on the window coming to the front or on
// reconnecting; and kept nowhere, not in the page copy and not once Finance closes
// (docs/adr/2026-11-18-the-round-never-reads-money-apps.md).
import { queryOptions, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import type { FinancePicture } from "../../contract/generated";
import type { EngineClient } from "../../shared/engine-client";
import { useEngine } from "./engine-context";

export const PICTURE_KEY = ["finance-picture"] as const;

export const financePictureQuery = (engine: EngineClient) =>
  queryOptions({
    queryKey: PICTURE_KEY,
    queryFn: (): Promise<FinancePicture> => engine.request("finance.picture", {}),
    staleTime: Number.POSITIVE_INFINITY,
    gcTime: 0,
    refetchOnMount: false,
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
  });

/** The picture, asked only while `asked` (Finance's Money drawn, a money app connected). Once it
 * stops being asked it is dropped, so the next ask reads the apps again. */
export function useFinancePicture(asked: boolean) {
  const client = useQueryClient();
  // The area page stays mounted from one area to the next, so leaving Finance only stops asking.
  useEffect(() => {
    if (!asked) return;
    return () => client.removeQueries({ queryKey: PICTURE_KEY });
  }, [asked, client]);
  return useQuery({ ...financePictureQuery(useEngine()), enabled: asked });
}

/** Read the picture again: the user's refresh. */
export function useReadPictureAgain(): () => void {
  const client = useQueryClient();
  return () => void client.refetchQueries({ queryKey: PICTURE_KEY });
}
