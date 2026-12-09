------------------------------ MODULE ChatCards ------------------------------
(***************************************************************************)
(* One chat card's life, as the ADR                                        *)
(* docs/adr/2026-10-30-chat-cards-follow-one-card-workflow.md        *)
(* says: a draft (an email, a checked send) or a held action               *)
(* (Allow once, Always allow, Deny) waits in its chat; the user's yes      *)
(* (desk.decide, or a typed "send it", desk.typed_yes) moves it to         *)
(* `sending` (approvals.approve, cards.start_sending, fenced on            *)
(* `pending`); ApprovalDesk._execute carries it out and records how it     *)
(* ended (card_endings.finish, cards.finish, fenced on `sending`), and wakes   *)
(* Atlas in the chat (GroupPresses.settled, chat_wakes.wake). A send that  *)
(* ended unknown is looked for (_look_again, checked_sends) before the     *)
(* user is asked; a failed one is tried again (ApprovalDesk._try_again,    *)
(* failed_cards.try_again), an email looking first for its last try        *)
(* (checked_sends.before_trying). A restart settles a card left sending as *)
(* unknown (approvals.settle_interrupted) and looks for it at start        *)
(* (ApprovalDesk.carry_on, _recover_send).                                 *)
(*                                                                         *)
(* The engine runs on one event loop: each action is what the code does   *)
(* between two awaits. The card's row moves by fenced UPDATEs, each one    *)
(* step. What the model hears of the card is approvals.reported_at, set    *)
(* when a turn takes the card's outcome (approvals.take_outcomes, before   *)
(* each model call and as a turn begins) or a wake tells it (_admit).      *)
(* A card group's press is formal/card_group_press; here the card is      *)
(* decided alone.                                                          *)
(***************************************************************************)
EXTENDS Naturals

CONSTANTS
    Kinds,          \* "email" (a draft: email.send, a checked send) and "held" (tool.action)
    MaxYes,         \* the user's yeses: Send, a typed "send it", Try again
    MaxWrites,      \* the user's messages in the chat
    MaxRestarts,
    MaxForgets      \* 1: the user may Forget everything; 0: not

VARIABLES
    kind,       \* which card this is
    status,     \* approvals.status, or "gone" once Forget everything deleted the row
    byUser,     \* a dismissal was the user's (decided_by), not Atlas setting it aside
    edited,     \* the user edited the waiting draft
    yeses,      \* how many yeses the user gave (each started a carrying out)
    tried,      \* checked_tries has a try of this email (before_trying recorded one)
    asked,      \* the user is asked "Did this go through?" (checked_tries.ask_user)
    starting,   \* _execute tasks spawned, before their try (before_trying)
    calling,    \* _execute tasks awaiting the provider
    looking,    \* _execute tasks awaiting _look_again after an unknown ending
    recovering, \* start-up looks (carry_on, _recover_send)
    inAir,      \* tries whose request may still land at the provider
    went,       \* times the action reached people (or took effect)
    turn,       \* the chat's current turn: "going" (ready or running) or "idle"
    callDue,    \* the user's correction is queued, so the going turn calls the model again
    reported,   \* approvals.reported_at is set: take_outcomes skips the card
    tells,      \* times Atlas was told the card's latest outcome (a wake, or take_outcomes)
    known,      \* Atlas knows the card's latest outcome (told, or the user's answer named it)
    writes,
    restarts,
    chatGone    \* Forget everything deleted the chat and its card

vars == <<kind, status, byUser, edited, yeses, tried, asked, starting, calling, looking,
          recovering, inAir, went, turn, callDue, reported, tells, known, writes, restarts,
          chatGone>>

Statuses == {"pending", "sending", "sent", "failed", "unknown", "dismissed", "gone"}

\* APPROVALS.group("settled"): what take_outcomes tells the model.
Settled == {"dismissed", "sent", "failed", "unknown"}

\* chat_wakes._wakes: a draft's send that went or failed; a held action decided by the user.
Waking(s, by) ==
    IF kind = "email" THEN s \in {"sent", "failed"}
    ELSE s \in {"sent", "failed"} \/ (s = "dismissed" /\ by)

TypeOK ==
    /\ kind \in Kinds
    /\ status \in Statuses
    /\ byUser \in BOOLEAN
    /\ edited \in BOOLEAN
    /\ yeses \in 0..MaxYes
    /\ tried \in BOOLEAN
    /\ asked \in BOOLEAN
    /\ starting \in Nat /\ calling \in Nat /\ looking \in Nat /\ recovering \in Nat
    /\ inAir \in Nat /\ went \in Nat
    /\ turn \in {"going", "idle"}
    /\ callDue \in BOOLEAN
    /\ reported \in BOOLEAN
    /\ tells \in Nat
    /\ known \in BOOLEAN
    /\ writes \in 0..MaxWrites
    /\ restarts \in 0..MaxRestarts
    /\ chatGone \in BOOLEAN

\* The card is raised while the turn that drafted it is still going.
Init ==
    /\ kind \in Kinds
    /\ status = "pending"
    /\ byUser = FALSE
    /\ edited = FALSE
    /\ yeses = 0
    /\ tried = FALSE
    /\ asked = FALSE
    /\ starting = 0 /\ calling = 0 /\ looking = 0 /\ recovering = 0
    /\ inAir = 0 /\ went = 0
    /\ turn = "going"
    /\ callDue = FALSE
    /\ reported = FALSE
    /\ tells = 0
    /\ known = FALSE
    /\ writes = 0
    /\ restarts = 0
    /\ chatGone = FALSE

-----------------------------------------------------------------------------
(* Helpers: a settle and the wake that follows it in the same step.        *)

\* chat_wakes.wake on a card whose outcome is `s`: a waking outcome Atlas hasn't heard
\* (approvals.unheard), in a chat whose turn isn't going, starts a turn of Atlas's own (_admit:
\* approvals.heard, then own_turn); a going turn is left to hear it as news (it returns).
Unheard(s, by) == ~chatGone /\ Waking(s, by) /\ s \in Settled /\ ~reported

WakeOn(s, by) ==
    IF Unheard(s, by) /\ turn = "idle"
    THEN /\ turn' = "going"
         /\ reported' = TRUE
         /\ tells' = tells + 1
         /\ known' = TRUE
    ELSE UNCHANGED <<turn, reported, tells, known>>

\* The card moves to the settled status `s`: a new outcome, told to nobody yet, with
\* reported_at clear (every move into a settled status leaves it NULL: settle_unknown clears it,
\* the others move from a status that had it NULL). `wakes`: the code calls _wake on it in the
\* same step.
NewOutcome(s, by, wakes) ==
    /\ status' = s
    /\ byUser' = by
    /\ IF wakes /\ ~chatGone /\ Waking(s, by) /\ turn = "idle"
       THEN /\ turn' = "going"
            /\ reported' = TRUE
            /\ tells' = 1
            /\ known' = TRUE
       ELSE /\ tells' = 0
            /\ known' = FALSE
            /\ reported' = FALSE
            /\ UNCHANGED turn

\* cards.finish(r), fenced on `sending`, then _execute's _wake_then_publish(done) unless done is
\* unknown; done is the card as it stands when the fence lost.
Finish(r) ==
    IF status = "sending"
    THEN NewOutcome(r, FALSE, r # "unknown")
    ELSE /\ WakeOn(status, byUser)
         /\ UNCHANGED <<status, byUser>>

\* cards.settle_unknown(s), fenced on `unknown`; `wakes`: _looked(looked)'s wake after it.
SettleUnknown(s, wakes) ==
    IF status = "unknown"
    THEN NewOutcome(s, FALSE, wakes)
    ELSE /\ IF wakes THEN WakeOn(status, byUser) ELSE UNCHANGED <<turn, reported, tells, known>>
         /\ UNCHANGED <<status, byUser>>

\* take_outcomes: a settled card the model hasn't heard is told and marked heard.
TakeOutcomes ==
    IF status \in Settled /\ ~reported
    THEN /\ reported' = TRUE
         /\ tells' = tells + 1
         /\ known' = TRUE
    ELSE UNCHANGED <<reported, tells, known>>

-----------------------------------------------------------------------------
(* The user's decisions.                                                   *)

\* approvals.approve: waiting_card, then cards.start_sending fenced on `pending`; _execute is
\* spawned (loop.call_soon(self._in_background, self._execute, card)).
Approve ==
    /\ status = "pending"
    /\ yeses < MaxYes
    /\ status' = "sending"
    /\ yeses' = yeses + 1
    /\ starting' = starting + 1
    /\ UNCHANGED <<kind, byUser, edited, tried, asked, calling, looking, recovering, inAir,
                   went, turn, callDue, reported, tells, known, writes, restarts, chatGone>>

\* ApprovalDesk.decide: Send, Allow once or Always allow, by a click.
UserSends == ~chatGone /\ Approve

\* ApprovalDesk.typed_yes: the user's typed "send it" on a draft, read by the turn going.
UserTypesSendIt == ~chatGone /\ kind = "email" /\ turn = "going" /\ Approve

\* ApprovalDesk.dismiss with `by`: Discard or Deny. It calls _wake_then_publish(card): a held
\* action's Deny wakes Atlas, a draft's dismissal doesn't (_wakes).
UserDenies ==
    /\ ~chatGone
    /\ status = "pending"
    /\ NewOutcome("dismissed", TRUE, TRUE)
    /\ UNCHANGED <<kind, edited, yeses, tried, asked, starting, calling, looking, recovering,
                   inAir, went, callDue, writes, restarts, chatGone>>

\* The waiting draft changed in place (approval_editing, cards.revise, fenced on `pending`).
UserEdits ==
    /\ ~chatGone
    /\ status = "pending"
    /\ ~edited
    /\ edited' = TRUE
    /\ UNCHANGED <<kind, status, byUser, yeses, tried, asked, starting, calling, looking,
                   recovering, inAir, went, turn, callDue, reported, tells, known, writes,
                   restarts, chatGone>>

\* ApprovalDesk.dismiss with `by` None: an expiry (chat_approvals.expire), Stop
\* (withdraw_task), a newer draft replacing it. No wake.
AtlasSetsItAside ==
    /\ ~chatGone
    /\ status = "pending"
    /\ NewOutcome("dismissed", FALSE, FALSE)
    /\ UNCHANGED <<kind, edited, yeses, tried, asked, starting, calling, looking, recovering,
                   inAir, went, callDue, writes, restarts, chatGone>>

\* ApprovalDesk.bring_back (cards.undismiss, fenced on `dismissed`): it waits again, its next
\* outcome told afresh.
BringBack ==
    /\ ~chatGone
    /\ status = "dismissed"
    /\ status' = "pending"
    /\ byUser' = FALSE
    /\ reported' = FALSE
    /\ UNCHANGED <<kind, edited, yeses, tried, asked, starting, calling, looking, recovering,
                   inAir, went, turn, callDue, tells, known, writes, restarts, chatGone>>

\* ApprovalDesk._try_again: failed_cards.try_again, fenced on `failed` and shown, clears
\* reported_at; _execute is spawned again.
TryAgain ==
    /\ ~chatGone
    /\ status = "failed"
    /\ yeses < MaxYes
    /\ status' = "sending"
    /\ reported' = FALSE
    /\ yeses' = yeses + 1
    /\ starting' = starting + 1
    /\ UNCHANGED <<kind, byUser, edited, tried, asked, calling, looking, recovering, inAir,
                   went, turn, callDue, tells, known, writes, restarts, chatGone>>

\* "Did this go through?" answered (action_reviews.resolve, fenced on `unknown`), then
\* chat_wakes.after_did_it_go: the answer starts a turn, which takes the card if unheard. The
\* user answers truly, once a request a restart cut off has landed or never will.
UserAnswers ==
    /\ ~chatGone
    /\ status = "unknown"
    /\ asked
    /\ inAir = 0
    /\ status' = IF went > 0 THEN "sent" ELSE "failed"
    /\ byUser' = FALSE
    /\ known' = TRUE
    /\ turn' = "going"
    /\ IF ~reported
       THEN reported' = TRUE /\ tells' = 1
       ELSE reported' = TRUE /\ tells' = 0
    /\ UNCHANGED <<kind, edited, yeses, tried, asked, starting, calling, looking, recovering,
                   inAir, went, callDue, writes, restarts, chatGone>>

-----------------------------------------------------------------------------
(* Carrying it out: ApprovalDesk._execute and what it awaits.              *)

\* checked_sends.before_trying on an email tried before: it waits until the last try can no
\* longer land, looks, finds it there and ends it sent (cards.finish): nothing goes again.
LooksFirst ==
    /\ starting > 0
    /\ status # "gone"
    /\ kind = "email" /\ tried
    /\ inAir = 0
    /\ went > 0
    /\ starting' = starting - 1
    /\ Finish("sent")
    /\ UNCHANGED <<kind, edited, yeses, tried, asked, calling, looking, recovering, inAir,
                   went, callDue, writes, restarts, chatGone>>

\* The try goes (carrying.route): an email tried before only once a look found nothing
\* (checked_tries.tried records the try).
Tries ==
    /\ starting > 0
    /\ status # "gone"
    /\ (kind = "email" /\ tried) => (inAir = 0 /\ went = 0)
    /\ starting' = starting - 1
    /\ calling' = calling + 1
    /\ tried' = (tried \/ kind = "email")
    /\ asked' = FALSE
    /\ UNCHANGED <<kind, status, byUser, edited, yeses, looking, recovering, inAir, went,
                   turn, callDue, reported, tells, known, writes, restarts, chatGone>>

\* Forget everything took the card's task: action_reviews.check refuses it before any request.
NothingToTry ==
    /\ starting > 0
    /\ status = "gone"
    /\ starting' = starting - 1
    /\ UNCHANGED <<kind, status, byUser, edited, yeses, tried, asked, calling, looking,
                   recovering, inAir, went, turn, callDue, reported, tells, known, writes,
                   restarts, chatGone>>

\* What the provider's answer can be, and what really happened: <<answer, landed, in air>>.
\* An email's failed or unknown try may still land (LANDS_WITHIN); a held action's failed one
\* went nowhere. "returned": failed, nothing gone, its connection needs reconnecting.
Answers ==
    IF kind = "email"
    THEN {<<"sent", 1, 0>>, <<"failed", 0, 0>>, <<"failed", 0, 1>>, <<"unknown", 0, 0>>,
          <<"unknown", 0, 1>>, <<"unknown", 1, 0>>, <<"returned", 0, 0>>}
    ELSE {<<"sent", 1, 0>>, <<"failed", 0, 0>>, <<"unknown", 0, 0>>, <<"unknown", 1, 0>>,
          <<"returned", 0, 0>>}

\* The provider answers. card_endings.finish records it (returned_cards.turn_back, then
\* cards.wait_again: waiting for the user again); _execute wakes on any ending but unknown, and
\* looks for an unknown email (_look_again); a held action left unknown asks the user.
Answer(a) ==
    /\ calling' = calling - 1
    /\ went' = went + a[2]
    /\ inAir' = inAir + a[3]
    /\ IF a[1] = "returned"
       THEN IF status = "sending"
            THEN /\ status' = "pending"
                 /\ reported' = FALSE
                 /\ UNCHANGED <<byUser, turn, tells, known>>
            ELSE /\ WakeOn(status, byUser)
                 /\ UNCHANGED <<status, byUser>>
       ELSE Finish(a[1])
    /\ looking' = IF a[1] = "unknown" /\ status = "sending" /\ kind = "email"
                  THEN looking + 1 ELSE looking
    /\ asked' = IF a[1] = "unknown" /\ status = "sending" /\ kind = "held" THEN TRUE ELSE asked
    /\ UNCHANGED <<kind, edited, yeses, tried, starting, recovering, callDue, writes,
                   restarts, chatGone>>

ProviderAnswers == calling > 0 /\ \E a \in Answers : Answer(a)

\* A look for an unknown send (checked_sends.settle_by_looking): there, it is sent; not there
\* once the try can no longer land, it failed; the provider can't say, the user is asked.
Looked(wakes) ==
    \/ /\ went > 0
       /\ SettleUnknown("sent", wakes)
       /\ UNCHANGED asked
    \/ /\ went = 0 /\ inAir = 0
       /\ SettleUnknown("failed", wakes)
       /\ UNCHANGED asked
    \/ /\ status = "unknown"
       /\ asked' = TRUE
       /\ UNCHANGED <<status, byUser, turn, reported, tells, known>>

\* _execute's _look_again, then _looked(looked), which wakes.
LooksForIt ==
    /\ looking > 0
    /\ looking' = looking - 1
    /\ Looked(TRUE)
    /\ UNCHANGED <<kind, edited, yeses, tried, starting, calling, recovering, inAir, went,
                   callDue, writes, restarts, chatGone>>

\* At start: ApprovalDesk.carry_on's _recover_send, which looks, then _looked(looked) publishes
\* and wakes, as after _execute's own look.
RecoversIt ==
    /\ recovering > 0
    /\ recovering' = recovering - 1
    /\ Looked(TRUE)
    /\ UNCHANGED <<kind, edited, yeses, tried, starting, calling, looking, inAir, went,
                   callDue, writes, restarts, chatGone>>

\* A try in the air lands at the provider, or can no longer land.
Lands ==
    /\ inAir > 0
    /\ inAir' = inAir - 1
    /\ went' = went + 1
    /\ UNCHANGED <<kind, status, byUser, edited, yeses, tried, asked, starting, calling,
                   looking, recovering, turn, callDue, reported, tells, known, writes,
                   restarts, chatGone>>

NeverLands ==
    /\ inAir > 0
    /\ inAir' = inAir - 1
    /\ UNCHANGED <<kind, status, byUser, edited, yeses, tried, asked, starting, calling,
                   looking, recovering, went, turn, callDue, reported, tells, known, writes,
                   restarts, chatGone>>

-----------------------------------------------------------------------------
(* The chat's turns.                                                       *)

\* task_admission.take_in_message: chat_approvals.cancel_waiting dismisses a waiting held
\* action (by None, no wake), then the message starts a turn that takes the outcomes the model
\* hasn't heard; written while a turn goes, it is a correction that turn reads on its next call.
UserWrites ==
    /\ ~chatGone
    /\ writes < MaxWrites
    /\ writes' = writes + 1
    /\ IF kind = "held" /\ status = "pending"
       THEN /\ status' = "dismissed"
            /\ byUser' = FALSE
            /\ IF turn = "idle"
               THEN /\ turn' = "going" /\ callDue' = FALSE
                    /\ reported' = TRUE /\ tells' = 1 /\ known' = TRUE
               ELSE /\ callDue' = TRUE
                    /\ tells' = 0 /\ known' = FALSE
                    /\ UNCHANGED <<turn, reported>>
       ELSE /\ UNCHANGED <<status, byUser>>
            /\ IF turn = "idle"
               THEN /\ turn' = "going" /\ callDue' = FALSE
                    /\ TakeOutcomes
               ELSE /\ callDue' = TRUE
                    /\ UNCHANGED <<turn, reported, tells, known>>
    /\ UNCHANGED <<kind, edited, yeses, tried, asked, starting, calling, looking, recovering,
                   inAir, went, restarts, chatGone>>

\* conversation_notes.write before a model call: the outcomes the model hasn't heard, as news.
TurnCalls ==
    /\ turn = "going"
    /\ TakeOutcomes
    /\ callDue' = FALSE
    /\ UNCHANGED <<kind, status, byUser, edited, yeses, tried, asked, starting, calling,
                   looking, recovering, inAir, went, turn, writes, restarts, chatGone>>

\* loop._turns ends the run on a reply with no calls (task_endings.finished), and in the same
\* step Agent's turn_ended (ApprovalDesk.turn_ended): a waking outcome the turn never heard wakes
\* the chat, a turn of Atlas's own.
TurnEnds ==
    /\ turn = "going"
    /\ ~callDue
    /\ IF Unheard(status, byUser)
       THEN /\ reported' = TRUE
            /\ tells' = tells + 1
            /\ known' = TRUE
            /\ UNCHANGED turn
       ELSE /\ turn' = "idle"
            /\ UNCHANGED <<reported, tells, known>>
    /\ UNCHANGED <<kind, status, byUser, edited, yeses, tried, asked, starting, calling,
                   looking, recovering, inAir, went, callDue, writes, restarts, chatGone>>

-----------------------------------------------------------------------------
(* Restart and Forget everything.                                          *)

\* The engine stops (OneOffTasks.aclose cancels every _execute; a request cut off may still
\* land) and starts: approvals.settle_interrupted makes a card left sending unknown, and
\* ApprovalDesk.carry_on looks for a checked send left unknown (checked_tries.unknown); any
\* other unknown card asks the user. A turn going is picked up again.
Restart ==
    /\ restarts < MaxRestarts
    /\ restarts' = restarts + 1
    /\ starting' = 0 /\ calling' = 0 /\ looking' = 0
    /\ inAir' = inAir + calling
    /\ LET s == IF status = "sending" THEN "unknown" ELSE status
           lookable == s = "unknown" /\ kind = "email" /\ tried
       IN /\ status' = s
          /\ recovering' = IF lookable THEN 1 ELSE 0
          /\ asked' = IF s = "unknown" /\ ~lookable THEN TRUE ELSE asked
    /\ IF status = "sending"
       THEN tells' = 0 /\ known' = FALSE
       ELSE UNCHANGED <<tells, known>>
    /\ UNCHANGED <<kind, byUser, edited, yeses, tried, went, turn, callDue, reported, writes,
                   chatGone>>

\* Forget everything deletes the chat and its cards; a carrying out under way finds no row.
ForgetEverything ==
    /\ MaxForgets > 0
    /\ ~chatGone
    /\ chatGone' = TRUE
    /\ status' = "gone"
    /\ turn' = "idle"
    /\ callDue' = FALSE
    /\ UNCHANGED <<kind, byUser, edited, yeses, tried, asked, starting, calling, looking,
                   recovering, inAir, went, reported, tells, known, writes, restarts>>

Next ==
    \/ UserSends
    \/ UserTypesSendIt
    \/ UserDenies
    \/ UserEdits
    \/ AtlasSetsItAside
    \/ BringBack
    \/ TryAgain
    \/ UserAnswers
    \/ LooksFirst
    \/ Tries
    \/ NothingToTry
    \/ ProviderAnswers
    \/ LooksForIt
    \/ RecoversIt
    \/ Lands
    \/ NeverLands
    \/ UserWrites
    \/ TurnCalls
    \/ TurnEnds
    \/ Restart
    \/ ForgetEverything

Fair ==
    /\ WF_vars(Lands \/ NeverLands)
    /\ WF_vars(LooksFirst \/ Tries \/ NothingToTry)
    /\ WF_vars(ProviderAnswers)
    /\ WF_vars(LooksForIt)
    /\ WF_vars(RecoversIt)
    /\ WF_vars(TurnCalls \/ TurnEnds)

Spec == Init /\ [][Next]_vars /\ Fair

-----------------------------------------------------------------------------
(* What the user is promised.                                              *)

\* The email or the held action reaches people at most once: a double click, a typed "send it"
\* racing a click, a Try again after a send that may have gone, or a restart never repeats it.
SentAtMostOnce == went <= 1

\* Nothing goes without the user's yes, and nothing goes from a card that reads waiting or set
\* aside (Deny, Discard, the user's next message, an expiry): none of its tries is under way or
\* may still land.
NothingGoesWithoutYes ==
    /\ went > 0 => yeses > 0
    /\ status \in {"pending", "dismissed"} =>
          /\ went = 0
          /\ inAir = 0
          /\ starting = 0
          /\ calling = 0

\* Atlas is told each outcome of the card at most once: one wake, or one line of news.
ToldOnce == tells <= 1

\* Once nothing is under way in the chat (no turn going, no carrying out or look), Atlas knows
\* every outcome that wakes it: a draft's send that went or failed, a held action the user
\* decided. A turn going hears it before its next model call; otherwise a wake tells it.
WokenWithItsOutcome ==
    (/\ turn = "idle"
     /\ starting + calling + looking + recovering = 0
     /\ ~chatGone
     /\ Waking(status, byUser))
    => known

\* A card that enters `sending` always finishes sending (settling, turning back, or being forgotten).
SendingCardSettles == (status = "sending") ~> (status # "sending")

\* Every waking outcome in a live chat is eventually reported to Atlas (unless forgotten or superseded).
WakingOutcomeEventuallyHeard ==
    (~chatGone /\ Waking(status, byUser) /\ ~reported)
    ~> (reported \/ chatGone \/ ~Waking(status, byUser))
=============================================================================
