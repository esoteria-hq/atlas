// Home's test for first run, shared with the area pages so they agree.
import { useStore } from "@nanostores/react";
import type { DiscoveryStatus } from "../../../contract/generated";
import { useFirstDiscovery } from "../../api/first-discovery";
import { useMailAccount } from "../../api/mail";
import { useNeeds } from "../../api/needs";
import { $homeOutput } from "./HomeOutput";

export function asksForMailOf(
  discovery: Pick<DiscoveryStatus, "state"> | undefined,
  mail: { isSuccess: boolean; data: unknown },
): boolean {
  return discovery?.state === "waiting" && mail.isSuccess && mail.data === null;
}

export const connectFirstRun = (asksForMail: boolean, needs: number, output: string | null) =>
  asksForMail && needs === 0 && output !== "some";

export function useConnectFirstRun(): boolean {
  const discovery = useFirstDiscovery();
  const mail = useMailAccount();
  const { items } = useNeeds();
  const output = useStore($homeOutput);
  return connectFirstRun(asksForMailOf(discovery.data, mail), items.length, output);
}
