// A fake of the user's routines behind the sources; every change is recorded and kept.
import type {
  Routine,
  RoutineReading,
  RoutinesApi,
  RoutineSuggestion,
  RoutineTemplate,
  RunAnswer,
} from "../../src/renderer/api/routines";

export class FakeRoutines {
  /** Every change, in order. */
  readonly calls: string[] = [];
  /** Every sentence Atlas was asked to read. */
  readonly readings: string[] = [];
  /** True makes every read of the routines fail, as when Atlas can't be reached. */
  failing = false;
  /** What Run it now answers. */
  runAnswer: RunAnswer = "started";
  /** What Atlas makes of a sentence; by default a Friday routine named for its first words. */
  read: (sentence: string) => RoutineReading = (sentence) => ({
    name: "Deals gone quiet",
    description: "The deals that went quiet this week.",
    trigger: { kind: "schedule", cron: "0 16 * * 5" },
    scheduleSaid: "Every Friday at 4 pm",
    task: sentence.replace(/^every friday at 4,\s*/i, ""),
  });
  private readonly deleted = new Map<string, Routine>();
  private readonly dismissed = new Map<string, RoutineSuggestion>();

  constructor(
    public routines: Routine[],
    public suggestions: RoutineSuggestion[] = [],
    /** What Atlas lists to start from; a template's live suggestion is the one of its id. */
    public templates: readonly RoutineTemplate[] = [],
  ) {}

  get sources(): Partial<RoutinesApi> {
    const note = (call: string) => {
      this.calls.push(call);
    };
    return {
      routines: async () => {
        if (this.failing) throw new Error("Atlas can't be reached");
        return { routines: this.routines };
      },
      setRoutineOn: async (id, on, stop) => {
        note(`${on ? "draft" : "off"} ${id}${stop?.reason ? ` (${stop.reason})` : ""}`);
        this.routines = this.routines.map((r) =>
          r.id === id
            ? {
                ...r,
                on,
                stopReason: on ? null : (stop?.reason ?? null),
                stopNote: on ? null : (stop?.note ?? null),
              }
            : r,
        );
      },
      setRoutineMuted: async (id, muted) => {
        note(`${muted ? "mute" : "unmute"} ${id}`);
        this.routines = this.routines.map((r) => (r.id === id ? { ...r, muted } : r));
      },
      fixRoutine: async (id, answer) => {
        note(answer ? `answer ${id} ${answer}` : `fix ${id}`);
        this.routines = this.routines.map((r) => (r.id === id ? { ...r, stuck: null } : r));
        return true;
      },
      deleteRoutine: async (id, stop) => {
        note(
          `delete ${id}${stop?.reason ? ` (${stop.reason}${stop.note ? `: ${stop.note}` : ""})` : ""}`,
        );
        const gone = this.routines.find((r) => r.id === id);
        if (gone) this.deleted.set(id, gone);
        this.routines = this.routines.filter((r) => r.id !== id);
      },
      restoreRoutine: async (id) => {
        note(`restore ${id}`);
        const back = this.deleted.get(id);
        if (back) this.routines = [back, ...this.routines];
      },
      runRoutine: async (id, options) => {
        note(options?.dryRun ? `dry_run ${id}` : `run ${id}`);
        return this.runAnswer;
      },
      resetRoutineMemory: async (id) => {
        note(`reset_memory ${id}`);
      },
      readRoutine: async (sentence, routineId) => {
        this.readings.push(routineId ? `${routineId}: ${sentence}` : sentence);
        return this.read(sentence);
      },
      saveRoutine: async (draft) => {
        const editId = draft.editing?.id;
        note(`save ${editId ?? "new"} ${draft.name}: ${draft.cadence}`);
        const id = editId ?? `own-${this.routines.length + 1}`;
        const saved: Routine = {
          id,
          name: draft.name,
          does: draft.description,
          editing: { instruction: draft.task },
          cadence: draft.cadence,
          builtIn: false,
          on: true,
          muted: false,
          stopReason: null,
          stopNote: null,
          runCount: 0,
          failureCount: 0,
          checkScript:
            draft.trigger.kind === "schedule" ? (draft.trigger.check_script ?? null) : null,
          next: null,
          running: false,
          hasRuns: true,
          runsLeftOut: false,
          runs: [],
        };
        this.routines = editId
          ? this.routines.map((r) => (r.id === id ? { ...r, ...saved, runs: r.runs } : r))
          : [saved, ...this.routines];
        return null;
      },
      routineSuggestions: async () => this.suggestions,
      routineTemplates: async () =>
        this.templates.map((t) => ({
          ...t,
          suggestion: this.suggestions.find((s) => s.id === t.id) ?? null,
        })),
      addSuggestion: async (id, changed) => {
        const cron = changed?.trigger.kind === "schedule" ? changed.trigger.cron : "";
        note(
          changed ? `add ${id} as ${changed.name}: ${cron}, ${changed.instruction}` : `add ${id}`,
        );
        const offer = this.suggestions.find((s) => s.id === id);
        this.suggestions = this.suggestions.filter((s) => s.id !== id);
        if (!offer) return;
        this.routines = [
          {
            id: `own-${id}`,
            name: changed?.name ?? offer.name,
            display: { area: offer.area ?? null },
            does: changed?.description ?? offer.what,
            cadence: offer.cadence,
            builtIn: false,
            on: true,
            muted: false,
            stopReason: null,
            stopNote: null,
            runCount: 0,
            failureCount: 0,
            checkScript: null,
            next: null,
            running: false,
            hasRuns: true,
            runsLeftOut: false,
            runs: [],
          },
          ...this.routines,
        ];
      },
      dismissSuggestion: async (id) => {
        note(`dismiss ${id}`);
        const offer = this.suggestions.find((s) => s.id === id);
        if (offer) this.dismissed.set(id, offer);
        this.suggestions = this.suggestions.filter((s) => s.id !== id);
      },
      restoreSuggestion: async (id) => {
        note(`restore suggestion ${id}`);
        const back = this.dismissed.get(id);
        if (back) this.suggestions = [...this.suggestions, back];
      },
    };
  }
}
