// Every change the Routines page makes: Off or Draft, Run it now, Delete, saving, a suggestion's
// Add.
// Ported from old Atlas apps/desktop/src/renderer/views/atlas/RoutinesScreen.tsx.
import type { RoutineTrigger } from "../../../contract/generated";
import type { ConnectFirst } from "./ConnectToRun";
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useRoutinesApi } from "../../api/engine-routines";
import {
  type Routine,
  RoutineRefusal,
  type RoutinesApi,
  ROUTINES_KEY,
  type RoutineSuggestion,
  type RoutinesRead,
  type RoutineToSave,
  type RunAnswer,
  type StopReasonInput,
  SUGGESTIONS_KEY,
  TEMPLATES_KEY,
  scheduleSaid,
} from "../../api/routines";
import { SETTINGS_KEY } from "../../api/settings";
import { toast, toastWithSilentUndo, toastWithUndo } from "../../components/toast";
import { attempt } from "../../lib/attempt";
import { lower } from "../../lib/words";
import { useOffline } from "../../store/reach";
import { focusOn } from "./focus-on";
import { cadenceOf, nextWhen } from "./routine-words";

const NOT_CONFIRMED = "Atlas could not confirm that change. Check the row before retrying.";

const whyNot = (problem: unknown, unknown: string) =>
  problem instanceof RoutineRefusal ? problem.message : unknown;

interface Pending {
  on?: boolean;
  muted?: boolean;
  deleted?: boolean;
}

function useReread() {
  const queries = useQueryClient();
  return async () => {
    await Promise.all([
      queries.invalidateQueries({ queryKey: ROUTINES_KEY }),
      queries.invalidateQueries({ queryKey: SUGGESTIONS_KEY }),
      queries.invalidateQueries({ queryKey: TEMPLATES_KEY }),
      queries.invalidateQueries({ queryKey: SETTINGS_KEY }),
    ]);
  };
}

export function useRoutineSwitches() {
  const routines = useRoutinesApi();
  const reread = useReread();
  const offline = useOffline();
  const [pending, setPending] = useState<Record<string, Pending>>({});
  const inflight = useRef(new Map<string, number>());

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
    void change(r.id, { deleted: false }, () => routines.restoreRoutine(r.id)).then(() =>
      focusOn(r.id),
    );
  const unshow = (r: Routine, stop?: StopReasonInput) =>
    change(r.id, { deleted: true }, () => routines.deleteRoutine(r.id, stop));

  return {
    shown: (rows: readonly Routine[]) =>
      rows
        .filter((r) => !pending[r.id]?.deleted)
        .map((r) => {
          const item = pending[r.id];
          if (!item) return r;
          return {
            ...r,
            ...(typeof item.on === "boolean" ? { on: item.on } : {}),
            ...(typeof item.muted === "boolean" ? { muted: item.muted } : {}),
          };
        }),
    set: (r: Routine, on: boolean, stop?: StopReasonInput) =>
      void change(r.id, { on }, () => routines.setRoutineOn(r.id, on, stop)),
    mute: routines.setRoutineMuted
      ? (r: Routine, muted: boolean) =>
          void change(r.id, { muted }, async () => {
            if (routines.setRoutineMuted) await routines.setRoutineMuted(r.id, muted);
          })
      : undefined,
    stop: routines.stopRoutine
      ? (r: Routine) =>
          void change(r.id, { on: false }, async () => {
            if (routines.stopRoutine) await routines.stopRoutine(r.id);
          })
      : undefined,
    remove: (r: Routine, stop?: StopReasonInput) =>
      void unshow(r, stop).then((done) => {
        if (!done) return;
        toastWithUndo(`Deleted ${r.name}.`, { label: `Delete ${r.name}`, run: () => restore(r) });
      }),
    unadd: (r: Routine) => void unshow(r),
  };
}

export function useRunNow() {
  const routines = useRoutinesApi();
  const reread = useReread();
  const offline = useOffline();
  const pressing = useRef(new Set<string>());
  const [nothing, setNothing] = useState<Record<string, { said: string; connect?: string | null }>>(
    {},
  );
  const run = async (r: Pick<Routine, "id" | "name">, options?: { dryRun?: boolean }) => {
    const key = options?.dryRun ? `${r.id}:dry` : r.id;
    if (pressing.current.has(key)) return;
    if (offline) {
      toast("Atlas hasn't answered yet, so nothing ran. Try again when it's back.");
      return;
    }
    pressing.current.add(key);
    const answer = await routines
      .runRoutine(r.id, options)
      .catch((problem: unknown) => ({ problem }));
    if (typeof answer === "string") {
      toast(
        options?.dryRun && answer === "started"
          ? `Running a read-only dry run of ${r.name}.`
          : runSaid(r.name, answer, r.id.startsWith("brief:")),
      );
    } else if ("nothing" in answer) {
      setNothing((said) => ({
        ...said,
        [r.id]: {
          said: answer.nothing,
          ...(answer.connect !== undefined ? { connect: answer.connect } : {}),
        },
      }));
      pressing.current.delete(key);
      return;
    } else toast(whyNot(answer.problem, `Atlas couldn't start ${r.name}. Try again.`));
    const read = await attempt(reread());
    pressing.current.delete(key);
    if (!read.ok) throw read.error;
  };
  return {
    run,
    nothing: (r: Pick<Routine, "id">): string | undefined =>
      nothing[r.id]?.connect ? undefined : nothing[r.id]?.said,
    connect: (r: Pick<Routine, "id">): ConnectFirst | undefined => {
      const said = nothing[r.id];
      return said?.connect ? { connector: said.connect, why: said.said } : undefined;
    },
  };
}

export function useResetRoutineMemory() {
  const routines = useRoutinesApi();
  const reread = useReread();
  const offline = useOffline();
  return async (r: Pick<Routine, "id" | "name">) => {
    if (offline) {
      toast("Atlas hasn't answered yet, so nothing changed. Try again when it's back.");
      return;
    }
    if (!routines.resetRoutineMemory) return;
    const done = await attempt(routines.resetRoutineMemory(r.id));
    if (!done.ok) {
      toast(whyNot(done.error, `Atlas couldn't reset ${r.name}'s memory. Try again.`));
      return;
    }
    toast(`Cleared remembered progress for ${r.name}.`);
    await reread();
  };
}

export function useFixRoutine() {
  const routines = useRoutinesApi();
  const reread = useReread();
  return async (r: Pick<Routine, "id" | "name">, answer?: string) => {
    const took = await routines.fixRoutine?.(r.id, answer).catch(() => false);
    const fixed =
      answer === undefined
        ? `${r.name} runs again now.`
        : `${r.name} runs again once Atlas adds your answer to it.`;
    toast(took ? fixed : `Atlas couldn't fix ${r.name}. Look again in a moment.`);
    await reread();
  };
}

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
  const routines = useRoutinesApi();
  const reread = useReread();
  const offline = useOffline();
  return async (routine: RoutineToSave): Promise<string | null> => {
    if (offline)
      return "Atlas hasn't answered yet, so nothing was saved. Try again when it's back.";
    const saved = await attempt(
      routine.suggestion
        ? addChanged(routines, routine.suggestion, routine)
        : routines.saveRoutine(routine),
    );
    if (!saved.ok) return "Atlas couldn't save that routine just now. Try again.";
    if (saved.value) return saved.value;
    if (routine.editing?.id) {
      toast(`Saved ${routine.name}.`);
      onSaved(routine.editing.id);
    }
    await reread();
    return null;
  };
}

/** Moves a routine to another time or day, the rest of it as it was, with Undo; whether it did. */
export function useMoveRoutine() {
  const routines = useRoutinesApi();
  const queries = useQueryClient();
  const reread = useReread();
  const offline = useOffline();
  const put = async (id: string, trigger: RoutineTrigger): Promise<Routine | null> => {
    if (offline) {
      toast("Atlas hasn't answered yet, so nothing moved. Try again when it's back.");
      return null;
    }
    // As the page last read it: an Undo saves over the move's own revision.
    const r = queries
      .getQueryData<RoutinesRead>(ROUTINES_KEY)
      ?.routines.find((each) => each.id === id);
    const task = r?.editing?.instruction;
    if (!r || !task) return null;
    const revision = r.editing?.revision;
    const saved = await attempt(
      routines.saveRoutine({
        editing: {
          id,
          ...(revision !== undefined ? { revision } : {}),
          on: r.on,
          preserveMemory: true,
        },
        name: r.name,
        task,
        description: r.does,
        trigger,
        endsAt: r.schedule?.endsAt ?? null,
        cadence: cadenceOf(trigger.kind === "schedule" ? scheduleSaid(trigger.cron) : "Once"),
      }),
    );
    if (!saved.ok || saved.value) {
      toast((saved.ok && saved.value) || `Atlas couldn't move ${r.name}. Try again.`);
      return null;
    }
    await reread();
    return r;
  };
  return async (id: string, trigger: RoutineTrigger, said: string): Promise<void> => {
    const was = await put(id, trigger);
    const before = was?.schedule?.trigger;
    if (!was || !before) return;
    toastWithUndo(`${was.name} now runs ${lower(said)}.`, {
      label: `Move ${was.name}`,
      run: () => {
        focusOn(id);
        // Moved to another day, the run that had focus is another one now.
        void put(id, before).then(() => focusOn(id));
      },
    });
  };
}

/** A suggestion added as the user changed it first; null once Atlas has it, else its refusal. */
async function addChanged(
  routines: RoutinesApi,
  id: string,
  routine: RoutineToSave,
): Promise<string | null> {
  try {
    await routines.addSuggestion(id, {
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

export function useSuggestionMoves() {
  const routines = useRoutinesApi();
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
    await routines.dismissSuggestion(s.id);
    toastWithUndo(`Dismissed ${s.name}. Atlas won't suggest it again for 30 days.`, {
      label: `Dismiss ${s.name}`,
      run: () =>
        void routines
          .restoreSuggestion(s.id)
          .then(reread, () => toast("Atlas couldn't bring that back."))
          .then(() => focusOn(s.id)),
    });
  };
  return {
    busy,
    add: (s: RoutineSuggestion) =>
      void press(
        s,
        async () => {
          await routines.addSuggestion(s.id);
          if (s.turnsOn) toast(`${s.name} is on: it runs ${s.cadence}.`);
        },
        `Atlas couldn't add ${s.name}. Try again.`,
      ),
    dismiss: (s: RoutineSuggestion) =>
      void press(s, () => dismiss(s), `Atlas couldn't dismiss ${s.name}. Try again.`),
  };
}

export function useAnnounceAdded(
  own: readonly Routine[] | null,
  onUndo: (r: Routine) => void,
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
    focusOn(added.id);
    const first = added.next ? ` Its first run is ${nextWhen(added.next, new Date(), zone)}.` : "";
    toastWithSilentUndo(`Added ${added.name}.${first}`, {
      label: `Add ${added.name}`,
      run: () => undo.current(added),
    });
  }, [own, fresh, zone]);
  return [freshId, setFresh];
}
