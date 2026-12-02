// The rep's mailbox Atlas is signed in to (old Atlas apps/desktop/src/renderer/views/atlas/
// FirstRunConnect.tsx), read where a page needs to know whether mail is connected.
import { queryOptions, useQuery } from "@tanstack/react-query";
import type { MailProvider } from "../../contract/generated";
import { kept } from "./page-copy";
import { type AtlasSources, useSources } from "./sources";

export type { MailProvider };

/** A connected mailbox: who signed in, and with whom. */
export interface MailAccount {
  provider: MailProvider;
  account: string;
}

/** The mailbox's read, for what changes it to read again. */
export const MAIL_ACCOUNT_KEY = ["mail-account"] as const;

export function useMailAccount() {
  return useQuery(mailAccountQuery(useSources()));
}

export const mailAccountQuery = (sources: Pick<AtlasSources, "mailAccount">) =>
  queryOptions({ queryKey: MAIL_ACCOUNT_KEY, queryFn: () => sources.mailAccount(), ...kept });
