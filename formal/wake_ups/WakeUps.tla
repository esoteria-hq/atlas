------------------------------ MODULE WakeUps ------------------------------
(***************************************************************************)
(* Atlas's proactive work on one Open item: the Wake-up a new email starts *)
(* once the Decision model lets it through, the Wake-up the hourly Round   *)
(* starts for the item, and the item's Next check, which comes back to the *)
(* user's chat that opened the item (a Comeback) or starts a Wake-up. The  *)
(* ADRs are listed below the box.                                          *)
(*                                                                         *)
(* The engine runs on one event loop, and each step here is code with no   *)
(* `await` inside: a pass of proactive.next_check_wakes.start_due, task    *)
(* pickup (api.task_recovery._take_up: `_held`, `tasks.claim`, then the    *)
(* check event_context._refresh makes before the run goes on), a run's end *)
(* (`tasks.finish`, with next_checks._rearm in its transaction). The       *)
(* Decision model's call and a chat's deletion                             *)
(* (task_cleanup.forget_session) await, so each is two steps. A restart    *)
(* comes between steps. Proactivity off only holds work back (pickup,      *)
(* `_come_back`, the Round), so it is left out.                            *)
(*                                                                         *)
(* Time is a clock of ticks. A Next check written "now" or later is the    *)
(* next tick or after: in the code a write's `now` is later than every     *)
(* check time a pass already fired, as the next tick is here.              *)
(***************************************************************************)
\* docs/adr/2026-11-05-the-round-starts-wake-ups.md
\* docs/adr/2026-11-15-a-due-next-check-starts-a-wake-up.md
\* docs/adr/2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md
\* docs/adr/2026-11-15-one-run-per-open-item.md
EXTENDS Naturals, FiniteSets

CONSTANTS
    MaxTime,        \* the clock's last tick
    MaxRestarts,
    MaxWrites,      \* how many times Atlas's runs may write the item
    Landings,       \* where the email's Wake-up lands: a card, a Finding, a result, nothing
    FirstCheck      \* the item's Next check at the start: a check time, or NoCheck (0)

E == 100    \* the Wake-up the new email starts (source mail.changed)
R == 101    \* the Wake-up the hourly Round starts for the item (source atlas.round)
U == 102    \* the user's own turn in the chat that opened the item
NoTask == 0
NoCheck == 0
\* A run's write that closes the item: no check time.
Closes == MaxTime + 2

\* A check time that can come due. The work its firing starts has the same id: one inbox row per
\* item and check time (source atlas.check, version `<item>:<check_at>`).
Fires == 1..MaxTime
\* Check times; MaxTime + 1 never comes due.
Times == 1..(MaxTime + 1)
Tasks == Fires \cup {E, R, U}
\* Atlas's own work, which pickup holds (`open_item_runs._HOLDS`); the user's turns never wait.
Own == Tasks \ {U}
\* `orphan`: left running by an engine that stopped; `busy`: waiting on its own helpers, a
\* command or a busy model (waits.ON_ITS_WAY, RESUMING), which carry it on by themselves;
\* `waiting`: waiting on the user.
Unfinished == {"ready", "running", "orphan", "busy", "waiting"}
Finished == {"none", "completed", "failed", "stopped"}

VARIABLES
    clock,
    itemOpen,       \* open_items.status is open
    followed,       \* open_items.monitoring is active
    checkAt,        \* open_items.check_at, NoCheck for none
    setBy,          \* the check's work that last wrote checkAt itself; NoTask for anyone else
    chatOpened,     \* a chat of the user's opened the item (comebacks.opened_in)
    chatExists,
    newest,         \* the chat's newest top-level task (tasks.latest_top_level)
    handBack,       \* the checks a chat's deletion took, still to hand back (comebacks.leaving)
    kind,           \* what each check time's inbox row started: none yet, a Wake-up, a Comeback
    status,         \* each task
    ran,            \* the check's works whose run started
    eTouched,       \* the email's run reached the item (open_item_touches)
    eRow,           \* the email's inbox row (WAKE_UPS): none, pending, admitted, cancelled
    judging,        \* Decision model calls in flight for it
    eSaid,          \* the Decision model's recorded answer: none, yes, no
    eStarts,        \* Wake-up tasks the email started
    eLanded,        \* where the email's Wake-up landed
    roundStarted,   \* the Round started its Wake-up for the item (one a round)
    dropped,        \* a due Next check was cleared with no run started for it
    cutShort,       \* a check's run was stopped because of the Next check it set itself
    retrying,       \* the work whose model call failed and whose retry the model hasn't
                    \* answered yet (its `task_retries` row, task_progress.RETRYING)
    jumped,         \* work started past other work on its item waiting on such a retry
    overlap,        \* a run of Atlas's own wrote the item while another was at work on it
    restarts,
    writes

vars == <<clock, itemOpen, followed, checkAt, setBy, chatOpened, chatExists, newest, handBack,
          kind, status, ran, retrying, eTouched, eRow, judging, eSaid, eStarts, eLanded,
          roundStarted, dropped, cutShort, overlap, restarts, writes, jumped>>

item == <<itemOpen, followed, checkAt, setBy>>
chat == <<chatOpened, chatExists, newest, handBack>>
email == <<eTouched, eRow, judging, eSaid, eStarts, eLanded>>
history == <<dropped, cutShort, overlap, restarts, writes, jumped>>

TypeOK ==
    /\ clock \in 1..MaxTime
    /\ itemOpen \in BOOLEAN /\ followed \in BOOLEAN
    /\ checkAt \in {NoCheck} \cup Times
    /\ setBy \in {NoTask} \cup Fires
    /\ chatOpened \in BOOLEAN /\ chatExists \in BOOLEAN
    /\ newest \in {NoTask, U} \cup Fires
    /\ handBack \subseteq Fires
    /\ kind \in [Fires -> {"none", "wakeup", "comeback"}]
    /\ status \in [Tasks -> Unfinished \cup Finished]
    /\ ran \subseteq Fires
    /\ retrying \subseteq Fires
    /\ eTouched \in BOOLEAN
    /\ eRow \in {"none", "pending", "admitted", "cancelled"}
    /\ judging \in 0..2
    /\ eSaid \in {"none", "yes", "no"}
    /\ eStarts \in 0..2
    /\ eLanded \in {"none"} \cup Landings
    /\ roundStarted \in BOOLEAN
    /\ dropped \in BOOLEAN /\ cutShort \in BOOLEAN /\ overlap \in BOOLEAN
    /\ jumped \in BOOLEAN
    /\ restarts \in 0..MaxRestarts
    /\ writes \in 0..MaxWrites

Init ==
    /\ clock = 1
    /\ itemOpen = TRUE /\ followed = TRUE /\ checkAt = FirstCheck /\ setBy = NoTask
    /\ chatOpened \in BOOLEAN
    /\ chatExists = chatOpened
    /\ newest = NoTask
    /\ handBack = {}
    /\ kind = [v \in Fires |-> "none"]
    /\ status = [t \in Tasks |-> "none"]
    /\ ran = {}
    /\ retrying = {}
    /\ eTouched = FALSE /\ eRow = "none" /\ judging = 0 /\ eSaid = "none" /\ eStarts = 0
    /\ eLanded = "none"
    /\ roundStarted = FALSE
    /\ dropped = FALSE /\ cutShort = FALSE /\ overlap = FALSE /\ restarts = 0 /\ writes = 0
    /\ jumped = FALSE

-----------------------------------------------------------------------------
(* What a task works on, and who holds whom (store.open_item_runs).        *)

\* `open_item_runs.keys`: a check's work, a Comeback and the Round's Wake-up are on the item from
\* the start; the email's Wake-up, whose source no item cites, is on its thread until its run
\* reaches the item. The user's turns are on nothing.
Keys(t) ==
    IF t = E THEN (IF eTouched THEN {"email thread", "item"} ELSE {"email thread"})
    ELSE IF t = U THEN {}
    ELSE {"item"}

\* At work on what it works on: running in this engine, or waiting on what carries it on by
\* itself.
AtWork(t) == status[t] \in {"running", "busy"}

\* What `open_item_runs._at_work_on` counts as at work: running here or on a live lease, or
\* waiting on its helpers, a command or a busy model (waits.ON_ITS_WAY | waits.RESUMING); with
\* `retries`, also work ready to carry on a busy model's retry the model hasn't answered yet
\* (`status='ready' AND task_progress.RETRYING`).
CountsAsAtWork(t, retries) ==
    \/ status[t] \in {"running", "busy"}
    \/ retries /\ status[t] = "ready" /\ t \in retrying

\* `o` holds `t` (`open_item_runs.held_by`): `o` is at work on what `t` works on. Work carrying on
\* a retry itself is not held by other work only ready to carry on one
\* (`retries=not task_progress.retrying`).
Holds(o, t) == CountsAsAtWork(o, t \notin retrying) /\ Keys(o) \cap Keys(t) # {}

\* `open_item_runs.held_by`: other work of Atlas's own at work on what `t` works on.
HeldBy(t) == t # U /\ \E o \in Own \ {t} : Holds(o, t)

\* Other work of Atlas's own on what `t` works on waits on a busy model's retry, or is ready to
\* carry it on, and the model hasn't answered it yet; `t` carries on no retry itself.
BehindARetry(t) ==
    /\ t # U
    /\ t \notin retrying
    /\ \E o \in Own \ {t} :
        o \in retrying /\ status[o] \in {"busy", "ready"} /\ Keys(o) \cap Keys(t) # {}

IsComeback(t) == t \in Fires /\ kind[t] = "comeback"

ChatQuiet == IF newest = NoTask THEN TRUE ELSE status[newest] \notin Unfinished

\* `comebacks.behind_the_user`: a ready Comeback waits for the user's unfinished turn in its chat.
BehindTheUser(t) == IsComeback(t) /\ status[t] = "ready" /\ newest # t /\ ~ChatQuiet

\* `task_recovery._held`: a Comeback waits behind the user's turn; work waits for other work at
\* work on its item or thread.
Held(t) ==
    \/ BehindTheUser(t)
    \/ HeldBy(t)

\* `event_context._refresh`, at every pickup of work with an inbox row: a check's row needs its
\* Next check to stand as it fired, or as its own run set or cleared it, on a followed item
\* (`next_checks.current`, `_set_by_its_own_work`); the Round's, its item still followed
\* (`round_wake_ups.followed`).
Current(t) ==
    IF t \in Fires THEN itemOpen /\ followed /\ (checkAt = t \/ setBy = t)
    ELSE IF t = R THEN itemOpen /\ followed
    ELSE TRUE

Due == itemOpen /\ followed /\ checkAt # NoCheck /\ checkAt <= clock

\* `next_checks._rearm`, in the transaction of the check's run ending: a Next check later than now,
\* or written since its row fired (`next_checks._later`), is kept; else a failure tries again
\* later, and an end clears it ("the item waits for news"). The run started only while its own
\* check time stood or one it set itself (`Current`), so any other check time cleared here was
\* written after it started and came due while it ran: no run started for it.
Rearm(t, failed) ==
    IF ~itemOpen \/ ~followed \/ (checkAt # NoCheck /\ checkAt # t)
    THEN UNCHANGED <<checkAt, setBy, dropped>>
    ELSE /\ setBy' = NoTask
         /\ IF failed
            THEN /\ checkAt' = clock + 1
                 /\ UNCHANGED dropped
            ELSE /\ checkAt' = NoCheck
                 /\ dropped' = (dropped \/ (checkAt # NoCheck /\ checkAt # t))

-----------------------------------------------------------------------------
(* The actions.                                                            *)

Tick ==
    /\ clock < MaxTime
    /\ clock' = clock + 1
    /\ UNCHANGED <<item, chat, kind, status, ran, retrying, email, roundStarted, history>>

\* proactive.next_check_wakes.start_due for the item, one pass: its due check's row not written
\* yet (`_started`) goes where `comebacks.destination` says. Back to its quiet chat, the row
\* admitted to a hidden turn there (`_come_back`); nothing while the chat's turn is unfinished
\* (`Hold`); else its Wake-up (`event_dispatch.enqueue`).
CheckComesDue ==
    /\ Due
    /\ kind[checkAt] = "none"
    /\ LET v == checkAt IN
       IF chatOpened /\ chatExists
       THEN /\ ChatQuiet
            /\ kind' = [kind EXCEPT ![v] = "comeback"]
            /\ status' = [status EXCEPT ![v] = "ready"]
            /\ newest' = v
       ELSE /\ kind' = [kind EXCEPT ![v] = "wakeup"]
            /\ status' = [status EXCEPT ![v] = "ready"]
            /\ UNCHANGED newest
    /\ UNCHANGED <<item, chatOpened, chatExists, handBack, ran, retrying, email, clock,
                   roundStarted, history>>

\* `task_recovery._take_up`: ready work, or work an engine that stopped left running, that
\* nothing holds is claimed (`tasks.claim`) and checked (`event_context._refresh`): no longer
\* current, it is fenced (`tasks.fence`: stopped, nothing shown).
Pickup(t) ==
    /\ status[t] \in {"ready", "orphan"}
    /\ ~Held(t)
    /\ IF Current(t)
       THEN /\ status' = [status EXCEPT ![t] = "running"]
            /\ ran' = IF t \in Fires THEN ran \cup {t} ELSE ran
            /\ jumped' = (jumped \/ BehindARetry(t))
            /\ UNCHANGED cutShort
       ELSE /\ status' = [status EXCEPT ![t] = "stopped"]
            /\ UNCHANGED <<ran, jumped>>
            /\ cutShort' = (cutShort \/ (itemOpen /\ followed /\ setBy = t))
    /\ UNCHANGED <<item, chat, kind, retrying, email, clock, roundStarted, dropped, overlap,
                   restarts, writes>>

Running(t) == status[t] = "running"

\* `open_item_runs.touch`, which dispatch asks before any call of Atlas's own work that names the
\* item: other work at work on it holds it, and the run gives its task back ready, the call not
\* run. The user's own turns are never held.
ItemHeldFor(t) == t # U /\ \E o \in Own \ {t} : CountsAsAtWork(o, TRUE) /\ "item" \in Keys(o)

\* Another run of Atlas's own is at work on the item.
OthersAtWork(t) == \E o \in Own \ {t} : AtWork(o) /\ "item" \in Keys(o)

\* A run of Atlas's own writes the item: a later Next check (`at`, UpdateOpenItems), none in place
\* of the one it has (`at` NoCheck, "waits for news"; rewriting none keeps its first writer, so
\* it changes nothing here) or, with `at` Closes, its close (UpdateOpenItems close,
\* PublishResultCard closes_item). The email's run writes it only once it reached it.
RunWritesItem(t, at) ==
    /\ t \in Own
    /\ Running(t)
    /\ t \notin retrying
    /\ t = E => eTouched
    /\ itemOpen
    /\ writes < MaxWrites
    /\ at \in {Closes, NoCheck} \cup ((clock + 1)..(MaxTime + 1))
    /\ at = NoCheck => checkAt # NoCheck
    /\ IF ItemHeldFor(t)
       THEN /\ status' = [status EXCEPT ![t] = "ready"]
            /\ UNCHANGED <<item, writes, overlap>>
       ELSE /\ IF at = Closes
               THEN /\ itemOpen' = FALSE
                    /\ UNCHANGED <<checkAt, setBy>>
               ELSE /\ checkAt' = at
                    /\ setBy' = IF t \in Fires THEN t ELSE NoTask
                    /\ UNCHANGED itemOpen
            /\ writes' = writes + 1
            /\ overlap' = (overlap \/ (t # U /\ OthersAtWork(t)))
            /\ UNCHANGED status
    /\ UNCHANGED <<followed, chat, kind, ran, retrying, email, clock, roundStarted, dropped,
                   cutShort, restarts, jumped>>

\* `open_item_runs.touch`: the email's run reaches the item (reads it, or names it). The touch is
\* written first; when other work is at work on the item, the run gives its task back ready.
EmailRunReachesItem ==
    /\ Running(E)
    /\ ~eTouched
    /\ eTouched' = TRUE
    /\ IF ItemHeldFor(E)
       THEN status' = [status EXCEPT ![E] = "ready"]
       ELSE UNCHANGED status
    /\ UNCHANGED <<item, chat, kind, ran, retrying, eRow, judging, eSaid, eStarts, eLanded,
                   clock, roundStarted, history>>

\* A check's run waits on what carries it on: its own helpers or a command, which it starts once
\* the model answered, or a busy model's retry, its model call having failed
\* (task_progress.defer writes the `task_retries` row).
RunGoesBusy(t, on) ==
    /\ t \in Fires
    /\ Running(t)
    /\ status' = [status EXCEPT ![t] = "busy"]
    /\ IF on = "model"
       THEN retrying' = retrying \cup {t}
       ELSE /\ t \notin retrying
            /\ UNCHANGED retrying
    /\ UNCHANGED <<item, chat, kind, ran, email, clock, roundStarted, history>>

\* What it waited on came back (`tasks.wake_waiting`, or `task_progress.wake` once the retry is
\* due): ready again for pickup. A retry's row stays until the model answers it.
BusyEnds(t) ==
    /\ status[t] = "busy"
    /\ status' = [status EXCEPT ![t] = "ready"]
    /\ UNCHANGED <<item, chat, kind, ran, retrying, email, clock, roundStarted, history>>

\* The run's model call after a retry answers (loop._turns: `task_progress.reset_retry`).
ModelAnswers(t) ==
    /\ Running(t)
    /\ t \in retrying
    /\ retrying' = retrying \ {t}
    /\ UNCHANGED <<item, chat, kind, status, ran, email, clock, roundStarted, history>>

\* A check's run asks the user (a question, a draft or an approval card) and waits on them.
RunAsks(t) ==
    /\ t \in Fires
    /\ Running(t)
    /\ t \notin retrying
    /\ status' = [status EXCEPT ![t] = "waiting"]
    /\ UNCHANGED <<item, chat, kind, ran, retrying, email, clock, roundStarted, history>>

\* The user answers. Their message in a Comeback's chat carries that turn on at once
\* (task_admission.resume_with_message claims it); other work is ready again for pickup.
UserAnswers(t) ==
    /\ status[t] = "waiting"
    /\ status' = [status EXCEPT ![t] = IF IsComeback(t) THEN "running" ELSE "ready"]
    /\ UNCHANGED <<item, chat, kind, ran, retrying, email, clock, roundStarted, history>>

\* `tasks.finish`: the run ends completed or failed. A check's work moves the item's Next check in
\* the same transaction (`next_checks.completed`, `_ended_failed`). The email's Wake-up lands: a
\* card on Needs you, a Finding or a result in Today's output, or nothing.
RunEnds(t, how) ==
    /\ Running(t)
    /\ how = "failed" => t \in Fires
    /\ how = "completed" => t \notin retrying
    /\ status' = [status EXCEPT ![t] = how]
    /\ IF t \in Fires THEN Rearm(t, how = "failed") ELSE UNCHANGED <<checkAt, setBy, dropped>>
    /\ IF t = E /\ how = "completed"
       THEN eLanded' \in Landings
       ELSE UNCHANGED eLanded
    /\ UNCHANGED <<itemOpen, followed, chat, kind, ran, retrying, eTouched, eRow, judging, eSaid,
                   eStarts, clock, roundStarted, cutShort, overlap, restarts, writes, jumped>>

\* The hourly Round's StartWakeUp for the item (api.round_wake_ups.start): refused while it is
\* closed or not followed, already started this round, or its work waits on the user
\* (`round_wake_ups.work_on`); else admitted through `event_dispatch.enqueue`.
RoundStartsWakeUp ==
    /\ ~roundStarted
    /\ itemOpen /\ followed
    /\ ~\E t \in Fires : status[t] = "waiting"
    /\ roundStarted' = TRUE
    /\ status' = [status EXCEPT ![R] = "ready"]
    /\ UNCHANGED <<item, chat, kind, ran, retrying, email, clock, history>>

\* The email's arrival and the Decision model's calls read and write only the email's row, so in
\* any order among the other steps they reach the same states of everything else. The model takes
\* them before the item's first step (a partial-order reduction that keeps the run short); the
\* enqueue that admits the Wake-up still comes at any time.
NothingElseYet ==
    /\ clock = 1
    /\ item = <<TRUE, TRUE, FirstCheck, NoTask>>
    /\ chatExists = chatOpened /\ newest = NoTask /\ handBack = {}
    /\ kind = [v \in Fires |-> "none"]
    /\ \A t \in Tasks \ {E} : status[t] = "none"
    /\ ~roundStarted

\* A new email on a thread no item cites reaches Atlas (`observations.receive`: one row per
\* source, account, resource and version, so a second delivery finds the first and changes
\* nothing; it only asks the Decision model and enqueues again).
EmailArrives ==
    /\ NothingElseYet
    /\ eRow = "none"
    /\ eRow' = "pending"
    /\ UNCHANGED <<item, chat, kind, status, ran, retrying, eTouched, judging, eSaid, eStarts,
                   eLanded, clock, roundStarted, history>>

\* ambient_decision.check: a change with no decision recorded (`_decided_here`) is sent to the
\* Decision model; the call awaits, so two passes, or a pass and a second delivery, can ask at
\* once.
DecisionModelAsked ==
    /\ NothingElseYet
    /\ eRow = "pending"
    /\ eSaid = "none"
    /\ judging < 2
    /\ judging' = judging + 1
    /\ UNCHANGED <<item, chat, kind, status, ran, retrying, eTouched, eRow, eSaid, eStarts,
                   eLanded, clock, roundStarted, history>>

\* ambient_decision._decide: its answer is recorded; asleep, the change is cancelled
\* (`observations.cancel`, a fenced move that never takes an admitted change).
DecisionModelAnswers(awake) ==
    /\ NothingElseYet
    /\ judging > 0
    /\ judging' = judging - 1
    /\ eSaid' = IF awake THEN "yes" ELSE "no"
    /\ eRow' = IF ~awake /\ eRow = "pending" THEN "cancelled" ELSE eRow
    /\ UNCHANGED <<item, chat, kind, status, ran, retrying, eTouched, eStarts, eLanded, clock,
                   roundStarted, history>>

\* event_dispatch.enqueue -> events.enqueue, after the Decision model let the change through, for
\* each delivery and each pass that reads it pending: in one transaction `receive` finds the row,
\* one already admitted or cancelled returns as it is (`receipt.admitted`), else the Wake-up's
\* task is admitted ready.
WakeUpAdmitted ==
    /\ eSaid = "yes"
    /\ eStarts < 2
    /\ eRow = "pending"
    /\ eRow' = "admitted"
    /\ eStarts' = eStarts + 1
    /\ status' = [status EXCEPT ![E] = "ready"]
    /\ UNCHANGED <<item, chat, kind, ran, retrying, eTouched, judging, eSaid, eLanded, clock,
                   roundStarted, history>>

\* The user writes in the chat that opened the item (api.ws._start_run): a new turn, unless a turn
\* of the chat is running or waits on them (their message then corrects or answers it). With
\* `cut` (Ask it again, an edit) the Comeback still waiting there is let go and its check handed
\* back (`comebacks.cut_away`, `hand_back`).
UserWrites(cut) ==
    /\ chatOpened /\ chatExists
    /\ status[U] \notin Unfinished
    /\ IF ChatQuiet THEN ~cut ELSE IsComeback(newest) /\ status[newest] = "ready" /\ newest \notin ran
    /\ status' = [t \in Tasks |->
                    IF t = U THEN "ready"
                    ELSE IF cut /\ t = newest THEN "stopped"
                    ELSE status[t]]
    /\ newest' = U
    /\ IF cut /\ itemOpen /\ followed /\ checkAt = newest
       THEN /\ checkAt' = clock + 1
            /\ setBy' = NoTask
       ELSE UNCHANGED <<checkAt, setBy>>
    /\ UNCHANGED <<itemOpen, followed, chatOpened, chatExists, handBack, kind, ran, retrying,
                   email, clock, roundStarted, history>>

\* The user's Stop on a check's work pauses its item (`next_checks.stopped_by_user`, or
\* `stopped_with` for a Comeback's).
UserStops(t) ==
    /\ t \in Fires
    /\ status[t] \in Unfinished
    /\ status' = [status EXCEPT ![t] = "stopped"]
    /\ followed' = FALSE
    /\ checkAt' = NoCheck
    /\ setBy' = NoTask
    /\ UNCHANGED <<itemOpen, chat, kind, ran, retrying, email, clock, roundStarted, history>>

\* The user's Resume (`next_checks.resume`): followed again, checked now.
UserResumes ==
    /\ itemOpen /\ ~followed
    /\ followed' = TRUE
    /\ checkAt' = clock + 1
    /\ setBy' = NoTask
    /\ UNCHANGED <<itemOpen, chat, kind, status, ran, retrying, email, clock, roundStarted,
                   history>>

\* task_cleanup.forget_session, up to its first `await`: `comebacks.leaving` names every Comeback
\* row of the chat, then `delete_task` stops each of its tasks (`tasks.stop`). The chat is gone.
UserDeletesChat ==
    /\ chatOpened /\ chatExists
    /\ chatExists' = FALSE
    /\ handBack' = {c \in Fires : IsComeback(c)}
    /\ status' = [t \in Tasks |->
                    IF (t = U \/ IsComeback(t)) /\ status[t] \in Unfinished THEN "stopped"
                    ELSE status[t]]
    /\ UNCHANGED <<item, chatOpened, newest, kind, ran, retrying, email, clock, roundStarted,
                   history>>

\* forget_session's last step, after its awaits: `comebacks.hand_back` checks each item whose
\* check a Comeback there took again now, when that check still stands as it fired. After a
\* restart, the next engine does it as it starts (`comebacks.hand_back_left`, from the rows
\* `leaving` marked).
ChatDeletionHandsBack ==
    /\ handBack # {}
    /\ handBack' = {}
    /\ IF itemOpen /\ followed /\ checkAt \in handBack
       THEN /\ checkAt' = clock + 1
            /\ setBy' = NoTask
       ELSE UNCHANGED <<checkAt, setBy>>
    /\ UNCHANGED <<itemOpen, followed, chatOpened, chatExists, newest, kind, status, ran,
                   retrying, email, clock, roundStarted, history>>

\* The engine stops and starts. A run in it is gone: its task stays running with no live owner,
\* and the next engine claims it again. Decision model calls in flight are lost (the change stays
\* pending and is asked again); a chat's deletion still to hand its checks back is not: `leaving`
\* marked their rows, and the next engine hands them back.
Restart ==
    /\ restarts < MaxRestarts
    /\ restarts' = restarts + 1
    /\ status' = [t \in Tasks |-> IF status[t] = "running" THEN "orphan" ELSE status[t]]
    /\ UNCHANGED handBack
    /\ judging' = 0
    /\ UNCHANGED <<item, chatOpened, chatExists, newest, kind, ran, retrying, eTouched, eRow,
                   eSaid, eStarts, eLanded, clock, roundStarted, dropped, cutShort, overlap,
                   writes, jumped>>

Next ==
    \/ Tick
    \/ CheckComesDue
    \/ \E t \in Tasks : Pickup(t)
    \/ \E t \in Tasks, at \in {Closes, NoCheck} \cup Times : RunWritesItem(t, at)
    \/ EmailRunReachesItem
    \/ \E t \in Tasks, on \in {"model", "helpers"} : RunGoesBusy(t, on)
    \/ \E t \in Tasks : BusyEnds(t) \/ ModelAnswers(t) \/ RunAsks(t) \/ UserAnswers(t)
    \/ \E t \in Tasks, how \in {"completed", "failed"} : RunEnds(t, how)
    \/ RoundStartsWakeUp
    \/ EmailArrives
    \/ DecisionModelAsked
    \/ \E awake \in BOOLEAN : DecisionModelAnswers(awake)
    \/ WakeUpAdmitted
    \/ \E cut \in BOOLEAN : UserWrites(cut)
    \/ \E t \in Tasks : UserStops(t)
    \/ UserResumes
    \/ UserDeletesChat
    \/ ChatDeletionHandsBack
    \/ Restart

Fair ==
    /\ WF_vars(ChatDeletionHandsBack)
    /\ WF_vars(WakeUpAdmitted)

Spec == Init /\ [][Next]_vars /\ Fair

-----------------------------------------------------------------------------
(* What the user is promised.                                              *)

\* One new email starts at most one Wake-up, however often it reaches Atlas and however the
\* Decision model's calls on it interleave.
OneWakeUpPerEmail == eStarts <= 1

\* Atlas never works one Open item in two runs at once: the email's Wake-up once it reached the
\* item, the Round's, a check's Wake-up and a Comeback take turns, and none writes the item while
\* another is at work on it.
OneRunAtATime == ~overlap

\* A due Next check is never left behind: while it is due, its row is still to be written, or the
\* work it started (a Wake-up or a Comeback) is unfinished, or the chat's deletion that took it
\* is still handing it back.
NoCheckLeftBehind ==
    Due => \/ kind[checkAt] = "none"
           \/ status[checkAt] \in Unfinished
           \/ checkAt \in handBack

\* A Next check that came due is looked at: Atlas never clears one no run started for.
NoCheckDropped == ~dropped

\* A check's run that sets or clears its item's Next check carries on: it is never stopped because
\* of the check it set or cleared itself.
NeverStoppedByItsOwnCheck == ~cutShort

\* A run waiting on a busy model's retry keeps its item until the model answers it: work parked
\* behind it never starts first, even once the retry is due and the run waits ready to carry on,
\* unless that work carries on a retry too (docs/adr/2026-11-15-one-run-per-open-item.md, "A busy
\* model's retry holds until the model answers it").
RetryGoesFirst == ~jumped

\* Nothing waits in a circle: of two pieces of work each waiting to be picked up, never does each
\* hold the other (the same ADR).
NothingWaitsInACircle ==
    ~\E a, b \in Own :
        /\ a # b
        /\ status[a] \in {"ready", "orphan"} /\ status[b] \in {"ready", "orphan"}
        /\ Holds(a, b) /\ Holds(b, a)

\* A deleted chat always finishes handing back its checks so none stay stranded in `handBack`.
DeletedChatHandsBack == (handBack # {}) ~> (handBack = {})

\* An email the Decision model approved never sits in `pending` forever.
ApprovedEmailAdmitted == (eRow = "pending" /\ eSaid = "yes") ~> (eRow # "pending")

-----------------------------------------------------------------------------
(* The user's flow, drawn in flow/ (flow/Flow.cfg's ACTION_CONSTRAINT).     *)

\* A new email, the Decision model, its Wake-up landing, and the item's check coming back. It
\* leaves out the Round, the user's Stop, Resume, writing in the chat or deleting it, and a run
\* waiting on its helpers or on the user; Flow.cfg leaves out restarts.
FlowSteps ==
    /\ roundStarted' = roundStarted
    /\ followed' = followed
    /\ chatExists' = chatExists
    /\ status'[U] = status[U]
    /\ \A t \in Tasks : status'[t] \notin {"busy", "waiting"}
=============================================================================
