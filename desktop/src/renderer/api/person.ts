// The reminders the user sets about someone from their Rolodex page: notes to the user, never sent.
import { useQuery } from "@tanstack/react-query";
import { defineEngineApi, useEngineApi } from "./engine-api";
import { kept } from "./page-copy";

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

export interface RemindersApi {
  reminders(email: string): Promise<PersonReminder[]>;
  /** `existed` when the same reminder was already set. */
  setReminder(ask: ReminderAsk): Promise<{ reminder: PersonReminder; existed: boolean }>;
  cancelReminder(id: string): Promise<void>;
}

const notYet = async (): Promise<never> => {
  throw new Error("Atlas can't change this here yet");
};

const EMPTY_REMINDERS: RemindersApi = {
  reminders: async () => [],
  setReminder: notYet,
  cancelReminder: notYet,
};

export const remindersApi = defineEngineApi<RemindersApi>("reminders", () => EMPTY_REMINDERS);

export function useRemindersApi(): RemindersApi {
  return useEngineApi(remindersApi);
}

/** The reminders still to come about someone, soonest first; kept, so their Rolodex page opens
 * with them. */
export function useReminders(email: string | null) {
  const api = useRemindersApi();
  return useQuery({
    queryKey: ["people", "reminders", email],
    queryFn: () => api.reminders(email ?? ""),
    enabled: email !== null,
    ...kept,
  });
}
