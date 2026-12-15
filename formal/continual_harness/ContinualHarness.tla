--------------------------- MODULE ContinualHarness ---------------------------
(***************************************************************************)
(* Continual harness two-phase CAS refinement, snapshot rollback,          *)
(* automated evaluation, and Forget-everything hold/purge across two       *)
(* stores:                                                                 *)
(*   1. HARNESS_STATE.json (`atlas/memory/continual_harness.py`):          *)
(*      versioned learned entries (`candidate`, `global`, `archived`)      *)
(*      gated by CAS (`_precondition_error`) and threat/credential policy  *)
(*      (`_policy_error`).                                                 *)
(*   2. SQLite `refinement_ledger` (`continual_harness.py`,                *)
(*      `atlas/harness/refinement_evaluator.py`,                           *)
(*      `atlas/store/self_improvement_forget.py`):                         *)
(*      refinement audit rows (`pending_eval` -> `confirmed` | `rejected`  *)
(*      | `rolled_back` | `pruned`) carrying exact pre-edit snapshots for  *)
(*      rollback.                                                          *)
(*                                                                         *)
(* In-flight refinement plans (`fast_refiner._prepare_batch` -> await      *)
(* `transport.reply` -> `_commit_plan`) can interleave with concurrent     *)
(* refinements and with Forget everything (`atlas/api/forgetting.py`:      *)
(* `forget_hold.holding()` -> `engine.loops.paused()` ->                   *)
(* `continual_harness.forget_all()` -> `self_improvement_forget.forget_all`*)
(* -> release hold).                                                       *)
(***************************************************************************)
EXTENDS Naturals, FiniteSets

CONSTANTS
    Keys,         \* harness entry keys (`kind:id`)
    Refs,         \* refinement slots
    NoRef,        \* sentinel when no refinement last wrote a key
    MaxVer,       \* upper bound on entry versions (>= 3 * Cardinality(Refs))
    MaxForgets,   \* maximum Forget-everything cycles
    AllowUnsafe,  \* whether unsafe/credential-bearing proposals are explored
    AllowForget   \* whether Forget-everything cycles are explored

VARIABLES
    entry,            \* HARNESS_STATE.json entries by key
    ledger,           \* SQLite refinement_ledger rows by refinement slot
    plan,             \* in-flight refiner plans (between _prepare_batch and commit)
    forgetPhase,      \* "idle", "holding", "files_purged", or "purged"
    forgetEpoch,      \* count of completed Forget-everything purges
    lastWriter,       \* ghost: refinement slot that last mutated each key
    lostUpdate,       \* ghost: TRUE if a stale baseline committed over a newer version
    rollbackMismatch  \* ghost: TRUE if rollback failed to restore the exact pre-snapshot

vars == <<entry, ledger, plan, forgetPhase, forgetEpoch, lastWriter, lostUpdate, rollbackMismatch>>

Scopes == {"none", "candidate", "global", "archived"}
Statuses == {"none", "pending_eval", "confirmed", "rejected", "rolled_back", "pruned"}
Settled == {"confirmed", "rejected", "rolled_back", "pruned", "none"}
Actions == {"create", "update", "delete"}
Vals == 0..2

EmptyEntry(ep) ==
    [present |-> FALSE, scope |-> "none", ver |-> 0, val |-> 0, safe |-> TRUE, epoch |-> ep]

EmptyLedger(ep) ==
    [status |-> "none",
     key |-> CHOOSE k \in Keys : TRUE,
     hasSnap |-> FALSE,
     snapPresent |-> FALSE,
     snapScope |-> "none",
     snapVer |-> 0,
     snapVal |-> 0,
     snapSafe |-> TRUE,
     epoch |-> ep]

EmptyPlan ==
    [active |-> FALSE,
     key |-> CHOOSE k \in Keys : TRUE,
     act |-> "create",
     val |-> 0,
     safe |-> TRUE,
     baseVer |-> 0,
     epoch |-> 0]

TypeOK ==
    /\ entry \in [Keys -> [present : BOOLEAN,
                           scope : Scopes,
                           ver : 0..MaxVer,
                           val : Vals,
                           safe : BOOLEAN,
                           epoch : 0..MaxForgets]]
    /\ ledger \in [Refs -> [status : Statuses,
                            key : Keys,
                            hasSnap : BOOLEAN,
                            snapPresent : BOOLEAN,
                            snapScope : Scopes,
                            snapVer : 0..MaxVer,
                            snapVal : Vals,
                            snapSafe : BOOLEAN,
                            epoch : 0..MaxForgets]]
    /\ plan \in [Refs -> [active : BOOLEAN,
                          key : Keys,
                          act : Actions,
                          val : Vals,
                          safe : BOOLEAN,
                          baseVer : 0..MaxVer,
                          epoch : 0..MaxForgets]]
    /\ forgetPhase \in {"idle", "holding", "files_purged", "purged"}
    /\ forgetEpoch \in 0..MaxForgets
    /\ lastWriter \in [Keys -> Refs \cup {NoRef}]
    /\ lostUpdate \in BOOLEAN
    /\ rollbackMismatch \in BOOLEAN

Init ==
    /\ entry = [k \in Keys |-> EmptyEntry(0)]
    /\ ledger = [r \in Refs |-> EmptyLedger(0)]
    /\ plan = [r \in Refs |-> EmptyPlan]
    /\ forgetPhase = "idle"
    /\ forgetEpoch = 0
    /\ lastWriter = [k \in Keys |-> NoRef]
    /\ lostUpdate = FALSE
    /\ rollbackMismatch = FALSE

\* ------------------------------------------------------------------------------------------
\* Helpers matching continual_harness.py guards and rollback restoration.

\* continual_harness._precondition_error: CAS version check plus create/non-create existence.
CASStale(r) ==
    LET k == plan[r].key
        cur == entry[k]
        act == plan[r].act
    IN \/ plan[r].baseVer # cur.ver
       \/ (act = "create" /\ cur.present)
       \/ (act # "create" /\ ~cur.present)

\* continual_harness._policy_error: threat scan, instruction check, credential & policy gates.
PolicyBlocked(r) ==
    plan[r].act \in {"create", "update"} /\ ~plan[r].safe

\* continual_harness._restore_entry: exact restoration of the recorded `before` snapshot.
RestoredEntry(r) ==
    LET k == ledger[r].key
        cur == entry[k]
    IN IF ~ledger[r].snapPresent
       THEN EmptyEntry(ledger[r].epoch)
       ELSE [present |-> TRUE,
             scope |-> ledger[r].snapScope,
             ver |-> (IF cur.present THEN cur.ver ELSE ledger[r].snapVer) + 1,
             val |-> ledger[r].snapVal,
             safe |-> ledger[r].snapSafe,
             epoch |-> ledger[r].epoch]

\* ------------------------------------------------------------------------------------------
\* Refinement planning and two-phase CAS commit (fast_refiner.py + continual_harness.py).

\* fast_refiner._precheck_skip + _prepare_batch: while Forget hold is free, load HARNESS_STATE
\* and snapshot baseline_versions[k] before awaiting the model reply.
PlanRefinement(r, k, act, val, isSafe) ==
    /\ forgetPhase = "idle"
    /\ ~plan[r].active
    /\ ledger[r].status = "none"
    /\ (isSafe \/ AllowUnsafe)
    /\ \/ (act = "create" /\ ~entry[k].present /\ val \in {1, 2})
       \/ (act = "update" /\ entry[k].present /\ val \in {1, 2})
       \/ (act = "delete" /\ entry[k].present /\ val = 0 /\ isSafe)
    /\ plan' = [plan EXCEPT ![r] = [active |-> TRUE,
                                    key |-> k,
                                    act |-> act,
                                    val |-> val,
                                    safe |-> isSafe,
                                    baseVer |-> entry[k].ver,
                                    epoch |-> forgetEpoch]]
    /\ UNCHANGED <<entry, ledger, forgetPhase, forgetEpoch, lastWriter, lostUpdate,
                   rollbackMismatch>>

\* fast_refiner.run_fast_refinement post-await guard: when Forget hold is active, abort the
\* in-flight plan without writing to HARNESS_STATE.json or refinement_ledger.
AbortOnForgetHold(r) ==
    /\ plan[r].active
    /\ forgetPhase # "idle"
    /\ plan' = [plan EXCEPT ![r].active = FALSE]
    /\ UNCHANGED <<entry, ledger, forgetPhase, forgetEpoch, lastWriter, lostUpdate,
                   rollbackMismatch>>

\* continual_harness.commit_refinement (under file_lock): validate CAS and policy gates,
\* then atomically persist HARNESS_STATE.json and the refinement_ledger row.
\* Provenance epoch is plan[r].epoch (the Forget epoch whose signals produced the plan).
CommitRefinement(r) ==
    /\ plan[r].active
    /\ forgetPhase = "idle"
    /\ LET k == plan[r].key
           cur == entry[k]
           act == plan[r].act
           ep == plan[r].epoch
           rejected == CASStale(r) \/ PolicyBlocked(r)
       IN IF rejected
          THEN /\ ledger' = [ledger EXCEPT ![r] = [status |-> "rejected",
                                                   key |-> k,
                                                   hasSnap |-> FALSE,
                                                   snapPresent |-> FALSE,
                                                   snapScope |-> "none",
                                                   snapVer |-> 0,
                                                   snapVal |-> 0,
                                                   snapSafe |-> TRUE,
                                                   epoch |-> ep]]
               /\ plan' = [plan EXCEPT ![r].active = FALSE]
               /\ UNCHANGED <<entry, forgetPhase, forgetEpoch, lastWriter, lostUpdate,
                              rollbackMismatch>>
          ELSE /\ lostUpdate' = (lostUpdate \/ (plan[r].baseVer # cur.ver)
                                 \/ (act = "create" /\ cur.present)
                                 \/ (act # "create" /\ ~cur.present))
               /\ entry' = [entry EXCEPT ![k] =
                    IF act = "delete"
                    THEN EmptyEntry(ep)
                    ELSE [present |-> TRUE,
                          scope |-> "candidate",
                          ver |-> cur.ver + 1,
                          val |-> plan[r].val,
                          safe |-> plan[r].safe,
                          epoch |-> ep]]
               /\ ledger' = [ledger EXCEPT ![r] = [
                    status |-> IF act = "delete" THEN "confirmed" ELSE "pending_eval",
                    key |-> k,
                    hasSnap |-> TRUE,
                    snapPresent |-> cur.present,
                    snapScope |-> cur.scope,
                    snapVer |-> cur.ver,
                    snapVal |-> cur.val,
                    snapSafe |-> cur.safe,
                    epoch |-> ep]]
               /\ plan' = [plan EXCEPT ![r].active = FALSE]
               /\ lastWriter' = [lastWriter EXCEPT ![k] = r]
               /\ UNCHANGED <<forgetPhase, forgetEpoch, rollbackMismatch>>

\* ------------------------------------------------------------------------------------------
\* Closed-loop evaluation (atlas/harness/refinement_evaluator.py).

\* refinement_evaluator._promote_refinement: candidate met improvement & fail-rate thresholds;
\* promote entry to global scope and mark ledger row confirmed.
EvaluatePromote(r) ==
    /\ forgetPhase = "idle"
    /\ ledger[r].status = "pending_eval"
    /\ LET k == ledger[r].key
           cur == entry[k]
       IN /\ cur.present
          /\ cur.scope # "archived"
          /\ cur.safe
          /\ entry' = [entry EXCEPT ![k].scope = "global",
                                    ![k].ver = cur.ver + 1,
                                    ![k].epoch = ledger[r].epoch]
          /\ ledger' = [ledger EXCEPT ![r].status = "confirmed"]
          /\ lastWriter' = [lastWriter EXCEPT ![k] = r]
          /\ UNCHANGED <<plan, forgetPhase, forgetEpoch, lostUpdate, rollbackMismatch>>

\* refinement_evaluator._prune_refinement: candidate expired past TTL without confirmation;
\* archive entry and mark ledger row pruned.
EvaluatePrune(r) ==
    /\ forgetPhase = "idle"
    /\ ledger[r].status = "pending_eval"
    /\ LET k == ledger[r].key
           cur == entry[k]
       IN /\ cur.present
          /\ cur.scope # "archived"
          /\ entry' = [entry EXCEPT ![k].scope = "archived",
                                    ![k].ver = cur.ver + 1,
                                    ![k].epoch = ledger[r].epoch]
          /\ ledger' = [ledger EXCEPT ![r].status = "pruned"]
          /\ lastWriter' = [lastWriter EXCEPT ![k] = r]
          /\ UNCHANGED <<plan, forgetPhase, forgetEpoch, lostUpdate, rollbackMismatch>>

\* refinement_evaluator._evaluate_one: when no live entries remain for a pending refinement
\* (deleted or archived by another refinement), mark the ledger row confirmed.
EvaluateCleared(r) ==
    /\ forgetPhase = "idle"
    /\ ledger[r].status = "pending_eval"
    /\ LET k == ledger[r].key
           cur == entry[k]
       IN /\ (~cur.present \/ cur.scope = "archived")
          /\ ledger' = [ledger EXCEPT ![r].status = "confirmed"]
          /\ UNCHANGED <<entry, plan, forgetPhase, forgetEpoch, lastWriter, lostUpdate,
                         rollbackMismatch>>

\* refinement_evaluator._apply_sampled_verdict -> continual_harness.rollback_refinement:
\* candidate regressed; restore exact `before` snapshot and mark ledger row rolled_back.
EvaluateRollback(r) ==
    /\ forgetPhase = "idle"
    /\ ledger[r].status = "pending_eval"
    /\ ledger[r].hasSnap
    /\ LET k == ledger[r].key
           cur == entry[k]
           nextEntry == RestoredEntry(r)
       IN /\ cur.present
          /\ cur.scope # "archived"
          /\ entry' = [entry EXCEPT ![k] = nextEntry]
          /\ rollbackMismatch' = (rollbackMismatch \/
               (lastWriter[k] = r /\
                 (nextEntry.present # ledger[r].snapPresent
                  \/ nextEntry.scope # ledger[r].snapScope
                  \/ nextEntry.val # ledger[r].snapVal)))
          /\ ledger' = [ledger EXCEPT ![r].status = "rolled_back"]
          /\ lastWriter' = [lastWriter EXCEPT ![k] = NoRef]
          /\ UNCHANGED <<plan, forgetPhase, forgetEpoch, lostUpdate>>

\* Manual operator rollback (continual_harness.rollback_refinement on a confirmed refinement).
ManualRollback(r) ==
    /\ forgetPhase = "idle"
    /\ ledger[r].status = "confirmed"
    /\ ledger[r].hasSnap
    /\ LET k == ledger[r].key
           nextEntry == RestoredEntry(r)
       IN /\ entry' = [entry EXCEPT ![k] = nextEntry]
          /\ rollbackMismatch' = (rollbackMismatch \/
               (lastWriter[k] = r /\
                 (nextEntry.present # ledger[r].snapPresent
                  \/ nextEntry.scope # ledger[r].snapScope
                  \/ nextEntry.val # ledger[r].snapVal)))
          /\ ledger' = [ledger EXCEPT ![r].status = "rolled_back"]
          /\ lastWriter' = [lastWriter EXCEPT ![k] = NoRef]
          /\ UNCHANGED <<plan, forgetPhase, forgetEpoch, lostUpdate>>

\* ------------------------------------------------------------------------------------------
\* Forget everything (atlas/api/forgetting.py + continual_harness.forget_all +
\* self_improvement_forget.forget_all).

\* Acquire forget_hold.holding() so no new refinement or evaluation starts.
ForgetStart ==
    /\ AllowForget
    /\ forgetPhase = "idle"
    /\ forgetEpoch < MaxForgets
    /\ forgetPhase' = "holding"
    /\ UNCHANGED <<entry, ledger, plan, forgetEpoch, lastWriter, lostUpdate, rollbackMismatch>>

\* After engine.loops.paused() drains in-flight tasks, memory_forget.forget_all() calls
\* continual_harness.forget_all() to unlink HARNESS_STATE.json.
ForgetPurgeFiles ==
    /\ forgetPhase = "holding"
    /\ \A r \in Refs : ~plan[r].active
    /\ entry' = [k \in Keys |-> EmptyEntry(forgetEpoch + 1)]
    /\ lastWriter' = [k \in Keys |-> NoRef]
    /\ forgetPhase' = "files_purged"
    /\ UNCHANGED <<ledger, plan, forgetEpoch, lostUpdate, rollbackMismatch>>

\* self_improvement_forget.forget_all(database) clears refinement_ledger and outcomes
\* while forget_hold.holding() is still active.
ForgetPurgeLedger ==
    /\ forgetPhase = "files_purged"
    /\ forgetEpoch' = forgetEpoch + 1
    /\ ledger' = [r \in Refs |-> EmptyLedger(forgetEpoch + 1)]
    /\ forgetPhase' = "purged"
    /\ UNCHANGED <<entry, plan, lastWriter, lostUpdate, rollbackMismatch>>

\* Release forget_hold.holding() once both stores are wiped.
ForgetFinish ==
    /\ forgetPhase = "purged"
    /\ forgetPhase' = "idle"
    /\ UNCHANGED <<entry, ledger, plan, forgetEpoch, lastWriter, lostUpdate, rollbackMismatch>>

Next ==
    \/ \E r \in Refs, k \in Keys, act \in Actions, val \in Vals, isSafe \in BOOLEAN :
         PlanRefinement(r, k, act, val, isSafe)
    \/ \E r \in Refs : AbortOnForgetHold(r)
    \/ \E r \in Refs : CommitRefinement(r)
    \/ \E r \in Refs : EvaluatePromote(r)
    \/ \E r \in Refs : EvaluatePrune(r)
    \/ \E r \in Refs : EvaluateCleared(r)
    \/ \E r \in Refs : EvaluateRollback(r)
    \/ \E r \in Refs : ManualRollback(r)
    \/ ForgetStart
    \/ ForgetPurgeFiles
    \/ ForgetPurgeLedger
    \/ ForgetFinish

Fair ==
    /\ \A r \in Refs : WF_vars(AbortOnForgetHold(r))
    /\ WF_vars(ForgetPurgeFiles)
    /\ WF_vars(ForgetPurgeLedger)
    /\ WF_vars(ForgetFinish)
    /\ \A r \in Refs :
         WF_vars(EvaluatePromote(r) \/ EvaluatePrune(r) \/ EvaluateCleared(r) \/ EvaluateRollback(r))

Spec == Init /\ [][Next]_vars /\ Fair

\* ------------------------------------------------------------------------------------------
\* Safety invariants.

\* A stale baseline version/fingerprint never commits over a newer entry version.
CASPreventsLostUpdate == ~lostUpdate

\* Rolling back a pending or confirmed refinement restores the exact prior entry state.
RollbackRestoresPreSnapshot == ~rollbackMismatch

\* Once Forget everything purges under hold, zero active/pending learned entries or ledger
\* rows survive, and nothing from an earlier Forget epoch can ever exist in either store.
ForgetClearsAllLearnedState ==
    /\ (forgetPhase = "purged" =>
         /\ \A k \in Keys : ~entry[k].present
         /\ \A r \in Refs : ledger[r].status = "none")
    /\ \A k \in Keys : entry[k].present => entry[k].epoch = forgetEpoch
    /\ \A r \in Refs : ledger[r].status # "none" => ledger[r].epoch = forgetEpoch

\* Entries failing threat, instruction-security, or credential checks never enter HARNESS_STATE.
UnsafeOrCredentialItemNeverStored ==
    \A k \in Keys : entry[k].present => entry[k].safe

\* ------------------------------------------------------------------------------------------
\* Liveness property.

\* Every pending_eval ledger row eventually settles (confirmed, rejected, rolled_back,
\* pruned, or cleared by Forget everything).
PendingRefinementEventuallySettles ==
    \A r \in Refs : (ledger[r].status = "pending_eval") ~> (ledger[r].status \in Settled)

=============================================================================
