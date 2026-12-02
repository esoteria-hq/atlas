// Home's test for first run (REDESIGN-R5 14, R30), shared with the area pages so the profile is in
// first run or not as one thing (R209): the first look still waits on an email (`waiting`, asked
// only while no mailbox is connected), and nothing needs the user and nothing is in Today's output.
import { useStore } from "@nanostores/react";
import type { DiscoveryStatus } from "../../../contract/generated";
import { useFirstDiscovery } from "../../api/first-discovery";
import { useMailAccount } from "../../api/mail";
import { useNeeds } from "../../api/needs";
import { $homeOutput } from "./HomeOutput";

/** Whether the first look asks for the user's email: it waits, and no mailbox is connected. */
export function asksForMailOf(
  discovery: Pick<DiscoveryStatus, "state"> | undefined,
  mail: { isSuccess: boolean; data: unknown },
): boolean {
  return discovery?.state === "waiting" && mail.isSuccess && mail.data === null;
}

/** First run asking for email: it asks, and the profile is quiet (nothing needs the user, nothing
 * in Today's output). */
export const connectFirstRun = (asksForMail: boolean, needs: number, output: string | null) =>
  asksForMail && needs === 0 && output !== "some";

/** Whether the whole profile is in first run asking for email, by Home's own test. */
export function useConnectFirstRun(): boolean {
  const discovery = useFirstDiscovery();
  const mail = useMailAccount();
  const { items } = useNeeds();
  const output = useStore($homeOutput);
  return connectFirstRun(asksForMailOf(discovery.data, mail), items.length, output);
}
