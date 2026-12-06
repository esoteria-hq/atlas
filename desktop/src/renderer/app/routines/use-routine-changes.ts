// Every change the Routines page makes (old Atlas apps/desktop/src/renderer/views/atlas/
// RoutinesScreen.tsx; old Atlas ADR-1749, ADR-1779, ADR-1902): Off or Draft, shown at once and
// kept until Atlas's fresh read lands (a change Atlas refused or couldn't confirm puts the row back
// and says why); Run it now, one press at a time, its answer a sentence; Delete with Undo; saving a
// routine; and a suggestion's Add and Dismiss. A routine of the rep's own that appears, from
// whatever added it, says so once with Undo. While Atlas hasn't answered, nothing changes and the
// page says why.
import type { ConnectFirst } from "./ConnectToRun";
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import {
  type Routine,
  RoutineRefusal,
  ROUTINES_KEY,
  type RoutineSuggestion,
  type RoutineToSave,
  type RunAnswer,
  SUGGESTIONS_KEY,
  TEMPLATES_KEY,
  UPCOMING_KEY,
} from "../../api/routines";
import { SETTINGS_KEY } from "../../api/settings";
import { type AtlasSources, useSources } from "../../api/sources";
import { toast, toastWithUndo } from "../../components/toast";
import { attempt } from "../../lib/attempt";
import { useOffline } from "../../store/reach";
import { nextWhen } from "./routine-words";

const NOT_CONFIRMED = "Atlas could not confirm that change. Check the row before retrying.";

/** What a change that didn't land says: Atlas's own reason when it refused, else `unknown`. */
const whyNot = (problem: unknown, unknown: string) =>
  problem instanceof RoutineRefusal ? problem.message : unknown;

/** How a row looks while a change to it is on its way. */
interface Pending {
  on?: boolean;
  deleted?: boolean;
}

/** Reads the routines and the suggestions again, and the settings: the morning brief's switch on
 * its row (`MorningBrief.tsx`) reads the built-in Morning brief's. */
function useReread() {
  const queries = useQueryClient();
  return async () => {
    await Promise.all([
      queries.invalidateQueries({ queryKey: ROUTINES_KEY }),
      queries.invalidateQueries({ queryKey: SUGGESTIONS_KEY }),
      queries.invalidateQueries({ queryKey: TEMPLATES_KEY }),
      queries.invalidateQueries({ queryKey: UPCOMING_KEY }),
      queries.invalidateQueries({ queryKey: SETTINGS_KEY }),
    ]);
  };
}

/** Off or Draft, and deleting: each row shows the change while it is on its way. */
export function useRoutineSwitches() {
  const sources = useSources();
  const reread = useReread();
  const offline = useOffline();
  const [pending, setPending] = useState<Record<string, Pending>>({});
  const inflight = useRef(new Map<string, number>());

  /** One routine's change, shown as `look` until it lands; true once Atlas has it. */
  const change = async (id: string, look: Pending, send: () => Promise<void>) => {
    if (offline) {
      toast("Atlas hasn't answered yet, so nothing changed. Try again when it's back.");
      return false;
    }
    setPending((all) => ({ ...all, [id]: { ...all[id], ...look } }));
    inflight.current.set(id, (inflight.current.get(id) ?? 0) + 1);
    const landed = await attempt(send().then(reread));
    if (!landed.ok) toast(whyNot(landed.error, NOT_CONFIRMED));
    const left = (inflight.current.get(id) ?? 1) - 1;
    inflight.current.set(id, left);
    if (left <= 0) {
      setPending((all) => Object.fromEntries(Object.entries(all).filter(([key]) => key !== id)));
    }
    return landed.ok;
  };

  const restore = (r: Routine) =>
    void change(r.id, { deleted: false }, () => sources.restoreRoutine(r.id));
  const unshow = (r: Routine) => change(r.id, { deleted: true }, () => sources.deleteRoutine(r.id));

  return {
    /** The rows as they look with the changes on their way. */
    shown: (rows: readonly Routine[]) =>
      rows
        .filter((r) => !pending[r.id]?.deleted)
        .map((r) => {
          const on = pending[r.id]?.on;
          return typeof on === "boolean" ? { ...r, on } : r;
        }),
    set: (r: Routine, on: boolean) =>
      void change(r.id, { on }, () => sources.setRoutineOn(r.id, on)),
    stop: sources.stopRoutine
      ? (r: Routine) =>
          void change(r.id, { on: false }, async () => {
            if (sources.stopRoutine) await sources.stopRoutine(r.id);
          })
      : undefined,
    remove: (r: Routine) =>
      void unshow(r).then((done) => {
        if (!done) return;
        toastWithUndo(`Deleted ${r.name}.`, { label: `Delete ${r.name}`, run: () => restore(r) });
      }),
    /** Takes back a routine just added, without a toast of its own. */
    unadd: (r: Routine) => void unshow(r),
  };
}

/** Run it now: what happened, in one toast; a second press waits for the first's answer. With
 * nothing for it to run on, `nothing` holds Atlas's sentence for that routine instead, to stand
 * where its Run it now was, or `connect` the connector it needs first, for a Connect card. */
export function useRunNow() {
  const sources = useSources();
  const reread = useReread();
  const offline = useOffline();
  const pressing = useRef(new Set<string>());
  const [nothing, setNothing] = useState<Record<string, { said: string; connect?: string | null }>>(
    {},
  );
  const run = async (r: Pick<Routine, "id" | "name">) => {
    if (pressing.current.has(r.id)) return;
    if (offline) {
      toast("Atlas hasn't answered yet, so nothing ran. Try again when it's back.");
      return;
    }
    pressing.current.add(r.id);
    const answer = await sources.runRoutine(r.id).catch((problem: unknown) => ({ problem }));
    if (typeof answer === "string") toast(runSaid(r.name, answer, r.id.startsWith("brief:")));
    else if ("nothing" in answer) {
      setNothing((said) => ({
        ...said,
        [r.id]: { said: answer.nothing, connect: answer.connect },
      }));
      pressing.current.delete(r.id);
      return;
    } else toast(whyNot(answer.problem, `Atlas couldn't start ${r.name}. Try again.`));
    const read = await attempt(reread());
    pressing.current.delete(r.id);
    if (!read.ok) throw read.error;
  };
  return {
    run,
    /** Atlas's sentence standing where Run it now was, when connecting nothing would help. */
    nothing: (r: Pick<Routine, "id">): string | undefined =>
      nothing[r.id]?.connect ? undefined : nothing[r.id]?.said,
    /** What to connect before it can run, as a Connect card. */
    connect: (r: Pick<Routine, "id">): ConnectFirst | undefined => {
      const said = nothing[r.id];
      return said?.connect ? { connector: said.connect, why: said.said } : undefined;
    },
  };
}

/** A stuck routine's fix from Routines: its answer, or Try again (also a Take over's Hand back);
 * Reconnect goes to Connectors instead. It runs once when it takes, an answer once Atlas has
 * written it into the routine. */
export function useFixRoutine() {
  const sources = useSources();
  const reread = useReread();
  return async (r: Pick<Routine, "id" | "name">, answer?: string) => {
    const took = await sources.fixRoutine?.(r.id, answer).catch(() => false);
    // An answer waits for Atlas to write it into the routine, which then runs.
    const fixed =
      answer === undefined
        ? `${r.name} runs again now.`
        : `${r.name} runs again once Atlas adds your answer to it.`;
    toast(took ? fixed : `Atlas couldn't fix ${r.name}. Look again in a moment.`);
    await reread();
  };
}

/** What Run it now did, in a sentence; a brief is a document, so it says where those go. */
export function runSaid(name: string, answer: Exclude<RunAnswer, object>, brief = false): string {
  return {
    started: brief
      ? `Writing ${name} now. It appears on Home under Today and in Documents.`
      : `Running ${name} now. Its result appears on Home.`,
    running: `${name} is already running.`,
    attached: `${name} will handle this in the run already waiting to start.`,
    off: `${name} is off, so it doesn't run. Turn it on first.`,
    saturated: `Atlas has too much work queued to start ${name} now. Try again in a few minutes.`,
    deduplicated: `${name} already ran for this, so Atlas didn't run it twice.`,
  }[answer];
}

/** New routine and Edit: null once Atlas has it, else what it answered. */
export function useSaveRoutine(onSaved: (id: string) => void) {
  const sources = useSources();
  const reread = useReread();
  const offline = useOffline();
  return async (routine: RoutineToSave): Promise<string | null> => {
    if (offline)
      return "Atlas hasn't answered yet, so nothing was saved. Try again when it's back.";
    const saved = await attempt(
      routine.suggestion
        ? addChanged(sources, routine.suggestion, routine)
        : sources.saveRoutine(routine),
    );
    if (!saved.ok) return "Atlas couldn't save that routine just now. Try again.";
    if (saved.value) return saved.value;
    if (routine.id) {
      toast(`Saved ${routine.name}.`);
      onSaved(routine.id);
    }
    await reread();
    return null;
  };
}

/** A suggestion added as the user changed it first; null once Atlas has it, else its refusal. */
async function addChanged(
  sources: AtlasSources,
  id: string,
  routine: RoutineToSave,
): Promise<string | null> {
  try {
    await sources.addSuggestion(id, {
      name: routine.name,
      instruction: routine.task,
      description: routine.description,
      trigger: routine.trigger,
    });
    return null;
  } catch (refused) {
    if (refused instanceof RoutineRefusal) return refused.message;
    throw refused;
  }
}

/** A suggestion's Add and Dismiss, one press at a time; Dismiss has Undo. An added routine of the
 * rep's own announces itself (useAnnounceAdded); one that switches a built-in back on says so. */
export function useSuggestionMoves() {
  const sources = useSources();
  const reread = useReread();
  const offline = useOffline();
  const [busy, setBusy] = useState<string | null>(null);
  const press = async (s: RoutineSuggestion, act: () => Promise<void>, failed: string) => {
    if (offline) {
      toast("Atlas hasn't answered yet. Add it when it's back.");
      return;
    }
    setBusy(s.id);
    const done = await attempt(act().then(reread));
    if (!done.ok) toast(whyNot(done.error, failed));
    setBusy(null);
  };
  const dismiss = async (s: RoutineSuggestion) => {
    await sources.dismissSuggestion(s.id);
    toastWithUndo(`Dismissed ${s.name}. Atlas won't suggest it again for 30 days.`, {
      label: `Dismiss ${s.name}`,
      run: () =>
        void sources
          .restoreSuggestion(s.id)
          .then(reread, () => toast("Atlas couldn't bring that back.")),
    });
  };
  return {
    busy,
    add: (s: RoutineSuggestion) =>
      void press(
        s,
        async () => {
          await sources.addSuggestion(s.id);
          if (s.turnsOn) toast(`${s.name} is on: it runs ${s.cadence}.`);
        },
        `Atlas couldn't add ${s.name}. Try again.`,
      ),
    dismiss: (s: RoutineSuggestion) =>
      void press(s, () => dismiss(s), `Atlas couldn't dismiss ${s.name}. Try again.`),
  };
}

/** A routine of the rep's own that wasn't there before says so once: its row flashes, and its
 * toast has Undo. The first read only seeds what is known: a page just opened is not one where
 * something just happened. */
export function useAnnounceAdded(
  own: readonly Routine[] | null,
  onUndo: (r: Routine) => void,
  /** The list was read from the engine after the page opened (R57): the kept page copy a page
   * draws first is never the baseline, so a routine merely newer than the copy is not "added". */
  fresh = true,
  /** The user's time zone, whose clock the toast says the first run on. */
  zone?: string | null,
): [string | null, (id: string | null) => void] {
  const [freshId, setFresh] = useState<string | null>(null);
  const seen = useRef<Set<string> | null>(null);
  const undo = useRef(onUndo);
  useEffect(() => {
    undo.current = onUndo;
  });
  useEffect(() => {
    if (!own || !fresh) return;
    const known = seen.current;
    seen.current = new Set([...(known ?? []), ...own.map((r) => r.id)]);
    const added = known && own.find((r) => !known.has(r.id));
    if (!added) return;
    // eslint-disable-next-line react-you-might-not-need-an-effect/no-derived-state -- the row's flash goes with the toast the arrival raises, both said once as the list changes
    setFresh(added.id);
    const first = added.next ? ` Its first run is ${nextWhen(added.next, new Date(), zone)}.` : "";
    toastWithUndo(`Added ${added.name}.${first}`, {
      label: `Add ${added.name}`,
      run: () => undo.current(added),
    });
  }, [own, fresh, zone]);
  return [freshId, setFresh];
}
