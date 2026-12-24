------------------------------ MODULE TaskRuns ------------------------------
(***************************************************************************)
(* One task and the runs that work it, as                                  *)
(* docs/adr/2026-11-10-every-lifecycle-is-declared-once.md has them.       *)
(* The task is a `tasks` row (atlas/store/tasks.py): its status            *)
(* (lifecycles.TASKS), stop_requested, wait_reason, and the execution that *)
(* holds it, owner (the engine process) and epoch, with a 60 s lease. Each *)
(* run is a `runs` row (atlas/store/runs.py) whose ending is NULL while it *)
(* goes (lifecycles.RUNS), begun and ended by Agent._task_events           *)
(* (atlas/harness/agent.py) through run_record.                            *)
(*                                                                         *)
(* The engine runs on one event loop, so code between two awaits is one   *)
(* step: each action below is one such stretch, and lifecycle.move's      *)
(* fenced UPDATE is one atomic write. What races over the row: the run's   *)
(* turns and its end (task_endings), the pass loop taking ready work up    *)
(* (task_recovery._take_up, tasks.claim), the user's Stop and Continue     *)
(* (task_methods.stop, continue_task), a card the user decides later       *)
(* (action_reviews.settle), an allowance running out                       *)
(* (task_suspension.suspend_family), the lease running out, and the engine *)
(* being killed and starting again (run_record.settle_interrupted).        *)
(***************************************************************************)
EXTENDS Naturals, FiniteSets

CONSTANTS
    Runs,             \* run slots: each one claim of the task and the run it starts
    NoRun,
    MaxEngines,       \* engine processes: the first, then one per restart
    MaxPresses,       \* the user's Stop and Continue presses, together
    LeaseCanRunOut,   \* the event loop can stall past the lease (60 s) of a run it runs
    BudgetCanRunOut   \* an allowance can run out (a quota, the cloud computer's hours)

NoEngine == 0
Engines == 1..MaxEngines

VARIABLES
    status,       \* tasks.status, "none" before the user asks
    stopReq,      \* tasks.stop_requested
    wait,         \* tasks.wait_reason: none, approval, quota, reconciliation
    owner,        \* tasks.owner: the engine whose execution holds it, NoEngine for NULL
    epoch,        \* tasks.epoch: one more at each claim
    leaseLive,    \* tasks.lease_until is still ahead
    uncertain,    \* a step a killed engine left started: task_steps to reconcile first
    card,         \* the approval card the task's run proposed: none, pending, going,
                  \* settled, withdrawn
    engine,       \* the engine process now (its Agent.owner)
    up,           \* whether it runs (FALSE between a kill and the next start)
    pc,           \* each run: unused, reconciling, started, going, ended, done, dead
    rEngine,      \* the engine whose claim started the run
    rEpoch,       \* the epoch its claim wrote: the run's tasks.Task copy
    ending,       \* runs.ending: none (no row), going (NULL), or how it ended
    lastEv,       \* the run's last MessageComplete status
    superseded,   \* _task_events saw its last event after another execution took the task
    session,      \* LiveSession._run: the run the chat forwards, NoRun for none
    presses,
    budgetHit,
    userStopped   \* the user's Stop took, and no Continue or Try again since

vars == <<status, stopReq, wait, owner, epoch, leaseLive, uncertain, card, engine, up, pc,
          rEngine, rEpoch, ending, lastEv, superseded, session, presses, budgetHit,
          userStopped>>
task == <<status, stopReq, wait, owner, epoch, leaseLive>>
runVars == <<pc, rEngine, rEpoch, ending, lastEv, superseded>>

Statuses == {"ready", "running", "waiting", "completed", "failed", "stopped"}
Endings == {"answered", "waiting", "stopped", "yielded", "failed", "superseded", "cancelled"}

\* lifecycles.TASKS.moves, as declared.
Moves ==
    [s \in Statuses |->
        CASE s = "ready" -> {"ready", "running", "waiting", "completed", "failed", "stopped"}
          [] s = "running" -> {"running", "ready", "waiting", "completed", "failed", "stopped"}
          [] s = "waiting" -> {"ready", "waiting", "completed", "failed", "stopped"}
          [] s = "completed" -> {"ready", "waiting", "stopped"}
          [] s = "failed" -> {"ready", "waiting"}
          [] s = "stopped" -> {"ready", "waiting", "stopped"}]

\* Lifecycle.sources: the states that may move to `to`.
Sources(to) == {s \in Statuses : to \in Moves[s]}
Unfinished == {"ready", "running", "waiting"}
\* The waits only the user's own act ends (waits.ENDED_BY_THE_REP), and those an allowance's
\* pause leaves as they are (waits.SET_ASIDE).
EndedByTheUser == {"approval", "reconciliation"}
SetAside == {"approval", "reconciliation"}

\* tasks.finish's sources: only unfinished work ends, and a stopped run's own end.
FinishFroms(to) == {s \in Sources(to) : s \in Unfinished \/ (s = to /\ to = "stopped")}

TypeOK ==
    /\ status \in Statuses \cup {"none"}
    /\ stopReq \in BOOLEAN
    /\ wait \in {"none", "approval", "quota", "reconciliation"}
    /\ owner \in Engines \cup {NoEngine}
    /\ epoch \in Nat
    /\ leaseLive \in BOOLEAN
    /\ uncertain \in BOOLEAN
    /\ card \in {"none", "pending", "going", "settled", "withdrawn"}
    /\ engine \in Engines
    /\ up \in BOOLEAN
    /\ pc \in [Runs -> {"unused", "reconciling", "started", "going", "ended", "done", "dead"}]
    /\ rEngine \in [Runs -> Engines \cup {NoEngine}]
    /\ rEpoch \in [Runs -> Nat]
    /\ ending \in [Runs -> Endings \cup {"none", "going"}]
    /\ lastEv \in [Runs -> {"none", "complete", "error", "interrupted", "yielded"}]
    /\ superseded \in [Runs -> BOOLEAN]
    /\ session \in Runs \cup {NoRun}
    /\ presses \in 0..MaxPresses
    /\ budgetHit \in BOOLEAN
    /\ userStopped \in BOOLEAN

Init ==
    /\ status = "none"
    /\ stopReq = FALSE
    /\ wait = "none"
    /\ owner = NoEngine
    /\ epoch = 0
    /\ leaseLive = FALSE
    /\ uncertain = FALSE
    /\ card = "none"
    /\ engine = 1
    /\ up = TRUE
    /\ pc = [r \in Runs |-> "unused"]
    /\ rEngine = [r \in Runs |-> NoEngine]
    /\ rEpoch = [r \in Runs |-> 0]
    /\ ending = [r \in Runs |-> "none"]
    /\ lastEv = [r \in Runs |-> "none"]
    /\ superseded = [r \in Runs |-> FALSE]
    /\ session = NoRun
    /\ presses = 0
    /\ budgetHit = FALSE
    /\ userStopped = FALSE

\* tasks.same_execution: the row's owner and epoch are the run's.
SameExecution(r) == owner = rEngine[r] /\ epoch = rEpoch[r]
\* tasks.owned (without `now`): its execution, running, and not stopped.
Owns(r) == SameExecution(r) /\ status = "running" /\ ~stopReq

HasFree == \E r \in Runs : pc[r] = "unused"
NewRun == CHOOSE r \in Runs : pc[r] = "unused"

\* tasks.heartbeat renews the lease of the tasks the engine is running or preparing
\* (TaskRecovery.active_ids); a lease it holds runs out only if the event loop stalls.
Renewed == up /\ owner = engine /\ \E r \in Runs : pc[r] \in {"reconciling", "started", "going", "ended"}

-----------------------------------------------------------------------------
(* The user's flow.                                                        *)

\* prompt.submit: Agent.run begins the task running under this engine (tasks.begin), admits it
\* (run_admission.not_started is None) and the chat forwards its run (LiveSession.start_run).
UserAsks ==
    /\ up
    /\ status = "none"
    /\ session = NoRun
    /\ HasFree
    /\ LET r == NewRun
       IN /\ status' = "running"
          /\ owner' = engine
          /\ epoch' = 1
          /\ leaseLive' = TRUE
          /\ pc' = [pc EXCEPT ![r] = "started"]
          /\ rEngine' = [rEngine EXCEPT ![r] = engine]
          /\ rEpoch' = [rEpoch EXCEPT ![r] = 1]
          /\ session' = r
    /\ UNCHANGED <<stopReq, wait, uncertain, card, engine, up, ending, lastEv,
                   superseded, presses, budgetHit, userStopped>>

\* The user's Stop (task_methods.stop): tasks.stop moves unfinished work to stopped with
\* stop_requested and leaves its owner and epoch as they were; the desk withdraws its waiting
\* card (withdraw_task). The chat's run is told to stop (LiveSession.interrupt), which it acts
\* on where it next checks: it no longer owns the task (RunEnds' EndEvents), and its tools are
\* skipped (ProposesCard needs Owns).
UserStops ==
    /\ up
    /\ presses < MaxPresses
    /\ status \in Unfinished
    /\ status' = "stopped"
    /\ stopReq' = TRUE
    /\ wait' = "none"
    /\ card' = IF card = "pending" THEN "withdrawn" ELSE card
    /\ presses' = presses + 1
    /\ userStopped' = TRUE
    /\ UNCHANGED <<owner, epoch, leaseLive, uncertain, engine, up, pc, rEngine, rEpoch, ending,
                   lastEv, superseded, session, budgetHit>>

\* Continue, or Try again on a stuck card (task_methods.continue_task, _try_again): refused
\* for a wait only the user's own act ends and for a step still to reconcile; then
\* tasks.continue_task moves stalled work (waiting, stopped, failed) to ready, unowned.
UserContinues ==
    /\ up
    /\ presses < MaxPresses
    /\ status \in {"waiting", "stopped", "failed"}
    /\ wait \notin EndedByTheUser
    /\ ~uncertain
    /\ status' = "ready"
    /\ stopReq' = FALSE
    /\ wait' = "none"
    /\ owner' = NoEngine
    /\ leaseLive' = FALSE
    /\ presses' = presses + 1
    /\ userStopped' = FALSE
    /\ UNCHANGED <<epoch, uncertain, card, engine, up, runVars, session, budgetHit>>

\* The user's yes or no on the card (ApprovalDesk.decide); a yes is carried out in the
\* background.
UserDecidesCard ==
    /\ up
    /\ card = "pending"
    /\ card' = "going"
    /\ UNCHANGED <<task, uncertain, engine, up, runVars, session, presses, budgetHit, userStopped>>

\* The card settles (sent, failed or dismissed) and action_reviews.settle wakes the work that
\* waited on it, fenced on waiting for approval and not stopped.
CardSettles ==
    /\ up
    /\ card = "going"
    /\ card' = "settled"
    /\ IF status = "waiting" /\ wait = "approval" /\ ~stopReq
       THEN /\ status' = "ready"
            /\ wait' = "none"
       ELSE UNCHANGED <<status, wait>>
    /\ UNCHANGED <<stopReq, owner, epoch, leaseLive, uncertain, engine, up, runVars, session,
                   presses, budgetHit, userStopped>>

-----------------------------------------------------------------------------
(* Atlas's side.                                                           *)

\* The pass loop's take-up (TaskRecovery.take_up_ready, _take_up): ready work, or running work
\* whose lease ran out, that no run of the chat is forwarding (`session.running`), is claimed
\* (tasks.claim: not stopped, a new epoch). Work with a step to reconcile awaits `reconcile`
\* first; the rest starts its run at once (_start). The pass awaits each take-up in turn.
Claim ==
    /\ up
    /\ session = NoRun
    /\ HasFree
    /\ ~\E q \in Runs : pc[q] = "reconciling"
    /\ status = "ready" \/ (status = "running" /\ ~leaseLive)
    /\ ~stopReq
    /\ LET r == NewRun
       IN /\ status' = "running"
          /\ owner' = engine
          /\ epoch' = epoch + 1
          /\ leaseLive' = TRUE
          /\ rEngine' = [rEngine EXCEPT ![r] = engine]
          /\ rEpoch' = [rEpoch EXCEPT ![r] = epoch + 1]
          /\ IF uncertain
             THEN /\ pc' = [pc EXCEPT ![r] = "reconciling"]
                  /\ UNCHANGED session
             ELSE /\ pc' = [pc EXCEPT ![r] = "started"]
                  /\ session' = r
    /\ UNCHANGED <<stopReq, wait, uncertain, card, engine, up, ending, lastEv,
                   superseded, presses, budgetHit, userStopped>>

\* After `await reconcile`: a step still unknown leaves the claimed work waiting
\* (tasks.finish(claimed, "waiting"), fenced on the claim's owner and epoch).
ReconcileWaits(r) ==
    /\ up
    /\ pc[r] = "reconciling"
    /\ IF SameExecution(r) /\ status \in FinishFroms("waiting")
       THEN /\ status' = "waiting"
            /\ wait' = "reconciliation"
            /\ owner' = NoEngine
            /\ leaseLive' = FALSE
       ELSE UNCHANGED <<status, wait, owner, leaseLive>>
    /\ pc' = [pc EXCEPT ![r] = "done"]
    /\ UNCHANGED <<stopReq, epoch, uncertain, card, engine, up, rEngine, rEpoch, ending,
                   lastEv, superseded, session, presses, budgetHit, userStopped>>

\* After `await reconcile`: every step has its outcome, and _start starts the run, without
\* looking at the row again.
ReconcileClears(r) ==
    /\ up
    /\ pc[r] = "reconciling"
    /\ session = NoRun
    /\ uncertain' = FALSE
    /\ pc' = [pc EXCEPT ![r] = "started"]
    /\ session' = r
    /\ UNCHANGED <<task, card, engine, up, rEngine, rEpoch, ending, lastEv, superseded,
                   presses, budgetHit, userStopped>>

\* `reconcile` raises: take_up_ready's `except` fails the work (task_recovery._fail,
\* tasks.fail: TASKS.move to failed, from wherever that may move).
ReconcileRaises(r) ==
    /\ up
    /\ pc[r] = "reconciling"
    /\ IF status \in Sources("failed")
       THEN /\ status' = "failed"
            /\ stopReq' = FALSE
            /\ wait' = "none"
            /\ owner' = NoEngine
            /\ leaseLive' = FALSE
       ELSE UNCHANGED <<status, stopReq, wait, owner, leaseLive>>
    /\ pc' = [pc EXCEPT ![r] = "done"]
    /\ UNCHANGED <<epoch, uncertain, card, engine, up, rEngine, rEpoch, ending, lastEv,
                   superseded, session, presses, budgetHit, userStopped>>

\* _task_events starts: run_record.begun writes the run's row, its ending NULL (runs.begin).
RunBegins(r) ==
    /\ up
    /\ pc[r] = "started"
    /\ pc' = [pc EXCEPT ![r] = "going"]
    /\ ending' = [ending EXCEPT ![r] = "going"]
    /\ UNCHANGED <<task, uncertain, card, engine, up, rEngine, rEpoch, lastEv,
                   superseded, session, presses, budgetHit, userStopped>>

\* A tool proposes a card (approvals.create_card); its step starts only while the run owns
\* the task (tasks.start_step). Proposing never blocks the run.
ProposesCard(r) ==
    /\ up
    /\ pc[r] = "going"
    /\ Owns(r)
    /\ card = "none"
    /\ card' = "pending"
    /\ UNCHANGED <<task, uncertain, engine, up, runVars, session, presses, budgetHit,
                   userStopped>>

\* An allowance runs out (a tool's refusal: youtube_quota, research_charges,
\* computer_costs.admit; or the upkeep pass's hours): task_suspension.suspend_family. Work
\* mid-turn (running, its lease ahead) is only marked and stops at its next turn; other
\* unfinished work not set aside waits, its execution fenced off (owner NULL, a new epoch).
BudgetRunsOut ==
    /\ BudgetCanRunOut
    /\ up
    /\ ~budgetHit
    /\ status \in Unfinished
    /\ ~(status = "waiting" /\ wait \in SetAside)
    /\ budgetHit' = TRUE
    /\ IF status = "running" /\ leaseLive
       THEN /\ wait' = "quota"
            /\ UNCHANGED <<status, owner, epoch, leaseLive>>
       ELSE /\ status' = "waiting"
            /\ wait' = "quota"
            /\ owner' = NoEngine
            /\ epoch' = epoch + 1
            /\ leaseLive' = FALSE
    /\ UNCHANGED <<stopReq, uncertain, card, engine, up, runVars, session, presses, userStopped>>

\* The lease runs out: the engine that held it is gone, holds no run of it, or its event loop
\* stalled. tasks.heartbeat never brings a lease back once it ran out.
LeaseRunsOut ==
    /\ status = "running"
    /\ leaseLive
    /\ LeaseCanRunOut \/ ~Renewed
    /\ leaseLive' = FALSE
    /\ UNCHANGED <<status, stopReq, wait, owner, epoch, uncertain, card, engine, up, runVars,
                   session, presses, budgetHit, userStopped>>

\* The events a run's turn can end on (loop._turns): task_endings.lost at the top of a turn
\* yields for the restart when only the lease ran out, else stops the run; a run marked by an
\* allowance stops (task_suspension.stops_at_its_turn); a turn in flight may still complete or
\* error after the lease ran out (for example, timing out on wake from sleep).
EndEvents(r) ==
    IF Owns(r) /\ ~leaseLive THEN {"yielded", "complete", "error"}
    ELSE IF Owns(r) THEN {"complete", "error"} \cup (IF wait = "quota" THEN {"interrupted"} ELSE {})
    ELSE {"interrupted", "complete", "error"}

\* task_endings.finished for the run's last event: waiting on its card, else completed, failed
\* or stopped; a wait the task kept (an allowance's, a step to reconcile) stands, but not over a
\* marked run that answered; stop_requested makes it stopped. tasks.finish moves the row,
\* fenced on the run's owner and epoch and on FinishFroms; a stopped end then calls tasks.stop.
Finish(r, ev) ==
    LET waiting0 == IF card \in {"pending", "going"} THEN "approval" ELSE "none"
        state0 == IF waiting0 # "none" THEN "waiting"
                  ELSE CASE ev = "complete" -> "completed"
                         [] ev = "error" -> "failed"
                         [] ev = "interrupted" -> "stopped"
        doneWhenMarked == state0 = "completed" /\ status = "running" /\ wait = "quota"
        kept == wait \in {"quota", "reconciliation"} /\ ~doneWhenMarked
        state1 == IF kept THEN "waiting" ELSE state0
        waiting1 == IF kept THEN wait ELSE waiting0
        to == IF stopReq THEN "stopped" ELSE state1
        towait == IF stopReq THEN "none" ELSE waiting1
        moved == status \in FinishFroms(to)
        after == IF moved THEN to ELSE status
    IN /\ IF to = "stopped" /\ after \notin {"completed", "failed"}
          THEN /\ status' = "stopped"
               /\ stopReq' = TRUE
               /\ wait' = "none"
          ELSE /\ status' = after
               /\ wait' = IF moved THEN towait ELSE wait
               /\ UNCHANGED stopReq
       /\ owner' = IF moved THEN NoEngine ELSE owner
       /\ leaseLive' = IF moved THEN FALSE ELSE leaseLive
       /\ UNCHANGED epoch

\* The run's last event reaches _task_events: one it sees after another execution took the
\* task changes nothing (superseded); a restart yield gives the task back ready
\* (task_endings.yielded, tasks.requeue: its execution, running, not stopped); an error after
\* the lease expired with no card or kept wait also requeues and yields (task_endings.finished);
\* any other end is Finish.
RunEnds(r) ==
    /\ up
    /\ pc[r] = "going"
    /\ \E ev \in EndEvents(r) :
          LET requeuedError ==
                ev = "error" /\ Owns(r) /\ ~leaseLive
                /\ card \notin {"pending", "going"} /\ wait = "none"
              wireEv == IF requeuedError THEN "yielded" ELSE ev
          IN /\ lastEv' = [lastEv EXCEPT ![r] = IF SameExecution(r) THEN wireEv ELSE "interrupted"]
             /\ superseded' = [superseded EXCEPT ![r] = ~SameExecution(r)]
             /\ IF ~SameExecution(r)
                THEN UNCHANGED task
                ELSE IF ev = "yielded" \/ requeuedError
                THEN IF Owns(r)
                     THEN /\ status' = "ready"
                          /\ owner' = NoEngine
                          /\ leaseLive' = FALSE
                          /\ UNCHANGED <<stopReq, wait, epoch>>
                     ELSE UNCHANGED task
                ELSE Finish(r, ev)
    /\ pc' = [pc EXCEPT ![r] = "ended"]
    /\ UNCHANGED <<uncertain, card, engine, up, rEngine, rEpoch, ending, session,
                   presses, budgetHit, userStopped>>

\* run_record._ending: how the run ended, read off the task as it stands now.
EndingOf(r) ==
    IF superseded[r] THEN "superseded"
    ELSE CASE status = "completed" -> "answered"
           [] status = "waiting" -> "waiting"
           [] status = "stopped" -> "stopped"
           [] status = "failed" -> "failed"
           [] OTHER -> IF lastEv[r] = "yielded" THEN "yielded" ELSE "superseded"

\* _task_events' `finally`: run_record.ended writes the run's ending once (runs.end,
\* RUNS.move from going); then the chat stops forwarding it (LiveSession._forward's
\* `finally`), and take-up may start the next run.
RunRecorded(r) ==
    /\ up
    /\ pc[r] = "ended"
    /\ ending' = [ending EXCEPT ![r] = IF @ = "going" THEN EndingOf(r) ELSE @]
    /\ pc' = [pc EXCEPT ![r] = "done"]
    /\ session' = IF session = r THEN NoRun ELSE session
    /\ UNCHANGED <<task, uncertain, card, engine, up, rEngine, rEpoch, lastEv,
                   superseded, presses, budgetHit, userStopped>>

\* The engine is killed. Its runs stop where they are, their rows as they left them; a step
\* one was taking may be left started, to reconcile.
Crash ==
    /\ up
    /\ engine < MaxEngines
    /\ up' = FALSE
    /\ pc' = [r \in Runs |-> IF pc[r] \in {"reconciling", "started", "going", "ended"}
                             THEN "dead" ELSE pc[r]]
    /\ session' = NoRun
    /\ \E cut \in BOOLEAN :
          uncertain' = (uncertain \/ (cut /\ \E r \in Runs : pc[r] = "going" /\ Owns(r)))
    /\ UNCHANGED <<task, card, engine, rEngine, rEpoch, ending, lastEv, superseded,
                   presses, budgetHit, userStopped>>

\* The next engine starts (app._profile_database), before any work: run_record.
\* settle_interrupted ends each run left going `cancelled` (runs.left_going, runs.end).
StartUp ==
    /\ ~up
    /\ up' = TRUE
    /\ engine' = engine + 1
    /\ ending' = [r \in Runs |-> IF ending[r] = "going" THEN "cancelled" ELSE ending[r]]
    /\ UNCHANGED <<task, uncertain, card, pc, rEngine, rEpoch, lastEv, superseded,
                   session, presses, budgetHit, userStopped>>

Next ==
    \/ UserAsks
    \/ UserStops
    \/ UserContinues
    \/ UserDecidesCard
    \/ CardSettles
    \/ Claim
    \/ \E r \in Runs : ReconcileWaits(r)
    \/ \E r \in Runs : ReconcileClears(r)
    \/ \E r \in Runs : ReconcileRaises(r)
    \/ \E r \in Runs : RunBegins(r)
    \/ \E r \in Runs : ProposesCard(r)
    \/ \E r \in Runs : RunEnds(r)
    \/ \E r \in Runs : RunRecorded(r)
    \/ BudgetRunsOut
    \/ LeaseRunsOut
    \/ Crash
    \/ StartUp

Fair ==
    /\ WF_vars(StartUp)
    /\ WF_vars(LeaseRunsOut)
    /\ WF_vars(Claim)
    /\ WF_vars(CardSettles)
    /\ \A r \in Runs :
        WF_vars(
            ReconcileWaits(r) \/ ReconcileClears(r) \/ ReconcileRaises(r)
            \/ RunBegins(r) \/ RunEnds(r) \/ RunRecorded(r)
        )

Spec == Init /\ [][Next]_vars /\ Fair

\* The user-flow chart's VIEW (flow/Flow.cfg): the runs' own records (how each ended) never
\* change where the task goes, so states that differ only there are drawn as one.
FlowView == <<task, uncertain, card, engine, up, pc, rEngine, rEpoch, session, presses,
              budgetHit, userStopped>>

-----------------------------------------------------------------------------
(* What the user is promised.                                              *)

\* The user's Stop holds until their own Continue or Try again: a run that ends late, start-up
\* recovery, a card decided later, an allowance running out or a lease running out never
\* brings the work back.
StopStaysStopped == userStopped => status = "stopped" /\ stopReq

\* Nothing holds work no run is working on: once an engine is up, every run with no ending is
\* one of its own (start-up recovery ended the last engine's `cancelled`), and work that is
\* queued, waiting or ended has no owner (an allowance's pause leaves no run holding it).
NothingOwnsIdleWork ==
    /\ up => \A r \in Runs : ending[r] = "going" => rEngine[r] = engine
    /\ status \in {"ready", "waiting", "completed", "failed"} => owner = NoEngine

\* Liveness: started runs and decided cards do not stay wedged forever.
ActiveRunsFinish ==
    \A r \in Runs : (pc[r] \in {"reconciling", "started", "going", "ended"}) ~> (pc[r] \in {"done", "dead"})

DecidedCardSettles == (card = "going") ~> (card = "settled")
=============================================================================
