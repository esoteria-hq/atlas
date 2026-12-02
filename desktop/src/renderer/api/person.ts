// The reminders the user sets about someone from their Rolodex page (old Atlas
// apps/desktop/src/renderer/lib/api/crm.ts reminders), by their address: a note to the user, never
// sent to them.
import { useQuery } from "@tanstack/react-query";
import { kept } from "./page-copy";
import { useSources } from "./sources";

/** A note to the user about someone, never sent to them. */
export interface PersonReminder {
  id: string;
  email: string;
  /** YYYY-MM-DD. */
  day: string;
  /** When it surfaces (ISO). */
  at: string;
  what: string;
}

/** What a reminder is set from: the user's words ("remind me to call Julia Monday"), or a day and
 * what to do. */
export type ReminderAsk = { email: string } & ({ text: string } | { day: string; what: string });

/** The reminders still to come about someone, soonest first; kept, so their Rolodex page opens
 * with them (ESO-484). */
export function useReminders(email: string | null) {
  const sources = useSources();
  return useQuery({
    queryKey: ["people", "reminders", email],
    queryFn: () => sources.reminders(email ?? ""),
    enabled: email !== null,
    ...kept,
  });
}
