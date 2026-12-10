// The user's mailbox Atlas is signed in to, read where a page needs to know whether mail is
// connected.
import { queryOptions, useQuery } from "@tanstack/react-query";
import type { MailProvider } from "../../contract/generated";
import type { ConnectorsApi } from "./connectors";
import { useConnectorsApi } from "./engine-connectors";
import { kept } from "./page-copy";

export type { MailProvider };

/** A connected mailbox: who signed in, and with whom. */
export interface ConnectedMailAccount {
  provider: MailProvider;
  account: string;
}

export const MAIL_ACCOUNT_KEY = ["mail-account"] as const;

export function useMailAccount() {
  return useQuery(mailAccountQuery(useConnectorsApi()));
}

export const mailAccountQuery = (sources: Pick<ConnectorsApi, "mailAccount">) =>
  queryOptions({ queryKey: MAIL_ACCOUNT_KEY, queryFn: () => sources.mailAccount(), ...kept });
