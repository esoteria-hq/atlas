// The user's invite link as the gateway answers it (window.atlas.account.invite; atlas/api/
// contracts/invite.py): the link, its places left and who joined through it, read when Settings'
// Invite is looked at and again every minute while it is, so a guest who joins at the party
// shows. Null where no gateway answers (development) or the server has no invites.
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
