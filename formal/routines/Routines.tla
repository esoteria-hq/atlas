------------------------------ MODULE Routines ------------------------------
(***************************************************************************)
(* One routine ("write me this every Friday") and its runs, and the actors *)
(* that race over them: the scheduler admitting a run (scheduler.tick and  *)
(* Run now through scheduler.enqueue; an app's event), the pass that takes *)
(* a ready run up (task_recovery: _held, then tasks.claim), a run working, *)
(* waiting or ending, the user's Pause, Resume, Edit and Stop              *)
(* (atlas/api/routines.py: change, stop, save_definition), the user's Stop *)
(* or Try again on one run, a run stopping its own routine as it closes    *)
(* its Open item (open_item_routines.stop_for), and the engine restarting. *)
(*                                                                         *)
(* A routine's state lives in three stores, written together by            *)
(* atlas/store/routine_states.py: routines.enabled (whether the scheduler  *)
(* starts it, and the switch Routines shows), routine_automation.state     *)
(* (the goal of a routine Atlas made; none for the user's own) and         *)
(* routine_controls (the fence the user's Pause or Stop puts on its runs). *)
(*                                                                         *)
(* The engine runs on one event loop, and each request is answered in its *)
(* own task (atlas/api/ws.py), so two of the user's presses can interleave *)
(* at an await. Each action is what the code does between two awaits; each *)
(* `with transaction` and each lifecycle move is inside one action. The    *)
(* user's Pause, Resume and Stop make all their writes before they await   *)
(* (the Pause tells the cloud computer of the runs it stopped only after   *)
(* pause_tree), so each is one action. PauseWaitsFirst = TRUE describes    *)
(* the code before 1dde9ef7, whose Pause awaited between switching the     *)
(* routine off and fencing its runs.                                       *)
(***************************************************************************)
EXTENDS Naturals, FiniteSets

CONSTANTS
    Runs,         \* the runs the routine may have (each a routine_runs row and its task)
    NoRun,
    Kinds,        \* "users": a routine the user made; "atlas": one Atlas made for its goal
    Events,       \* whether an app's event may start runs (a GitHub, Linear or email routine)
    MaxRestarts,
    PauseWaitsFirst

VARIABLES
    kind,       \* who made the routine (fixed once it is set up)
    saved,      \* the routine is set up
    enabled,    \* routines.enabled: the switch on Routines, and whether the scheduler starts it
    goal,       \* routine_automation.state: "none" for the user's own routine
    fence,      \* routine_controls.state: "none" when the routine has no row
    kept,       \* routine_stopped_by_its_run: the run the Stop lets go on
    task,       \* each run's task status ("unborn" before it is admitted; "preparing" is
                \* status 'running' while _prepared reads its Observation's source)
    begun,      \* the run worked since it was queued (tasks.iterations > 0); Continue resets it
    built,      \* the run was taken up once (routine_run_starts.built_at)
    observed,   \* the run came from an Observation (proactive_observations has its row)
    event,      \* a change started the run (trigger 'event')
    pausedBy,   \* tasks.paused_by_routine: what the routine's Resume brings it back to
    seq,        \* the order the runs were admitted in (routine_runs.rowid), 0 before
    pausing,    \* a Pause between switching the routine off and fencing its runs
                \* (PauseWaitsFirst only)
    held,       \* what the user (or a run closing its Open item) last made of the routine:
                \* "no", "paused" or "stopped"; set when the press is done
    stopper,    \* the run that stopped its own routine, until the user's own Stop
    takenHeld,  \* a run was taken up while the routine was held (HeldStartsNothing)
    restarts

vars == <<kind, saved, enabled, goal, fence, kept, task, begun, built, observed, event, pausedBy,
          seq, pausing, held, stopper, takenHeld, restarts>>

Unfinished == {"ready", "preparing", "running", "waiting"}
Live == {"active", "paused"}

TypeOK ==
    /\ kind \in Kinds
    /\ saved \in BOOLEAN
    /\ enabled \in BOOLEAN
    /\ goal \in {"none", "active", "paused", "stopped"}
    /\ fence \in {"none", "paused", "stopped"}
    /\ kept \in Runs \cup {NoRun}
    /\ task \in [Runs -> {"unborn", "ready", "preparing", "running", "waiting", "done",
                          "stopped"}]
    /\ begun \in [Runs -> BOOLEAN]
    /\ built \in [Runs -> BOOLEAN]
    /\ observed \in [Runs -> BOOLEAN]
    /\ event \in [Runs -> BOOLEAN]
    /\ pausedBy \in [Runs -> {"no", "ready", "waiting"}]
    /\ seq \in [Runs -> 0..Cardinality(Runs)]
    /\ pausing \in BOOLEAN
    /\ held \in {"no", "paused", "stopped"}
    /\ stopper \in Runs \cup {NoRun}
    /\ takenHeld \in BOOLEAN
    /\ restarts \in 0..MaxRestarts

Init ==
    /\ kind \in Kinds
    /\ saved = FALSE
    /\ enabled = FALSE
    /\ goal = "none"
    /\ fence = "none"
    /\ kept = NoRun
    /\ task = [r \in Runs |-> "unborn"]
    /\ begun = [r \in Runs |-> FALSE]
    /\ built = [r \in Runs |-> FALSE]
    /\ observed = [r \in Runs |-> FALSE]
    /\ event = [r \in Runs |-> FALSE]
    /\ pausedBy = [r \in Runs |-> "no"]
    /\ seq = [r \in Runs |-> 0]
    /\ pausing = FALSE
    /\ held = "no"
    /\ stopper = NoRun
    /\ takenHeld = FALSE
    /\ restarts = 0

\* routine_states.run_fence_sql: the fence holding run r, "none" for none. A Stop never holds
\* the run that stopped its own routine (routine_stopped_by_its_run).
RunFence(r) ==
    IF fence = "stopped" /\ kept = r THEN "none" ELSE fence

\* routines.blocked: its routine's fence holds it, an earlier run of the routine (a lower
\* routine_runs.rowid) is unfinished, or a later one is at work (status 'running', its lease
\* live; a restart lets the lease run out, which the model shows as that run ready again).
Blocked(r) ==
    \/ RunFence(r) # "none"
    \/ \E e \in Runs : seq[e] # 0 /\ seq[e] < seq[r] /\ task[e] \in Unfinished
    \/ \E l \in Runs : seq[l] > seq[r] /\ task[l] \in {"preparing", "running"}

Admitted == {r \in Runs : task[r] # "unborn"}

\* ------------------------------------------------------------------------------------------
\* The user sets the routine up (routine.save, or UpdateRoutine in a chat); a routine Atlas
\* made for its goal is saved with the goal active (routine_automation.save).
UserSetsUp ==
    /\ ~saved
    /\ saved' = TRUE
    /\ enabled' = TRUE
    /\ goal' = IF kind = "atlas" THEN "active" ELSE "none"
    /\ UNCHANGED <<kind, fence, kept, task, begun, built, observed, event, pausedBy, seq,
                   pausing, held, stopper, takenHeld, restarts>>

\* scheduler.enqueue, from scheduler.tick at the routine's time or from the user's Run now:
\* nothing while it is switched off; "running" (the occurrence skipped) while a run of it is
\* unfinished (routines.active); else a new run, ready (_record_run).
Admit(r) ==
    /\ saved
    /\ enabled
    /\ \A o \in Runs : task[o] \notin Unfinished
    /\ task[r] = "unborn"
    /\ task' = [task EXCEPT ![r] = "ready"]
    /\ seq' = [seq EXCEPT ![r] = Cardinality(Admitted) + 1]
    /\ UNCHANGED <<kind, saved, enabled, goal, fence, kept, begun, built, observed, event,
                   pausedBy, pausing, held, stopper, takenHeld, restarts>>

\* scheduler.enqueue for a change an app told of (event_dispatch.enqueue for an Observation,
\* `o`; github_routines, linear_events): nothing while switched off; the change joins a run a
\* change started that was never taken up (routines.attachable, attach); else a new run, even
\* while another is unfinished.
EventArrives(r, o) ==
    /\ Events
    /\ saved
    /\ enabled
    /\ ~\E w \in Runs : event[w] /\ task[w] = "ready" /\ ~built[w]
    /\ task[r] = "unborn"
    /\ task' = [task EXCEPT ![r] = "ready"]
    /\ seq' = [seq EXCEPT ![r] = Cardinality(Admitted) + 1]
    /\ event' = [event EXCEPT ![r] = TRUE]
    /\ observed' = [observed EXCEPT ![r] = o]
    /\ UNCHANGED <<kind, saved, enabled, goal, fence, kept, begun, built, pausedBy, pausing,
                   held, stopper, takenHeld, restarts>>

\* task_recovery's pass (_dispatch): _held (routines.blocked) and tasks.claim with no await
\* between, then first_message. A run from an Observation first reads its source
\* (_prepare_monitor); any other starts at once (_start). A run a restart left running is
\* taken up again the same way once its lease ran out.
TakeUp(r) ==
    /\ task[r] = "ready"
    /\ ~Blocked(r)
    /\ task' = [task EXCEPT ![r] = IF observed[r] THEN "preparing" ELSE "running"]
    /\ begun' = [begun EXCEPT ![r] = TRUE]
    /\ built' = [built EXCEPT ![r] = TRUE]
    /\ takenHeld' = (takenHeld \/ (held # "no" /\ r # stopper))
    /\ UNCHANGED <<kind, saved, enabled, goal, fence, kept, observed, event, pausedBy, seq,
                   pausing, held, stopper, restarts>>

\* _prepared after its source is read: it starts the run while the routine watching it is on
\* (event_choices.current); else the work is fenced (tasks.fence), stopped.
Prepared(r) ==
    /\ task[r] = "preparing"
    /\ task' = [task EXCEPT ![r] = IF enabled THEN "running" ELSE "stopped"]
    /\ UNCHANGED <<kind, saved, enabled, goal, fence, kept, begun, built, observed, event,
                   pausedBy, seq, pausing, held, stopper, takenHeld, restarts>>

\* The run writes its document and ends (tasks.finish, which moves only an unfinished run).
RunEnds(r) ==
    /\ task[r] = "running"
    /\ task' = [task EXCEPT ![r] = "done"]
    /\ UNCHANGED <<kind, saved, enabled, goal, fence, kept, begun, built, observed, event,
                   pausedBy, seq, pausing, held, stopper, takenHeld, restarts>>

\* The run waits: on the user's answer, or on a quiet retry (routine_recovery.defer).
RunWaits(r) ==
    /\ task[r] = "running"
    /\ task' = [task EXCEPT ![r] = "waiting"]
    /\ UNCHANGED <<kind, saved, enabled, goal, fence, kept, begun, built, observed, event,
                   pausedBy, seq, pausing, held, stopper, takenHeld, restarts>>

\* A quiet retry comes due (routine_recovery.wake): ready again, whatever holds its routine.
RetryWakes(r) ==
    /\ task[r] = "waiting"
    /\ task' = [task EXCEPT ![r] = "ready"]
    /\ UNCHANGED <<kind, saved, enabled, goal, fence, kept, begun, built, observed, event,
                   pausedBy, seq, pausing, held, stopper, takenHeld, restarts>>

\* The user's Stop on one run's card (task.stop, tasks.stop): that run stops; its routine
\* stays as it is.
UserStopsRun(r) ==
    /\ task[r] \in Unfinished
    /\ task' = [task EXCEPT ![r] = "stopped"]
    /\ UNCHANGED <<kind, saved, enabled, goal, fence, kept, begun, built, observed, event,
                   pausedBy, seq, pausing, held, stopper, takenHeld, restarts>>

\* The user's Continue or Try again on a run that waits or was stopped (task.continue:
\* task_methods.continue_task, then tasks.continue_task): refused while the run's fence holds
\* it; else the run is ready, its iterations back to 0.
Continue(r) ==
    /\ task[r] \in {"waiting", "stopped"}
    /\ RunFence(r) = "none"
    /\ task' = [task EXCEPT ![r] = "ready"]
    /\ begun' = [begun EXCEPT ![r] = FALSE]
    /\ UNCHANGED <<kind, saved, enabled, goal, fence, kept, built, observed, event, pausedBy,
                   seq, pausing, held, stopper, takenHeld, restarts>>

\* ------------------------------------------------------------------------------------------
\* The user's Pause, routines.change(enabled=False).

\* Its first part: `UPDATE routines SET enabled=0`, then _stop_runs(unstarted_only=True), which
\* stops each queued run that hasn't worked and no Observation started.
Unstarted(r) == task[r] = "ready" /\ ~begun[r] /\ ~observed[r]
SwitchedOffTask == [r \in Runs |-> IF Unstarted(r) THEN "stopped" ELSE task[r]]

\* Its second part, pause_tree: routine_states.pause fences the runs "paused" and pauses a live
\* goal, which switches the routine off; over a Stop it changes nothing (a Pause never loosens
\* a Stop). A goal it paused stops every unfinished run, remembering what a running or waiting
\* one comes back to (paused_by_routine; a queued one never comes back).
FencedFence(f) == IF f = "stopped" THEN "stopped" ELSE "paused"
FencedGoal(f, g) == IF f # "stopped" /\ g \in Live THEN "paused" ELSE g
FencedEnabled(f, g, e) == IF f # "stopped" /\ g \in Live THEN FALSE ELSE e
StopsRuns(f, g) == f # "stopped" /\ FencedGoal(f, g) = "paused"
FencedTask(f, g, t) ==
    [r \in Runs |-> IF StopsRuns(f, g) /\ t[r] \in Unfinished THEN "stopped" ELSE t[r]]
FencedPausedBy(f, g, t) ==
    [r \in Runs |-> IF StopsRuns(f, g) /\ t[r] \in {"preparing", "running"} THEN "ready"
                    ELSE IF StopsRuns(f, g) /\ t[r] = "waiting" THEN "waiting"
                    ELSE pausedBy[r]]
FencedHeld(f) == IF f = "stopped" THEN held ELSE "paused"
FencedStopper(f) == IF f = "stopped" THEN stopper ELSE NoRun

\* routines.change makes both parts' writes in one go and awaits the cloud computer after
\* (_revoked, _interrupt_tasks). With PauseWaitsFirst, as before 1dde9ef7, _stop_runs awaited
\* computer.revoke_task between them whenever it stopped a run.
UserPauses ==
    /\ saved
    /\ ~pausing
    /\ enabled
    /\ IF PauseWaitsFirst /\ \E r \in Runs : Unstarted(r)
       THEN /\ enabled' = FALSE
            /\ task' = SwitchedOffTask
            /\ pausing' = TRUE
            /\ UNCHANGED <<goal, fence, pausedBy, held, stopper>>
       ELSE /\ fence' = FencedFence(fence)
            /\ goal' = FencedGoal(fence, goal)
            /\ enabled' = FencedEnabled(fence, goal, FALSE)
            /\ task' = FencedTask(fence, goal, SwitchedOffTask)
            /\ pausedBy' = FencedPausedBy(fence, goal, SwitchedOffTask)
            /\ held' = FencedHeld(fence)
            /\ stopper' = FencedStopper(fence)
            /\ UNCHANGED pausing
    /\ UNCHANGED <<kind, saved, kept, begun, built, observed, event, seq, takenHeld, restarts>>

\* The Pause after its await: pause_tree, reading the routine as it is now.
PauseFences ==
    /\ pausing
    /\ pausing' = FALSE
    /\ fence' = FencedFence(fence)
    /\ goal' = FencedGoal(fence, goal)
    /\ enabled' = FencedEnabled(fence, goal, enabled)
    /\ task' = FencedTask(fence, goal, task)
    /\ pausedBy' = FencedPausedBy(fence, goal, task)
    /\ held' = FencedHeld(fence)
    /\ stopper' = FencedStopper(fence)
    /\ UNCHANGED <<kind, saved, kept, begun, built, observed, event, seq, takenHeld, restarts>>

\* ------------------------------------------------------------------------------------------
\* The user's Resume (Switch on), routines.change(enabled=True), awaiting nothing: refused for
\* a goal that ended (`ended`); switched on, and the user's own routine's Stop lifted
\* (_start_again, routine_states.switched_on); then resume_tree lifts the Pause (lift_pause)
\* and a paused goal goes on (routine_states.resume), the runs it paused coming back.
UserResumes ==
    /\ saved
    /\ ~enabled
    /\ goal # "stopped"
    /\ enabled' = TRUE
    /\ fence' = IF fence = "paused" \/ (kind = "users" /\ fence = "stopped") THEN "none"
                ELSE fence
    /\ goal' = IF goal = "paused" THEN "active" ELSE goal
    /\ task' = [r \in Runs |-> IF goal = "paused" /\ pausedBy[r] # "no" /\ task[r] = "stopped"
                               THEN pausedBy[r] ELSE task[r]]
    /\ pausedBy' = IF goal = "paused" THEN [r \in Runs |-> "no"] ELSE pausedBy
    /\ held' = "no"
    /\ stopper' = NoRun
    /\ UNCHANGED <<kind, saved, kept, begun, built, observed, event, seq, pausing, takenHeld,
                   restarts>>

\* The user's Stop, routines.stop: one transaction (routine_automation.stop_tree, then
\* routine_states.stop): the runs fenced "stopped", any run an earlier Stop let go on taken
\* back, the goal stopped, switched off, and every unfinished run stopped.
UserStops ==
    /\ saved
    /\ fence' = "stopped"
    /\ kept' = NoRun
    /\ goal' = IF kind = "atlas" THEN "stopped" ELSE goal
    /\ enabled' = FALSE
    /\ task' = [r \in Runs |-> IF task[r] \in Unfinished THEN "stopped" ELSE task[r]]
    /\ pausedBy' = [r \in Runs |-> "no"]
    /\ held' = "stopped"
    /\ stopper' = NoRun
    /\ UNCHANGED <<kind, saved, begun, built, observed, event, seq, pausing, takenHeld,
                   restarts>>

\* A run closes its routine's Open item and so stops its own routine
\* (open_item_routines.stop_for: stop_tree keeping the run): the same Stop, but the run goes on
\* and routine_states.stop records it as the one the Stop lets go on.
RunStopsOwnRoutine(r) ==
    /\ kind = "atlas"
    /\ task[r] = "running"
    /\ goal \in Live
    /\ fence' = "stopped"
    /\ kept' = r
    /\ goal' = "stopped"
    /\ enabled' = FALSE
    /\ task' = [o \in Runs |-> IF o # r /\ task[o] \in Unfinished THEN "stopped" ELSE task[o]]
    /\ pausedBy' = [o \in Runs |-> "no"]
    /\ held' = "stopped"
    /\ stopper' = r
    /\ UNCHANGED <<kind, saved, begun, built, observed, event, seq, pausing, takenHeld,
                   restarts>>

\* The user's edit of a routine Atlas made whose goal ended (routine.save, save_definition with
\* the switch as Routines shows it): a new goal (routine_edits.synchronize), active or paused
\* with the switch, and no Pause or Stop fencing its runs (routine_states.renewed). The user's
\* new goal is their new direction, so nothing they did holds it any more. An edit of the
\* user's own routine changes none of its states.
UserEdits ==
    /\ saved
    /\ kind = "atlas"
    /\ goal = "stopped"
    /\ goal' = IF enabled THEN "active" ELSE "paused"
    /\ fence' = "none"
    /\ held' = "no"
    /\ UNCHANGED <<kind, saved, enabled, kept, task, begun, built, observed, event, pausedBy,
                   seq, pausing, stopper, takenHeld, restarts>>

\* The engine stops and starts again: a Pause waiting on the cloud computer never gets to
\* pause_tree, a run reading its source is given back ready, and a running run's lease runs
\* out, so a later pass may take it up again.
Restart ==
    /\ restarts < MaxRestarts
    /\ restarts' = restarts + 1
    /\ pausing' = FALSE
    /\ task' = [r \in Runs |-> IF task[r] \in {"preparing", "running"} THEN "ready"
                               ELSE task[r]]
    /\ UNCHANGED <<kind, saved, enabled, goal, fence, kept, begun, built, observed, event,
                   pausedBy, seq, held, stopper, takenHeld>>

Next ==
    \/ UserSetsUp
    \/ \E r \in Runs : Admit(r)
    \/ \E r \in Runs, o \in BOOLEAN : EventArrives(r, o)
    \/ \E r \in Runs : TakeUp(r)
    \/ \E r \in Runs : Prepared(r)
    \/ \E r \in Runs : RunEnds(r)
    \/ \E r \in Runs : RunWaits(r)
    \/ \E r \in Runs : RetryWakes(r)
    \/ \E r \in Runs : UserStopsRun(r)
    \/ \E r \in Runs : Continue(r)
    \/ UserPauses
    \/ PauseFences
    \/ UserResumes
    \/ UserStops
    \/ \E r \in Runs : RunStopsOwnRoutine(r)
    \/ UserEdits
    \/ Restart

Fair ==
    /\ WF_vars(PauseFences)
    /\ \A r \in Runs : WF_vars(TakeUp(r) \/ Prepared(r) \/ RunEnds(r))

Spec == Init /\ [][Next]_vars /\ Fair

\* ------------------------------------------------------------------------------------------
\* The promises, in the user's words.

\* A routine the user paused or stopped starts no run until they resume it: no new run, and no
\* run that waited or that a restart cut off goes on. Only the run that stopped its own
\* routine, closing its Open item, goes on, until the user stops the routine themselves.
HeldStartsNothing == ~takenHeld

\* At most one run of a routine works at a time.
OneRunAtATime == Cardinality({r \in Runs : task[r] = "running"}) <= 1

\* The run that stopped its own routine keeps Continue and Try again: no Stop but the user's
\* own holds it.
StopperGoesOn ==
    \A r \in Runs : (r = stopper /\ task[r] \in {"waiting", "ready"}) => RunFence(r) = "none"

\* A routine Routines shows switched on has no Pause or Stop holding its runs once the user's
\* presses are done: an "on" routine whose runs never start looks fine and does nothing.
OnMeansItRuns == ~pausing => (enabled => fence = "none")

\* ------------------------------------------------------------------------------------------
\* Liveness: work that is not held eventually makes progress.

\* A run that started preparing (reading its source) eventually finishes preparing or restarts.
PreparingFinishes == \A r \in Runs : (task[r] = "preparing") ~> (task[r] # "preparing")

\* The run that stopped its own routine is never left waiting queued forever while the routine
\* stays stopped and it stays the stopper: TakeUp can run it because RunFence exempts it and
\* earlier runs are stopped.
StopperEventuallyRuns ==
    \A r \in Runs :
        (r = stopper /\ task[r] = "ready" /\ fence = "stopped")
        ~> (task[r] # "ready" \/ r # stopper \/ fence # "stopped")

=============================================================================
