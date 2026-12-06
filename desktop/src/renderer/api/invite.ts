// The user's invite link as the gateway answers it; null with no gateway or no invites.
import { useQuery } from "@tanstack/react-query";
import type { InviteView } from "../../contract/generated";

const AGAIN_MS = 60_000;

export function useInvite() {
  return useQuery<InviteView | null>({
    queryKey: ["invite"],
    queryFn: () => window.atlas.account.invite(),
    refetchInterval: AGAIN_MS,
    staleTime: 10_000,
  });
}
