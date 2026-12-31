// Teammate Details panel in Bento Cards layout: hero card, collapsible instructions,
// interactive routine cards with always-visible Run now, and inline memory composer.
import { useState } from "react";
import type {
  RoutineView,
  TeammateCodeSessionCard,
  TeammateMemoryKind,
  TeammateView,
} from "../../../contract/generated";
import { useQueryClient } from "@tanstack/react-query";
import { useRoutinesApi } from "../../api/engine-routines";
import {
  invalidateTeammates,
  useDeleteTeammate,
  useDeleteTeammateMemory,
  useResetTeammate,
  useSetPrimaryTeammate,
  useTeammateCodeSessions,
  useTeammateMemories,
  useTeammateRoutines,
  useUpdateTeammate,
  useWriteTeammateMemory,
} from "../../api/teammates";
import { CardProblem, CardStatePill } from "../../components/card-frame";
import { Icon } from "../../components/icon";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { WorkingDots } from "../../components/working-dots";
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogTitle,
} from "../../components/ui/dialog";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "../../components/ui/dropdown-menu";
import { Switch } from "../../components/ui/switch";
import { attempt } from "../../lib/attempt";
import { cn } from "../../lib/utils";
import { useNavigator } from "../../store/nav";
import { howOften } from "../routines";
import {
  CodeSessionMeta,
  TEAMMATE_CODE_PILL,
  useStopTeammateCodeSession,
} from "../cards/TeammateCodeCard";
import { markOf, type TeammateMarkId } from "./teammate-marks";
import { MarkPicker, TeammateAvatar } from "./TeammateAvatar";
import { TeammateOutcomeSection } from "./TeammateOutcomeSection";
import { FIELD_LOOK } from "../../components/ui/field";

const MEMORY_KINDS: readonly { id: TeammateMemoryKind; label: string }[] = [
  { id: "profile", label: "Rule" },
  { id: "journal", label: "Journal" },
];

const MEMORY_STARTERS: readonly string[] = [
  "Keep replies brief and actionable.",
  "Flag conflicts and tentative items first.",
];

const BENTO_CARD =
  "flex flex-col gap-3 rounded-[14px] border border-hair-2 bg-paper-2 p-3.5 shadow-(--shadow-sheet)";

const QUIET_ACTION =
  "rounded-[6px] px-2 py-1 text-faint font-medium text-ink-3 transition-colors hover:bg-paper-3 hover:text-ink";

const errorText = (error: unknown, fallback: string) =>
  error instanceof Error ? error.message : fallback;

function profileSubtitle(teammate: TeammateView, activeRoutineCount: number): string {
  const routineLabel = `${activeRoutineCount} active ${activeRoutineCount === 1 ? "routine" : "routines"}`;
  const codingCount = teammate.coding_count ?? 0;
  const codingSuffix =
    codingCount > 1 ? ` · Coding · ${codingCount}` : codingCount === 1 ? " · Coding" : "";
  if (teammate.working) return `Working · ${routineLabel}${codingSuffix}`;
  if (teammate.is_primary) return `Primary · ${routineLabel}${codingSuffix}`;
  return `${routineLabel}${codingSuffix}`;
}

export function TeammateDetailsView({
  teammate,
  onClose,
}: {
  teammate: TeammateView;
  onClose?: (() => void) | undefined;
}) {
  const { data: routines, isPending: routinesPending } = useTeammateRoutines(teammate.id);
  const activeRoutineCount = routines
    ? routines.filter((routine) => routine.enabled).length
    : (teammate.routine_count ?? 0);
  const [editing, setEditing] = useState(false);

  return (
    <div data-teammate-details="" className="flex flex-none flex-col gap-3">
      <ProfileSection
        teammate={teammate}
        activeRoutineCount={activeRoutineCount}
        editing={editing}
        onEditingChange={setEditing}
      />
      {!editing && <InstructionsCard teammate={teammate} onStartEdit={() => setEditing(true)} />}
      <TeammateOutcomeSection teammate={teammate} onClose={onClose} />
      <CodingSessionsCard teammate={teammate} />
      <RoutinesSection teammate={teammate} routines={routines ?? []} isPending={routinesPending} />
      <MemorySection teammate={teammate} />
    </div>
  );
}

function ProfileSection({
  teammate,
  activeRoutineCount,
  editing,
  onEditingChange,
}: {
  teammate: TeammateView;
  activeRoutineCount: number;
  editing: boolean;
  onEditingChange: (next: boolean) => void;
}) {
  const navigator = useNavigator();
  const update = useUpdateTeammate();
  const setPrimary = useSetPrimaryTeammate();
  const reset = useResetTeammate();
  const remove = useDeleteTeammate();
  const [confirm, setConfirm] = useState<"reset" | "delete" | null>(null);
  const [name, setName] = useState(teammate.name);
  const [description, setDescription] = useState(teammate.description);
  const [mark, setMark] = useState<TeammateMarkId>(() => markOf(teammate.avatar_color));

  const startEditing = () => {
    setName(teammate.name);
    setDescription(teammate.description);
    setMark(markOf(teammate.avatar_color));
    onEditingChange(true);
  };

  const save = async () => {
    const trimmed = name.trim();
    if (!trimmed) return void toast("Teammate name cannot be empty.");
    const res = await attempt(
      update.mutateAsync({
        id: teammate.id,
        name: trimmed,
        description: description.trim(),
        avatar_color: mark,
        avatar_shape: "circle",
      }),
    );
    if (!res.ok) return void toast(errorText(res.error, "Could not save profile changes."));
    onEditingChange(false);
  };

  const toggleHidden = async () => {
    const res = await attempt(update.mutateAsync({ id: teammate.id, hidden: !teammate.hidden }));
    if (!res.ok) return void toast("Could not update sidebar visibility.");
    toast(
      teammate.hidden
        ? `${teammate.name} is back in the sidebar.`
        : `${teammate.name} hidden from the sidebar.`,
    );
  };

  const makePrimary = async () => {
    const res = await attempt(setPrimary.mutateAsync(teammate.id));
    if (!res.ok) toast("Could not update Primary teammate.");
    else toast(`${teammate.name} is now your Primary teammate.`);
  };

  const runConfirmed = async () => {
    if (confirm === "reset") {
      const res = await attempt(reset.mutateAsync(teammate.id));
      if (!res.ok) return void toast("Could not reset this chat.");
      setConfirm(null);
      navigator.go("session", { id: res.value.session_id });
    } else if (confirm === "delete") {
      const res = await attempt(remove.mutateAsync(teammate.id));
      if (!res.ok) return void toast("Could not delete this teammate.");
      setConfirm(null);
      navigator.go("home");
    }
  };

  const isDelete = confirm === "delete";
  return (
    <section data-bento-card="profile" className={BENTO_CARD}>
      <div className="flex items-center justify-between gap-2">
        <div className="flex min-w-0 flex-1 items-center gap-3">
          <TeammateAvatar
            color={editing ? mark : teammate.avatar_color}
            size="lg"
            working={Boolean(teammate.working) || (teammate.coding_count ?? 0) > 0}
          />
          <div className="min-w-0 flex-1">
            <div className="truncate text-body font-medium text-ink">{teammate.name}</div>
            <div className="truncate text-faint text-ink-3">
              {profileSubtitle(teammate, activeRoutineCount)}
            </div>
          </div>
        </div>
        <div className="flex flex-none items-center gap-1">
          {!editing && (
            <Button type="button" size="sm" variant="quiet" onClick={startEditing}>
              <Icon name="pen" size="xs" />
              Edit
            </Button>
          )}
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button
                type="button"
                variant="ghost"
                size="icon-sm"
                aria-label={`More actions for ${teammate.name}`}
              >
                <Icon name="more" size="s" />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent aria-label={`More actions for ${teammate.name}`} align="end">
              <DropdownMenuItem onSelect={startEditing}>Edit instructions</DropdownMenuItem>
              {!teammate.is_primary && (
                <DropdownMenuItem
                  disabled={setPrimary.isPending}
                  onSelect={() => void makePrimary()}
                >
                  Set as Primary
                </DropdownMenuItem>
              )}
              {(!teammate.is_primary || teammate.hidden) && (
                <DropdownMenuItem onSelect={() => void toggleHidden()}>
                  {teammate.hidden ? "Show in sidebar" : "Hide from sidebar"}
                </DropdownMenuItem>
              )}
              <DropdownMenuSeparator />
              <DropdownMenuItem onSelect={() => setConfirm("reset")}>Reset chat</DropdownMenuItem>
              {!teammate.is_primary && (
                <DropdownMenuItem variant="deny" onSelect={() => setConfirm("delete")}>
                  Delete {teammate.name}
                </DropdownMenuItem>
              )}
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      </div>

      {editing && (
        <div className="flex flex-col gap-3 border-t border-hair-2 pt-3">
          <input
            type="text"
            aria-label="Teammate name"
            value={name}
            maxLength={80}
            onChange={(event) => setName(event.target.value)}
            className={`${FIELD_LOOK} h-8 w-full px-2.5 text-body`}
          />
          <textarea
            data-raw="field"
            rows={3}
            aria-label="Standing instructions"
            value={description}
            maxLength={8000}
            placeholder="Standing instructions for this teammate…"
            onChange={(event) => setDescription(event.target.value)}
            className={`${FIELD_LOOK} w-full resize-none px-2.5 py-2 text-meta`}
          />
          <MarkPicker value={mark} onChange={setMark} />
          <div className="flex items-center justify-end gap-1.5">
            <Button type="button" size="sm" variant="quiet" onClick={() => onEditingChange(false)}>
              Cancel
            </Button>
            <Button
              type="button"
              size="sm"
              variant="primary"
              disabled={update.isPending}
              onClick={() => void save()}
            >
              {update.isPending ? "Saving…" : "Save"}
            </Button>
          </div>
        </div>
      )}

      <AlertDialog open={confirm !== null} onOpenChange={(open) => !open && setConfirm(null)}>
        <AlertDialogContent>
          <AlertDialogTitle className="m-0 font-display text-[16px] font-medium text-ink">
            {isDelete ? `Delete ${teammate.name}?` : `Reset ${teammate.name}'s chat?`}
          </AlertDialogTitle>
          <AlertDialogDescription className="m-0 text-meta text-ink-2">
            {isDelete
              ? `Removes ${teammate.name}, their conversation history, and their private memory.`
              : `Starts a fresh conversation for ${teammate.name}. Standing instructions, private memory, and routines stay intact.`}
          </AlertDialogDescription>
          <div className="mt-2 flex items-center justify-end gap-2">
            <AlertDialogCancel asChild>
              <Button type="button" variant="quiet">
                Cancel
              </Button>
            </AlertDialogCancel>
            <Button
              type="button"
              variant={isDelete ? "deny" : "primary"}
              disabled={isDelete ? remove.isPending : reset.isPending}
              onClick={() => void runConfirmed()}
            >
              {isDelete ? "Delete" : "Reset chat"}
            </Button>
          </div>
        </AlertDialogContent>
      </AlertDialog>
    </section>
  );
}

function InstructionsCard({
  teammate,
  onStartEdit,
}: {
  teammate: TeammateView;
  onStartEdit: () => void;
}) {
  const [expanded, setExpanded] = useState(false);
  const text = teammate.description.trim();
  const isLong = text.length > 150 || text.split("\n").length > 3;

  return (
    <section data-bento-card="instructions" className={BENTO_CARD}>
      <div className="flex items-center justify-between gap-2">
        <span className="label">Standing instructions</span>
        {text ? (
          isLong && (
            <button
              type="button"
              data-raw="row"
              onClick={() => setExpanded((was) => !was)}
              className={QUIET_ACTION}
            >
              {expanded ? "Collapse" : "Read full"}
            </button>
          )
        ) : (
          <button type="button" data-raw="row" onClick={onStartEdit} className={QUIET_ACTION}>
            Add instructions
          </button>
        )}
      </div>
      {text ? (
        <p
          className={cn(
            "m-0 text-meta leading-[1.55] whitespace-pre-wrap text-ink-2",
            isLong && !expanded && "line-clamp-3",
          )}
        >
          {text}
        </p>
      ) : (
        <p className="m-0 text-meta leading-[1.5] text-ink-3">
          No standing instructions yet. Add them here or tell {teammate.name} directly in chat.
        </p>
      )}
    </section>
  );
}

function CodingSessionsCard({ teammate }: { teammate: TeammateView }) {
  const { data: sessions = [] } = useTeammateCodeSessions(teammate.id);
  if (sessions.length === 0) return null;

  return (
    <section data-bento-card="coding-sessions" className={BENTO_CARD}>
      <div className="flex items-center justify-between gap-2">
        <span className="label">Coding sessions · {sessions.length}</span>
      </div>
      <ul aria-label="Coding sessions" className="m-0 list-none p-0">
        {sessions.map((item) => (
          <CodingSessionRow key={item.code_session_id} item={item} />
        ))}
      </ul>
    </section>
  );
}

function CodingSessionRow({ item }: { item: TeammateCodeSessionCard }) {
  const navigator = useNavigator();
  const stop = useStopTeammateCodeSession(item);
  const working = item.state === "working";
  const needsYou = item.state === "needs_you";
  const canStop = working && Boolean(item.task_id);
  const note = item.note?.trim() ?? "";
  const openSession = () => navigator.go("session", { id: item.code_session_id });

  return (
    <li
      data-coding-session-row={item.code_session_id}
      aria-busy={stop.busy || undefined}
      className="flex min-w-0 items-center gap-2 border-t border-hair-2 py-2.5 first:border-t-0 first:pt-0 last:pb-0"
    >
      <div className="flex min-w-0 flex-1 flex-col gap-0.5">
        <span className="truncate text-body font-medium text-ink">{item.title}</span>
        <CodeSessionMeta repo={item.repo} branch={item.branch} deviceName={item.device_name} />
        {note && (
          <span title={note} className="truncate text-faint text-ink-2">
            {note}
          </span>
        )}
        {stop.problem && <CardProblem>{stop.problem}</CardProblem>}
      </div>
      <span
        role="status"
        data-working={working ? "" : undefined}
        className="flex flex-none items-center gap-1.5"
      >
        {working && <WorkingDots />}
        <CardStatePill state={TEAMMATE_CODE_PILL[item.state]} />
      </span>
      <div className="flex flex-none items-center gap-1">
        {canStop && (
          <Button
            type="button"
            size="sm"
            variant="ghost"
            disabled={stop.busy}
            onClick={() => void stop.press()}
          >
            {stop.busy ? "Stopping…" : "Stop"}
          </Button>
        )}
        <Button
          type="button"
          size="sm"
          variant={needsYou ? "primary" : "quiet"}
          onClick={openSession}
        >
          {needsYou ? "Review" : "Open"}
        </Button>
      </div>
    </li>
  );
}

function RoutinesSection({
  teammate,
  routines,
  isPending,
}: {
  teammate: TeammateView;
  routines: readonly RoutineView[];
  isPending: boolean;
}) {
  const routinesApi = useRoutinesApi();
  const queries = useQueryClient();
  const [busyId, setBusyId] = useState<string | null>(null);

  const act = async <T,>(
    id: string,
    promise: Promise<T>,
    fallback: string,
    onDone?: (value: T) => void,
  ) => {
    setBusyId(id);
    const res = await attempt(promise);
    setBusyId(null);
    if (!res.ok) return void toast(errorText(res.error, fallback));
    onDone?.(res.value);
    invalidateTeammates(queries, teammate.id);
  };

  const toggle = (routine: RoutineView) =>
    act(
      routine.id,
      routinesApi.setRoutineOn(routine.id, !routine.enabled),
      "Could not update routine.",
    );

  const runNow = (routine: RoutineView) =>
    act(routine.id, routinesApi.runRoutine(routine.id), "Could not run routine.", (value) => {
      if (typeof value === "object" && "nothing" in value) toast(value.nothing);
      else toast(`Started ${routine.name}.`);
    });

  const remove = (routine: RoutineView) =>
    act(routine.id, routinesApi.deleteRoutine(routine.id), "Could not delete routine.", () => {
      toast(`Deleted ${routine.name}.`);
    });

  return (
    <section data-bento-card="routines" className={BENTO_CARD}>
      <div className="flex items-center justify-between gap-2">
        <span className="label">Routines{routines.length > 0 ? ` · ${routines.length}` : ""}</span>
        <button
          type="button"
          data-raw="row"
          onClick={() => toast(`Ask ${teammate.name} in chat to add or change a routine.`)}
          className={QUIET_ACTION}
        >
          Ask in chat
        </button>
      </div>
      {isPending ? (
        <p className="m-0 text-meta text-ink-3">Loading routines…</p>
      ) : routines.length === 0 ? (
        <p className="m-0 text-meta text-ink-3">
          No routines assigned yet. Ask {teammate.name} in chat to set up a recurring check.
        </p>
      ) : (
        <ul aria-label="Teammate routines" className="m-0 list-none p-0">
          {routines.map((routine) => {
            const busy = busyId === routine.id;
            // A built-in brief has no trigger of its own; its cadence says when it runs.
            const cadence = howOften({
              schedule: { trigger: routine.trigger ?? null },
              cadence: routine.cadence ?? "",
            });
            return (
              <li
                key={routine.id}
                className="flex items-center gap-2 border-t border-hair-2 py-2.5 first:border-t-0"
              >
                <div className="flex min-w-0 flex-1 flex-col gap-0.5">
                  <span className="truncate text-body font-medium text-ink">{routine.name}</span>
                  <span className="truncate text-faint text-ink-3">
                    {busy ? "Running…" : routine.enabled ? cadence : `Paused · ${cadence}`}
                    {!busy && routine.stuck && (
                      <span className="font-medium text-ink"> · Needs attention</span>
                    )}
                  </span>
                </div>
                <Button
                  type="button"
                  size="icon-sm"
                  variant="ghost"
                  aria-label={`Run ${routine.name} now`}
                  title="Run now"
                  disabled={busy}
                  onClick={() => void runNow(routine)}
                >
                  <Icon name="play" size="xs" />
                </Button>
                <DropdownMenu>
                  <DropdownMenuTrigger asChild>
                    <Button
                      type="button"
                      size="icon-sm"
                      variant="ghost"
                      aria-label={`More options for ${routine.name}`}
                      disabled={busy}
                    >
                      <Icon name="more" size="xs" />
                    </Button>
                  </DropdownMenuTrigger>
                  <DropdownMenuContent aria-label={`More options for ${routine.name}`} align="end">
                    <DropdownMenuItem onSelect={() => void runNow(routine)}>
                      Run now
                    </DropdownMenuItem>
                    <DropdownMenuItem onSelect={() => void toggle(routine)}>
                      {routine.enabled ? "Pause" : "Resume"}
                    </DropdownMenuItem>
                    <DropdownMenuSeparator />
                    <DropdownMenuItem variant="deny" onSelect={() => void remove(routine)}>
                      Delete routine
                    </DropdownMenuItem>
                  </DropdownMenuContent>
                </DropdownMenu>
                <Switch
                  on={routine.enabled}
                  onFlip={() => void toggle(routine)}
                  label={`${routine.enabled ? "Pause" : "Resume"} ${routine.name}`}
                  disabled={busy}
                />
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}

function MemorySection({ teammate }: { teammate: TeammateView }) {
  const { data: memories = [], isPending } = useTeammateMemories(teammate.id);
  const writeMemory = useWriteTeammateMemory();
  const deleteMemory = useDeleteTeammateMemory();
  const [fact, setFact] = useState("");
  const [kind, setKind] = useState<TeammateMemoryKind>("profile");

  const saveFact = async (text = fact) => {
    const trimmed = text.trim();
    if (!trimmed) return;
    const res = await attempt(
      writeMemory.mutateAsync({ teammate_id: teammate.id, fact: trimmed, kind }),
    );
    if (!res.ok) return void toast(errorText(res.error, "Could not save memory."));
    if (text === fact) setFact("");
  };

  const removeMemory = async (memoryId: string) => {
    const res = await attempt(
      deleteMemory.mutateAsync({ teammate_id: teammate.id, memory_id: memoryId }),
    );
    if (!res.ok) toast("Could not remove memory.");
  };

  return (
    <section data-bento-card="memory" className={BENTO_CARD}>
      <div className="flex items-center justify-between gap-2">
        <span className="label">Memory{memories.length > 0 ? ` · ${memories.length}` : ""}</span>
        <div className="inline-flex items-center gap-0.5 rounded-[6px] bg-paper-3 p-0.5">
          {MEMORY_KINDS.map((option) => (
            <button
              key={option.id}
              type="button"
              data-raw="chip"
              aria-pressed={kind === option.id}
              onClick={() => setKind(option.id)}
              className={cn(
                "rounded-[4px] px-2 py-0.5 text-[11px] font-medium transition-colors",
                kind === option.id ? "bg-paper-2 text-ink shadow-xs" : "text-ink-3 hover:text-ink",
              )}
            >
              {option.label}
            </button>
          ))}
        </div>
      </div>

      {isPending ? (
        <p className="m-0 text-meta text-ink-3">Loading memory…</p>
      ) : memories.length > 0 ? (
        <ul aria-label="Teammate memory" className="m-0 flex list-none flex-col gap-1.5 p-0">
          {memories.map((item) => (
            <li
              key={item.id}
              className="group/mem flex items-start gap-2 rounded-[10px] border border-hair-2 bg-paper px-2.5 py-2"
            >
              <span className="mt-0.5 flex-none rounded-[4px] bg-paper-3 px-1.5 py-0.5 text-[11px] font-medium text-ink-2">
                {item.kind === "profile" ? "Rule" : "Journal"}
              </span>
              <p className="m-0 min-w-0 flex-1 text-meta leading-[1.45] whitespace-pre-wrap text-ink-2">
                {item.fact}
              </p>
              <Button
                type="button"
                size="icon-sm"
                variant="ghost"
                aria-label="Remove memory"
                className="flex-none"
                onClick={() => void removeMemory(item.id)}
              >
                <Icon name="x" size="xs" />
              </Button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="m-0 text-meta text-ink-3">
          Private notes and standing rules learned by {teammate.name} appear here.
        </p>
      )}

      <form
        className="flex items-center gap-1.5"
        onSubmit={(event) => {
          event.preventDefault();
          if (fact.trim() && !writeMemory.isPending) void saveFact();
        }}
      >
        <input
          type="text"
          aria-label="New memory fact"
          value={fact}
          placeholder={`Add a standing rule for ${teammate.name}…`}
          onChange={(event) => setFact(event.target.value)}
          className={`${FIELD_LOOK} h-8 min-w-0 flex-1 px-2.5 text-meta`}
        />
        <Button
          type="submit"
          size="sm"
          variant="primary"
          disabled={!fact.trim() || writeMemory.isPending}
        >
          Add
        </Button>
      </form>

      {!isPending && memories.length === 0 && (
        <div className="flex flex-wrap gap-1.5">
          {MEMORY_STARTERS.map((starter) => (
            <button
              key={starter}
              type="button"
              data-raw="chip"
              disabled={writeMemory.isPending}
              onClick={() => void saveFact(starter)}
              className="rounded-full border border-dashed border-hair px-2.5 py-1 text-[11px] text-ink-3 transition-colors hover:border-ink hover:bg-paper-3 hover:text-ink"
            >
              + {starter}
            </button>
          ))}
        </div>
      )}
    </section>
  );
}
