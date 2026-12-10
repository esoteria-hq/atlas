------------------------------- MODULE SignIns -------------------------------
(***************************************************************************)
(* Atlas blocked on the user at a sign-in (AGENTS.md, "A card", item 5).  *)
(* The run ends on an ask and its task waits: a Secure Form               *)
(* (tools/secure_form.py, store/secure_forms.py), a Connect card          *)
(* (tools/ask_to_connect.py, store/connect_cards.py) or the Screen        *)
(* (RequestTakeOver, tools/cloud_computer.py). The user's answer carries  *)
(* the work on: Submit, Dismiss and Do it on the screen                   *)
(* (api/secure_forms.py), a connect or Not now (api/connect_cards.py),    *)
(* Hand back (api/screen_control.py), or their next message in the chat   *)
(* (api/task_admission.py). A Vault login that fills with no card is a    *)
(* step of the run (RunEnds).                                             *)
(*                                                                         *)
(* The engine runs on one event loop, so code between two awaits is one   *)
(* step. Submit awaits twice (the cloud computer's private fill, then      *)
(* computer.release) and Do it on the screen once (computer.take_over);    *)
(* every other answer is one step. One task, the work that asked, is       *)
(* modelled: in a chat (inChat) or a login card's own sign-in work, which  *)
(* runs in the background. Values the user typed are one value per form   *)
(* (the password); `typed` counts how often it went into the page.         *)
(***************************************************************************)
EXTENDS Naturals, FiniteSets

CONSTANTS
    MaxAsks,        \* sign-in cards the work asks, one after another
    MaxRestarts

VARIABLES
    inChat,         \* the work is a chat's turn (else a login card's own sign-in work)
    task,           \* tasks.status: running, waiting, ready, stopped, completed
    why,            \* tasks.wait_reason: answer, sign-in, none
    asks,           \* how many sign-in cards the work asked; the latest is the one it waits on
    kindOf,         \* each ask: form (RequestUserForm), connect (Connect card), screen (RequestTakeOver)
    card,           \* each ask's row: secure_forms.state or connect_cards.state
    claimed,        \* secure_forms.submission_started_at is set
    answering,      \* api.secure_forms._ANSWERING and where its answer is: idle, filling, releasing, taking
    pausedAt,       \* the task's epoch when Do it on the screen read it (tasks.pause's fence)
    held,           \* secure_form_fills._HELD holds the form's missed value for a remap
    runDrops,       \* forms whose held value the chat's resumed run drops as it ends (_once_done)
    typed,          \* how many times the form's value went into the page
    holding,        \* screen_hand_overs.holding: the user holds the cloud computer
    epoch,          \* tasks.epoch: bumped by each claim
    userStopped,    \* ghost: the user pressed Stop on the work
    stray,          \* ghost: an answer carried on work that no longer waited on its card
    remapAfterStop, \* ghost: a held value went into the page after the user's Stop
    restarts

vars == <<inChat, task, why, asks, kindOf, card, claimed, answering, pausedAt, held, runDrops,
          typed, holding, epoch, userStopped, stray, remapAfterStop, restarts>>

Asks == 1..MaxAsks
Kinds == {"form", "connect", "screen"}
CardStates == {"none", "waiting", "filled", "declined", "on_screen", "ended", "connected",
               "not_now"}

TypeOK ==
    /\ inChat \in BOOLEAN
    /\ task \in {"running", "waiting", "ready", "stopped", "completed"}
    /\ why \in {"none", "answer", "sign-in"}
    /\ asks \in 0..MaxAsks
    /\ kindOf \in [Asks -> Kinds \cup {"none"}]
    /\ card \in [Asks -> CardStates]
    /\ claimed \in [Asks -> BOOLEAN]
    /\ answering \in [Asks -> {"idle", "filling", "releasing", "taking"}]
    /\ pausedAt \in [Asks -> Nat]
    /\ held \in [Asks -> BOOLEAN]
    /\ runDrops \subseteq Asks
    /\ typed \in [Asks -> Nat]
    /\ holding \in BOOLEAN
    /\ epoch \in Nat
    /\ userStopped \in BOOLEAN
    /\ stray \in BOOLEAN
    /\ remapAfterStop \in BOOLEAN
    /\ restarts \in 0..MaxRestarts

Init ==
    /\ inChat \in BOOLEAN
    /\ task = "running"
    /\ why = "none"
    /\ asks = 0
    /\ kindOf = [k \in Asks |-> "none"]
    /\ card = [k \in Asks |-> "none"]
    /\ claimed = [k \in Asks |-> FALSE]
    /\ answering = [k \in Asks |-> "idle"]
    /\ pausedAt = [k \in Asks |-> 0]
    /\ held = [k \in Asks |-> FALSE]
    /\ runDrops = {}
    /\ typed = [k \in Asks |-> 0]
    /\ holding = FALSE
    /\ epoch = 0
    /\ userStopped = FALSE
    /\ stray = FALSE
    /\ remapAfterStop = FALSE
    /\ restarts = 0

\* sign_in_answers.waiting_on: the task waits on the answer, isn't stopped, and its latest step is
\* card k's ask.
WaitingOn(k) == task = "waiting" /\ why = "answer" /\ asks = k

\* The run that was going ends (it asked, finished or was stopped): the chat's answer that started
\* it drops the form values it held (sign_in_answers._once_done).
RunEndsDrops ==
    /\ held' = [k \in Asks |-> IF k \in runDrops THEN FALSE ELSE held[k]]
    /\ runDrops' = {}

\* tasks.continue_task: work that waits, stopped or failed is queued again, its Stop cleared
\* (`status IN stalled`); False for work that is going or completed.
Continues == task \in {"waiting", "stopped"}

\* `done`: nothing took the answer, so the form's held value is dropped.
Done(k) ==
    /\ held' = [held EXCEPT ![k] = FALSE]
    /\ UNCHANGED <<task, why, epoch, runDrops, stray>>

\* The chat's run starts on the answer, resuming the task (resume_with_message's claim).
ResumeInChat(k) ==
    /\ task' = "running"
    /\ why' = "none"
    /\ epoch' = epoch + 1
    /\ runDrops' = runDrops \cup {k}
    /\ stray' = (stray \/ ~WaitingOn(k))
    /\ UNCHANGED held

\* sign_in_answers.carry_on with card k's answer. It first reads waiting_on again (the answer may
\* come after awaits): work that no longer waits on card k takes nothing. Then a chat whose session
\* runs nothing resumes the chat's current task (task_admission.resume_answer: work that waits on
\* anything a message takes is continued and claimed; ready work is claimed when it has a
\* checkpoint or helpers, which the model leaves open); anything else (a login card's work, or a
\* chat already running) is told the answer as its next direction and continue_task.
CarryOn(k) ==
    IF ~WaitingOn(k) THEN Done(k)
    ELSE IF inChat /\ task # "running"
    THEN IF task = "waiting"
         THEN ResumeInChat(k)
         ELSE IF task = "ready"
         THEN ResumeInChat(k) \/ Done(k)
         ELSE Done(k)
    ELSE IF Continues
         THEN /\ task' = "ready"
              /\ why' = "none"
              /\ stray' = (stray \/ ~WaitingOn(k))
              /\ UNCHANGED <<held, epoch, runDrops>>
         ELSE Done(k)

-----------------------------------------------------------------------------
(* The run.                                                                *)

\* The run hits a sign-in a saved Vault login doesn't pass and ends on an ask, its task waiting:
\* RequestUserForm (secure_forms.ask) and the Connect card (connect_cards.ask, chat only) wait on
\* the answer, RequestTakeOver on the user's Hand back (`waits_on`, `ends_run`).
RunAsks(kind) ==
    /\ task = "running"
    /\ asks < MaxAsks
    /\ kind = "connect" => inChat
    /\ LET k == asks + 1
       IN /\ asks' = k
          /\ kindOf' = [kindOf EXCEPT ![k] = kind]
          /\ card' = [card EXCEPT ![k] = IF kind = "screen" THEN "none" ELSE "waiting"]
    /\ task' = "waiting"
    /\ why' = IF kind = "screen" THEN "sign-in" ELSE "answer"
    /\ RunEndsDrops
    /\ UNCHANGED <<inChat, claimed, answering, pausedAt, typed, holding, epoch, userStopped,
                   stray, remapAfterStop, restarts>>

\* The run finishes its work: signed in with a saved Vault login (FillVaultLogin), or done.
RunEnds ==
    /\ task = "running"
    /\ task' = "completed"
    /\ RunEndsDrops
    /\ UNCHANGED <<inChat, why, asks, kindOf, card, claimed, answering, pausedAt, typed, holding,
                   epoch, userStopped, stray, remapAfterStop, restarts>>

\* RemapSecureFormFields (secure_form.secure_form_remap): a run of the form's chat or work types
\* a held value into the field's new target (secure_form_fills.remap pops it).
Remap(k) ==
    /\ task = "running"
    /\ held[k]
    /\ held' = [held EXCEPT ![k] = FALSE]
    /\ typed' = [typed EXCEPT ![k] = @ + 1]
    /\ remapAfterStop' = (remapAfterStop \/ userStopped)
    /\ UNCHANGED <<inChat, task, why, asks, kindOf, card, claimed, answering, pausedAt, runDrops,
                   holding, epoch, userStopped, stray, restarts>>

\* tasks.claim from the recovery loop (api.task_recovery): ready work runs again.
Claim ==
    /\ task = "ready"
    /\ task' = "running"
    /\ epoch' = epoch + 1
    /\ UNCHANGED <<inChat, why, asks, kindOf, card, claimed, answering, pausedAt, held, runDrops,
                   typed, holding, userStopped, stray, remapAfterStop, restarts>>

-----------------------------------------------------------------------------
(* The Secure Form (api/secure_forms.py).                                  *)

\* Submit up to the fill: `_answering` claims the form in memory, `_waiting` finds the work still
\* waiting on it, secure_forms.begin_submission claims it durably, and secure_form_fills.fill
\* sends the value to the cloud computer.
Submit(k) ==
    /\ kindOf[k] = "form"
    /\ card[k] = "waiting"
    /\ answering[k] = "idle"
    /\ WaitingOn(k)
    /\ ~claimed[k]
    /\ claimed' = [claimed EXCEPT ![k] = TRUE]
    /\ answering' = [answering EXCEPT ![k] = "filling"]
    /\ UNCHANGED <<inChat, task, why, asks, kindOf, card, pausedAt, held, runDrops, typed,
                   holding, epoch, userStopped, stray, remapAfterStop, restarts>>

\* The private fill answers. "typed": the value went in. "missed": the field wasn't found, and
\* the value is held for a remap (_hold). "lost": NoAnswer, so the page may hold it; the form stays
\* claimed and Submit raises. "refused": a CloudComputerError with nothing typed;
\* submission_refused lets the user submit again.
FillAnswers(k, outcome) ==
    /\ answering[k] = "filling"
    /\ answering' = [answering EXCEPT ![k] = IF outcome \in {"typed", "missed"} THEN "releasing"
                                             ELSE "idle"]
    /\ typed' = IF outcome \in {"typed", "lost"} THEN [typed EXCEPT ![k] = @ + 1] ELSE typed
    /\ held' = IF outcome = "missed" THEN [held EXCEPT ![k] = TRUE] ELSE held
    /\ claimed' = IF outcome = "refused" /\ card[k] = "waiting"
                  THEN [claimed EXCEPT ![k] = FALSE] ELSE claimed
    /\ UNCHANGED <<inChat, task, why, asks, kindOf, card, pausedAt, runDrops, holding, epoch,
                   userStopped, stray, remapAfterStop, restarts>>

\* After `await computer.release`: secure_forms.settle as filled, then `_carry_on`. A form that no
\* longer waits drops its held value and raises.
Released(k) ==
    /\ answering[k] = "releasing"
    /\ answering' = [answering EXCEPT ![k] = "idle"]
    /\ IF card[k] = "waiting"
       THEN /\ card' = [card EXCEPT ![k] = "filled"]
            /\ CarryOn(k)
       ELSE /\ held' = [held EXCEPT ![k] = FALSE]
            /\ UNCHANGED <<card, task, why, epoch, runDrops, stray>>
    /\ UNCHANGED <<inChat, asks, kindOf, claimed, pausedAt, typed, holding, userStopped,
                   remapAfterStop, restarts>>

\* Dismiss: `_waiting`, settle as declined and `_carry_on`, with no await between.
Dismiss(k) ==
    /\ kindOf[k] = "form"
    /\ card[k] = "waiting"
    /\ answering[k] = "idle"
    /\ WaitingOn(k)
    /\ card' = [card EXCEPT ![k] = "declined"]
    /\ CarryOn(k)
    /\ UNCHANGED <<inChat, asks, kindOf, claimed, answering, pausedAt, typed, holding,
                   userStopped, remapAfterStop, restarts>>

\* Submit, Dismiss or Do it on the screen on a form whose work no longer waits on it: `_waiting`
\* settles it as ended and refuses.
TooLate(k) ==
    /\ kindOf[k] = "form"
    /\ card[k] = "waiting"
    /\ answering[k] = "idle"
    /\ ~WaitingOn(k)
    /\ card' = [card EXCEPT ![k] = "ended"]
    /\ UNCHANGED <<inChat, task, why, asks, kindOf, claimed, answering, pausedAt, held, runDrops,
                   typed, holding, epoch, userStopped, stray, remapAfterStop, restarts>>

\* Do it on the screen up to `await computer.take_over`: `_answering` and `_waiting`.
OnScreen(k) ==
    /\ kindOf[k] = "form"
    /\ card[k] = "waiting"
    /\ answering[k] = "idle"
    /\ WaitingOn(k)
    /\ answering' = [answering EXCEPT ![k] = "taking"]
    /\ pausedAt' = [pausedAt EXCEPT ![k] = epoch]
    /\ UNCHANGED <<inChat, task, why, asks, kindOf, card, claimed, held, runDrops, typed,
                   holding, epoch, userStopped, stray, remapAfterStop, restarts>>

\* After the take over: screen_hand_overs.taken, settle as on_screen, and tasks.pause to the
\* sign-in wait, fenced on the same execution (owner and epoch).
TakenOver(k) ==
    /\ answering[k] = "taking"
    /\ answering' = [answering EXCEPT ![k] = "idle"]
    /\ holding' = TRUE
    /\ IF card[k] = "waiting"
       THEN /\ card' = [card EXCEPT ![k] = "on_screen"]
            /\ why' = IF epoch = pausedAt[k] THEN "sign-in" ELSE why
       ELSE UNCHANGED <<card, why>>
    /\ UNCHANGED <<inChat, task, asks, kindOf, claimed, pausedAt, held, runDrops, typed, epoch,
                   userStopped, stray, remapAfterStop, restarts>>

\* The REMAP_WINDOW timer drops a held value.
WindowPasses(k) ==
    /\ held[k]
    /\ held' = [held EXCEPT ![k] = FALSE]
    /\ UNCHANGED <<inChat, task, why, asks, kindOf, card, claimed, answering, pausedAt, runDrops,
                   typed, holding, epoch, userStopped, stray, remapAfterStop, restarts>>

\* The upkeep pass (secure_form_fills.drop_ended): values held for work that ended are dropped.
Upkeep ==
    /\ task \in {"stopped", "completed"}
    /\ \E k \in Asks : held[k]
    /\ held' = [k \in Asks |-> FALSE]
    /\ UNCHANGED <<inChat, task, why, asks, kindOf, card, claimed, answering, pausedAt, runDrops,
                   typed, holding, epoch, userStopped, stray, remapAfterStop, restarts>>

-----------------------------------------------------------------------------
(* The Screen (api/screen_control.py) and the Connect card.                *)

\* Take over on RequestTakeOver's ask: computer.take_over, then screen_hand_overs.taken; a Take over
\* whose answer was lost (NoAnswer) takes this step too once the service, asked a few times a
\* second apart (`user_holds`), says the user holds the browser.
TakeOver ==
    /\ ~holding
    /\ task = "waiting"
    /\ why = "sign-in"
    /\ kindOf[asks] = "screen"
    /\ holding' = TRUE
    /\ UNCHANGED <<inChat, task, why, asks, kindOf, card, claimed, answering, pausedAt, held,
                   runDrops, typed, epoch, userStopped, stray, remapAfterStop, restarts>>

\* Hand back: the hand-over ends (handed_back), and work waiting on the sign-in, not stopped, is
\* continued (continue_task). The engine takes it whenever it comes: from the user holding the
\* Screen, after `await computer.hand_back` (`_user_holds`), or on a step they never took the
\* Screen for (a Skip on RequestTakeOver's card), in one step with no call to the cloud computer.
\* What it reads before that await only words what Atlas is told, so the step after it stands for
\* both; a Hand back that finds the user not holding and nothing waiting changes nothing. On
\* Atlas's Chrome the engine takes it itself once the user closed the shown window
\* (`hand_back_closed_windows`): `await computer.closed_by_the_user` answers only when the service
\* says Atlas holds the task and no Take over or Hand back of that chat's was under way as the
\* engine asked or began since, so a look from before the user took it again ends nothing; after
\* it the engine finds the hand-over still holding, then ends it the same way (`_handed_back`),
\* with no await between, so this step stands for that too.
HandBack ==
    /\ holding \/ (task = "waiting" /\ why = "sign-in")
    /\ holding' = FALSE
    /\ IF task = "waiting" /\ why = "sign-in"
       THEN /\ task' = "ready"
            /\ why' = "none"
       ELSE UNCHANGED <<task, why>>
    /\ UNCHANGED <<inChat, asks, kindOf, card, claimed, answering, pausedAt, held, runDrops, typed,
                   epoch, userStopped, stray, remapAfterStop, restarts>>

\* A connect (connect_cards.carry_on_connected) or Not now (connect_cards.not_now) settles the
\* card once, then `reply`: when connect_cards.current_request still finds the work on it (its
\* task current, not stopped, unfinished, its latest ask this card), a running chat hears it as a
\* correction and a waiting one is resumed (`_resume`: continue_task and claim).
ConnectCurrent(k) == task \in {"waiting", "ready", "running"} /\ asks = k

ConnectAnswered(k, how) ==
    /\ kindOf[k] = "connect"
    /\ card[k] = "waiting"
    /\ card' = [card EXCEPT ![k] = how]
    /\ IF ConnectCurrent(k) /\ task = "waiting" /\ why = "answer"
       THEN /\ task' = "running"
            /\ why' = "none"
            /\ epoch' = epoch + 1
            /\ stray' = (stray \/ ~WaitingOn(k))
       ELSE UNCHANGED <<task, why, epoch, stray>>
    /\ UNCHANGED <<inChat, asks, kindOf, claimed, answering, pausedAt, held, runDrops, typed,
                   holding, userStopped, remapAfterStop, restarts>>

-----------------------------------------------------------------------------
(* The user's other moves, and the engine.                                 *)

\* The user writes in the chat while nothing runs there (ws._start_run, take_in_message): each
\* waiting form whose answer isn't under way ends (secure_forms.end_waiting), and the work that
\* waits is continued and claimed (resume_with_message). Stopped or finished work leaves the
\* message to new work this model doesn't follow.
UserWrites ==
    /\ inChat
    /\ task # "running"
    /\ card' = [k \in Asks |-> IF kindOf[k] = "form" /\ card[k] = "waiting"
                                  /\ answering[k] = "idle"
                               THEN "ended" ELSE card[k]]
    /\ IF task \in {"waiting", "ready"}
       THEN /\ task' = "running"
            /\ why' = "none"
            /\ epoch' = epoch + 1
       ELSE UNCHANGED <<task, why, epoch>>
    /\ UNCHANGED <<inChat, asks, kindOf, claimed, answering, pausedAt, held, runDrops, typed,
                   holding, userStopped, stray, remapAfterStop, restarts>>

\* Stop (tasks.stop): the work and its run stop, and each waiting form not being answered ends
\* (secure_forms.end_waiting).
Stop ==
    /\ task \in {"running", "waiting", "ready"}
    /\ task' = "stopped"
    /\ why' = "none"
    /\ userStopped' = TRUE
    /\ card' = [k \in Asks |-> IF kindOf[k] = "form" /\ card[k] = "waiting"
                                  /\ answering[k] = "idle"
                               THEN "ended" ELSE card[k]]
    /\ IF task = "running" THEN RunEndsDrops ELSE UNCHANGED <<held, runDrops>>
    /\ UNCHANGED <<inChat, asks, kindOf, claimed, answering, pausedAt, typed, holding,
                   epoch, stray, remapAfterStop, restarts>>

\* The engine restarts. `_ANSWERING` and `_HELD` live in its memory, so an answer under way is
\* cut off and every held value is gone; submission_started_at and the hand-over are kept in the
\* profile. Work that was running is claimed again by the recovery loop.
Restart ==
    /\ restarts < MaxRestarts
    /\ restarts' = restarts + 1
    /\ answering' = [k \in Asks |-> "idle"]
    /\ held' = [k \in Asks |-> FALSE]
    /\ runDrops' = {}
    /\ epoch' = IF task = "running" THEN epoch + 1 ELSE epoch
    /\ UNCHANGED <<inChat, task, why, asks, kindOf, card, claimed, pausedAt, typed, holding,
                   userStopped, stray, remapAfterStop>>

Next ==
    \/ \E kind \in Kinds : RunAsks(kind)
    \/ RunEnds
    \/ \E k \in Asks : Remap(k)
    \/ Claim
    \/ \E k \in Asks : Submit(k)
    \/ \E k \in Asks, outcome \in {"typed", "missed", "lost", "refused"} : FillAnswers(k, outcome)
    \/ \E k \in Asks : Released(k) \/ Dismiss(k) \/ TooLate(k) \/ OnScreen(k) \/ TakenOver(k)
    \/ \E k \in Asks : WindowPasses(k)
    \/ Upkeep
    \/ TakeOver
    \/ HandBack
    \/ \E k \in Asks, how \in {"connected", "not_now"} : ConnectAnswered(k, how)
    \/ UserWrites
    \/ Stop
    \/ Restart

AnswerStep(k) ==
    \/ \E outcome \in {"typed", "missed", "lost", "refused"} : FillAnswers(k, outcome)
    \/ Released(k)
    \/ TakenOver(k)

Fair ==
    /\ \A k \in Asks : WF_vars(AnswerStep(k))
    /\ WF_vars(Upkeep)
    /\ WF_vars(Claim)

Spec == Init /\ [][Next]_vars /\ Fair

\* Liveness: every in-flight form answer finishes, held values for ended work are eventually
\* dropped, and ready work is eventually claimed.
AnswerInFlightFinishes == \A k \in Asks : (answering[k] # "idle") ~> (answering[k] = "idle")

HeldValueDroppedAfterEnd ==
    \A k \in Asks : (task \in {"stopped", "completed"} /\ held[k]) ~> ~held[k]

ReadyWorkClaimed == (task = "ready") ~> (task # "ready")

-----------------------------------------------------------------------------
(* What the user is promised.                                              *)

\* Once the user stops the work, no answer, connect or Hand back carries it on: it stays stopped
\* until their own Continue (which this model leaves out).
StopStaysStopped == userStopped => task = "stopped"

\* The user's answer on a sign-in card carries the work on only while the work still waits on
\* that card: never after a Stop, never as the answer to a later card, and never into a wait on
\* the user's Hand back while they hold the Screen.
AnswersOnlyItsCard == ~stray

\* A value the user typed into a Secure Form goes into the page at most once, a restart or a
\* second Submit included, and never after the user stopped the work.
ValueGoesInOnce ==
    /\ \A k \in Asks : typed[k] <= 1
    /\ ~remapAfterStop

=============================================================================
