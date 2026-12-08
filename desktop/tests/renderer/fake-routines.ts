// A fake of the user's routines behind the sources; every change is recorded and kept.
import type {
  Routine,
  RoutineReading,
  RoutineSuggestion,
  RoutineTemplate,
  RunAnswer,
  Upcoming,
} from "../../src/renderer/api/routines";
import type { AtlasSources } from "../../src/renderer/api/sources";
import { dayKeyOf } from "../../src/renderer/lib/time";

export class FakeRoutines {
  /** Every change, in order. */
  readonly calls: string[] = [];
  /** Every sentence Atlas was asked to read. */
  readonly readings: string[] = [];
  /** True makes every read of the routines fail, as when Atlas can't be reached. */
  failing = false;
  /** What Run it now answers. */
  runAnswer: RunAnswer = "started";
  /** What Atlas says runs next; by default each routine that is on and not stuck at its next
   * run, under its day. */
  upcoming: Upcoming | null = null;
  /** The days each read of what runs next asked for. */
  readonly upcomingAsked: number[] = [];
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

  private projected(): Upcoming {
    const runs = this.routines
      .filter((r) => r.on && !r.stuck && r.next && !r.builtIn)
      .map((r) => ({ key: r.id, name: r.name, at: r.next ?? "" }))
      .sort((a, b) => a.at.localeCompare(b.at));
    const day = (at: string) => dayKeyOf(new Date(at));
    return {
      days: [...new Set(runs.map((one) => day(one.at)))].map((date) => ({
        date,
        runs: runs.filter((one) => day(one.at) === date),
      })),
      calendarUnread: false,
      next: runs[0] ? { name: runs[0].name, at: runs[0].at } : null,
    };
  }

  get sources(): Partial<AtlasSources> {
    const note = (call: string) => {
      this.calls.push(call);
    };
    return {
      routines: async () => {
        if (this.failing) throw new Error("Atlas can't be reached");
        return { routines: this.routines };
      },
      setRoutineOn: async (id, on) => {
        note(`${on ? "draft" : "off"} ${id}`);
        this.routines = this.routines.map((r) => (r.id === id ? { ...r, on } : r));
      },
      fixRoutine: async (id, answer) => {
        note(answer ? `answer ${id} ${answer}` : `fix ${id}`);
        this.routines = this.routines.map((r) => (r.id === id ? { ...r, stuck: null } : r));
        return true;
      },
      deleteRoutine: async (id) => {
        note(`delete ${id}`);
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
        note(`save ${draft.id ?? "new"} ${draft.name}: ${draft.cadence}`);
        const id = draft.id ?? `own-${this.routines.length + 1}`;
        const saved: Routine = {
          id,
          name: draft.name,
          does: draft.description,
          instruction: draft.task,
          cadence: draft.cadence,
          builtIn: false,
          on: true,
          next: null,
          running: false,
          hasRuns: true,
          runs: [],
        };
        this.routines = draft.id
          ? this.routines.map((r) => (r.id === id ? { ...r, ...saved, runs: r.runs } : r))
          : [saved, ...this.routines];
        return null;
      },
      routineSuggestions: async () => this.suggestions,
      upcomingRuns: async (days) => {
        this.upcomingAsked.push(days);
        return this.upcoming ?? this.projected();
      },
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
            area: offer.area ?? null,
            does: changed?.description ?? offer.what,
            cadence: offer.cadence,
            builtIn: false,
            on: true,
            next: null,
            running: false,
            hasRuns: true,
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
