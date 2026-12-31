// A reminder about someone, set from their page and shown as the page's line until its day.
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import {
  type PersonReminder,
  type ReminderAsk,
  useReminders,
  useRemindersApi,
} from "../../api/person";
import { Modal, ModalField } from "../../components/modal";
import { toast, toastWithSilentUndo, toastWithUndo } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { DateField } from "../../components/ui/date-field";
import { useRepZone } from "../../api/settings";
import { dayOf } from "../../lib/day-clock";
import { dayKeyIn, dayKeyOf } from "../../lib/time";
import { after } from "../../lib/timers";
import { useChatStores } from "../session";
import { useNow } from "../../lib/use-now";
import { lower } from "../../lib/words";
import { reminderWhen } from "./reminder-words";
import { waitsForAtlas } from "../rolodex";
import { focusFree } from "../shell/keep-place";
import { FIELD_LABEL } from "../../components/ui/field";

const OFFLINE = "Atlas hasn't answered yet, so no reminder is set yet. Ask again when it's back.";

export function useReminder(email: string | null, first: string, offline: boolean) {
  const reminders = useRemindersApi();
  const zone = useRepZone();
  const queries = useQueryClient();
  const reminder = useReminders(email).data?.[0] ?? null;
  const reload = () => queries.invalidateQueries({ queryKey: ["people", "reminders", email] });
  const slot = `reminder-${email}`;

  const set = async (ask: ReminderAsk): Promise<boolean> => {
    if (offline) {
      toast(OFFLINE);
      return false;
    }
    try {
      const { reminder: set, existed } = await reminders.setReminder(ask);
      await reload();
      if (existed) {
        toast(
          `You already have a reminder about ${first} for ${reminderWhen(set, zone)}: ${lower(set.what)}.`,
        );
      } else {
        toastWithSilentUndo(
          `Reminder set for ${reminderWhen(set, zone)}: ${lower(set.what)}. Nothing goes to ${first}.`,
          { label: "Set reminder", run: () => void cancel(set, true) },
          { slot },
        );
      }
      return true;
    } catch {
      toast("Atlas couldn't set that reminder. Nothing changed; try again.");
      return false;
    }
  };

  const cancel = async (canceled: PersonReminder, isUndo = false) => {
    try {
      await reminders.cancelReminder(canceled.id);
    } catch {
      toast("Atlas couldn't cancel that reminder. It is still set; try again.");
      return;
    }
    void reload();
    const when = reminderWhen(canceled, zone);
    if (isUndo) {
      toast(`Undone: no reminder for ${when}.`, { slot });
      return;
    }
    toastWithUndo(
      `Reminder for ${when} canceled.`,
      {
        label: "Cancel reminder",
        run: () =>
          void reminders
            .setReminder({ email: canceled.email, day: canceled.day, what: canceled.what })
            .then(
              () => {
                void reload();
                toast(`Reminder back for ${when}.`, { slot });
              },
              () => toast("Atlas couldn't bring that reminder back. Set it again from the page."),
            ),
      },
      { slot },
    );
  };

  /** Carries the reminder to another day: the new one is set before the old one goes. */
  const move = async (day: string, words?: string): Promise<boolean> => {
    if (!reminder || !email) return false;
    const what = words ?? reminder.what;
    if (waitsForAtlas(offline)) return false;
    if (day === reminder.day && what === reminder.what) return true;
    const was = reminder;
    try {
      const { reminder: moved } = await reminders.setReminder({ email, day, what });
      if (moved.id !== was.id) await reminders.cancelReminder(was.id);
      await queries.invalidateQueries({ queryKey: ["people", "reminders", email] });
      toastWithUndo(
        `Reminder moved to ${reminderWhen(moved, zone)}.`,
        {
          label: "Move reminder",
          run: () =>
            void reminders
              .setReminder({ email, day: was.day, what: was.what })
              .then(() => reminders.cancelReminder(moved.id))
              .then(
                () => {
                  void reload();
                  toast(`Reminder back on ${reminderWhen(was, zone)}.`, { slot });
                },
                () => toast("Atlas couldn't move that reminder back. Try again from the page."),
              ),
        },
        { slot },
      );
      return true;
    } catch {
      void reload();
      toast("Atlas couldn't move that reminder. Try again.");
      return false;
    }
  };

  return {
    reminder,
    set,
    move,
    cancelSet: () => {
      if (!reminder) return;
      if (!waitsForAtlas(offline)) void cancel(reminder);
    },
  };
}

function nextWorkday(now: Date): string {
  const day = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1);
  while (day.getDay() === 0 || day.getDay() === 6) day.setDate(day.getDate() + 1);
  return dayKeyOf(day);
}

export function ReminderSheet({
  email,
  first,
  offline,
  on = null,
  carried = null,
  onSet,
  onMove,
  onClose,
}: {
  email: string;
  first: string;
  offline: boolean;
  /** The day it opens on, where one was picked on the line. */
  on?: string | null;
  /** The reminder being changed, rather than a new one. */
  carried?: PersonReminder | null;
  onMove: (day: string, what: string) => Promise<boolean>;
  onSet: (ask: ReminderAsk) => Promise<boolean>;
  onClose: () => void;
}) {
  const { unsent } = useChatStores();
  const zone = useRepZone();
  const kept = { what: `reminder-what:${email}`, day: `reminder-day:${email}` };
  const [what, setWhat] = useState(() => carried?.what ?? unsent.get(kept.what));
  const [day, setDay] = useState(
    () => carried?.day ?? on ?? (unsent.get(kept.day) || nextWorkday(dayOf(Date.now(), zone))),
  );
  const [busy, setBusy] = useState(false);
  const today = dayKeyIn(useNow(60_000), zone);
  const go = async () => {
    if (busy || !day || day < today) return;
    setBusy(true);
    const words = what.trim() || `Follow up with ${first}`;
    const ok = await (carried ? onMove(day, words) : onSet({ email, day, what: words }));
    setBusy(false);
    if (!ok) return;
    unsent.set(kept.what, "");
    unsent.set(kept.day, "");
    onClose();
    // It stands on its day now, so that is where the user is, unless they have gone on since: a
    // window opened meanwhile would take the focus back with its field's words picked, to be typed
    // over.
    after(60, () => {
      const landed = document.querySelector<HTMLElement>("[data-carry]");
      if (landed && focusFree(landed.closest("main"))) landed.focus();
    });
  };
  return (
    <Modal
      size="sm"
      title={`Remind me about ${first}`}
      onClose={onClose}
      foot={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button
            keepWidth
            variant="primary"
            disabled={busy || offline || !day || day < today}
            title={offline ? OFFLINE : undefined}
            aria-busy={busy}
            onClick={() => void go()}
          >
            {busy ? "Setting…" : carried ? "Change the reminder" : "Set the reminder"}
          </Button>
        </>
      }
    >
      <ModalField
        label="What to do"
        maxLength={200}
        value={what}
        placeholder={`Follow up with ${first}`}
        onChange={(event) => {
          setWhat(event.target.value);
          if (!carried) unsent.set(kept.what, event.target.value);
        }}
        onKeyDown={(event) => {
          if (event.key === "Enter" && !event.nativeEvent.isComposing) {
            event.preventDefault();
            void go();
          }
        }}
      />
      <div className="flex flex-col gap-1.5">
        <span aria-hidden="true" className={FIELD_LABEL}>
          On
        </span>
        <DateField
          aria-label="On"
          min={today}
          value={day}
          onChange={(picked) => {
            setDay(picked);
            if (!carried) unsent.set(kept.day, picked);
          }}
          className="w-full"
        />
      </div>
      <span className="text-faint leading-[1.45] text-ink-3">
        It shows on {first}'s page until then. Nothing goes to {first}.
      </span>
    </Modal>
  );
}
