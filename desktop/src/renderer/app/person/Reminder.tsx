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
import { dayKeyOf } from "../../lib/time";
import { useChatStores } from "../session";
import { useNow } from "../../lib/use-now";
import { lower } from "../../lib/words";
import { reminderWhen } from "./reminder-words";
import { waitsForAtlas } from "../rolodex";
import { FIELD_LABEL } from "../../components/ui/field";

const OFFLINE = "Atlas hasn't answered yet, so no reminder is set yet. Ask again when it's back.";

export function useReminder(email: string | null, first: string, offline: boolean) {
  const reminders = useRemindersApi();
  const queries = useQueryClient();
  const reminder = useReminders(email).data?.[0] ?? null;
  const reload = () => void queries.invalidateQueries({ queryKey: ["people", "reminders", email] });
  const slot = `reminder-${email}`;

  const set = async (ask: ReminderAsk): Promise<boolean> => {
    if (offline) {
      toast(OFFLINE);
      return false;
    }
    try {
      const { reminder: set, existed } = await reminders.setReminder(ask);
      reload();
      if (existed) {
        toast(
          `You already have a reminder about ${first} for ${reminderWhen(set)}: ${lower(set.what)}.`,
        );
      } else {
        toastWithSilentUndo(
          `Reminder set for ${reminderWhen(set)}: ${lower(set.what)}. Nothing goes to ${first}.`,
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
    reload();
    const when = reminderWhen(canceled);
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
                reload();
                toast(`Reminder back for ${when}.`, { slot });
              },
              () => toast("Atlas couldn't bring that reminder back. Set it again from the page."),
            ),
      },
      { slot },
    );
  };

  return {
    reminder,
    set,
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
  onSet,
  onClose,
}: {
  email: string;
  first: string;
  offline: boolean;
  onSet: (ask: ReminderAsk) => Promise<boolean>;
  onClose: () => void;
}) {
  const { unsent } = useChatStores();
  const kept = { what: `reminder-what:${email}`, day: `reminder-day:${email}` };
  const [what, setWhat] = useState(() => unsent.get(kept.what));
  const [day, setDay] = useState(() => unsent.get(kept.day) || nextWorkday(new Date()));
  const [busy, setBusy] = useState(false);
  const today = dayKeyOf(useNow(60_000));
  const go = async () => {
    if (busy || !day || day < today) return;
    setBusy(true);
    const ok = await onSet({ email, day, what: what.trim() || `Follow up with ${first}` });
    setBusy(false);
    if (!ok) return;
    unsent.set(kept.what, "");
    unsent.set(kept.day, "");
    onClose();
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
            {busy ? "Setting…" : "Set the reminder"}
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
          unsent.set(kept.what, event.target.value);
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
            unsent.set(kept.day, picked);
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
