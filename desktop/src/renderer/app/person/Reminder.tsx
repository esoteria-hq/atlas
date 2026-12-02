// A reminder about someone (old Atlas apps/desktop/src/renderer/views/atlas/PersonReminder.tsx;
// old Atlas ADR-1782): set from their page (Remind me, or said in their ask box: "remind me to call
// Julia Monday"), shown as the page's line until its day, canceled with Undo. A note to the rep:
// nothing is ever written to them.
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { type PersonReminder, type ReminderAsk, useReminders } from "../../api/person";
import { useSources } from "../../api/sources";
import { Drawer, DrawerField } from "../../components/drawer";
import { toast, toastWithUndo } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { dayKeyOf } from "../../lib/time";
import { useChatStores } from "../session";
import { lower } from "../../lib/words";
import { reminderWhen } from "./reminder-words";
import { waitsForAtlas } from "../rolodex";

const OFFLINE = "Atlas hasn't answered yet, so no reminder is set yet. Ask again when it's back.";

/** The reminder still to come about someone (the soonest), and setting and canceling one, each
 * said in a toast with Undo. */
export function useReminder(email: string | null, first: string, offline: boolean) {
  const sources = useSources();
  const queries = useQueryClient();
  const reminder = useReminders(email).data?.[0] ?? null;
  const reload = () => void queries.invalidateQueries({ queryKey: ["people", "reminders", email] });
  const slot = `reminder-${email}`;

  /** False when nothing was set (offline, or it failed), so the rep's words stay. */
  const set = async (ask: ReminderAsk): Promise<boolean> => {
    if (offline) {
      toast(OFFLINE);
      return false;
    }
    try {
      const { reminder: set, existed } = await sources.setReminder(ask);
      reload();
      if (existed) {
        toast(
          `You already have a reminder about ${first} for ${reminderWhen(set)}: ${lower(set.what)}.`,
        );
      } else {
        toastWithUndo(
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

  /** An Undo of a reminder just set offers no Undo of its own. */
  const cancel = async (canceled: PersonReminder, isUndo = false) => {
    try {
      await sources.cancelReminder(canceled.id);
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
          void sources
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

/** The next working day here: the day a reminder with none said falls on. */
function nextWorkday(now: Date): string {
  const day = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1);
  while (day.getDay() === 0 || day.getDay() === 6) day.setDate(day.getDate() + 1);
  return dayKeyOf(day);
}

/** Remind me: what to do and the day, then Set. */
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
  // What was typed stays when the drawer closes, until the reminder is set.
  const { unsent } = useChatStores();
  const kept = { what: `reminder-what:${email}`, day: `reminder-day:${email}` };
  const [what, setWhat] = useState(() => unsent.get(kept.what));
  const [day, setDay] = useState(() => unsent.get(kept.day) || nextWorkday(new Date()));
  const [busy, setBusy] = useState(false);
  // eslint-disable-next-line react/purity -- a clock read in render, until ESO-308 moves it to useNow
  const today = dayKeyOf(new Date());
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
    <Drawer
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
      <DrawerField
        label="What to do"
        alone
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
      <DrawerField
        label="On"
        alone
        type="date"
        min={today}
        value={day}
        onChange={(event) => {
          setDay(event.target.value);
          unsent.set(kept.day, event.target.value);
        }}
      />
      <span className="text-faint leading-[1.45] text-ink-3">
        It shows on {first}'s page until then. Nothing goes to {first}.
      </span>
    </Drawer>
  );
}
