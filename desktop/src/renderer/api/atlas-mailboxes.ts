// The user's Atlas mailboxes as Settings → Account lists them, soonest to end first; null where
// none are kept.
import { useQuery } from "@tanstack/react-query";
import type { AtlasMailbox } from "../../contract/generated";
import { useAccountApi } from "./engine-account";

export type { AtlasMailbox };

export const ATLAS_MAILBOXES_KEY = ["atlas-mailboxes"] as const;

export function useAtlasMailboxes() {
  const account = useAccountApi();
  return useQuery({ queryKey: ATLAS_MAILBOXES_KEY, queryFn: () => account.atlasMailboxes() });
}
