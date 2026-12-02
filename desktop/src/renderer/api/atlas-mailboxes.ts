// The rep's Atlas mailboxes as Settings → Account lists them (`atlas_mailbox.list`): each one's
// address, how it stands and when it ends, the soonest first. Null where this Atlas keeps none.
import { useQuery } from "@tanstack/react-query";
import type { AtlasMailbox } from "../../contract/generated";
import { useSources } from "./sources";

export type { AtlasMailbox };

export const ATLAS_MAILBOXES_KEY = ["atlas-mailboxes"] as const;

export function useAtlasMailboxes() {
  const sources = useSources();
  return useQuery({ queryKey: ATLAS_MAILBOXES_KEY, queryFn: () => sources.atlasMailboxes() });
}
