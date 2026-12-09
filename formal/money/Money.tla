-------------------------------- MODULE Money --------------------------------
(***************************************************************************)
(* A purchase card (`finance.buy`) from the moment Atlas proposes it until *)
(* it ends, and every payment at its checkout. The card is an approval     *)
(* card (APPROVALS in atlas/store/lifecycles.py); who says yes depends on  *)
(* who pays (atlas/approvals/purchases.py, `provider`):                    *)
(*                                                                         *)
(* - Ramp: the user's Approve with their passkey (ApprovalDesk.decide,     *)
(*   approvals.approve, spend_approval.check, passkeys.take). The desk     *)
(*   then carries it out in the background (ApprovalDesk._execute,         *)
(*   ramp_purchases.execute): Ramp's Agent Card, then checkouts.pay.       *)
(* - Link: the user's Allow in Link, on their phone. The engine's          *)
(*   `link.purchases` job follows Link (link_purchases.follow), claims an  *)
(*   allowed card with start_sending and pays it (_pay, checkouts.pay).    *)
(*                                                                         *)
(* Paying is one request to the cloud computer (CloudComputer.fill_and_pay *)
(* -> /browser/fill-and-pay), which types the one-time card and clicks the *)
(* recorded pay button. The cloud computer is a machine of its own: an     *)
(* engine that gives up waiting or restarts doesn't stop a click already   *)
(* asked for.                                                              *)
(*                                                                         *)
(* The engine runs on one event loop, and every store write is one         *)
(* transaction, so each action below is what the code does between two    *)
(* awaits. A restart kills every run in engine memory (OneOffTasks, the    *)
(* job's Worker) and start-up settles what they left                       *)
(* (approvals.settle_interrupted).                                         *)
(*                                                                         *)
(* One card at a time: cards never share a run or a payment, and the Link  *)
(* job pays its cards one after another.                                   *)
(***************************************************************************)
EXTENDS Naturals

CONSTANTS
    MaxTouches,     \* the user's yeses: a passkey signature (Ramp) or an Allow in Link
    MaxRestarts,
    MaxForgets      \* Forget everything

Providers == {"ramp", "link"}
Statuses == {"pending", "sending", "sent", "failed", "unknown", "dismissed", "gone"}
Runs == {"none", "queued", "status", "card", "paying"}
LinkStates == {"none", "waiting", "approved", "denied", "expired"}
Words == {"none", "confirmed", "declined", "unknown"}

VARIABLES
    provider,   \* who pays: Ramp's Agent Card or the user's Link wallet
    status,     \* approvals.status; "gone" once Forget everything deleted the card
    signed,     \* the window holds a passkey signature over an untaken challenge for it
    link,       \* the spend request's state in Link
    run,        \* the engine's work on it: the desk's _execute or the Link job's run
    site,       \* the cloud computer's fill-and-pay: idle, asked, or answered
    word,       \* what that fill-and-pay answered (CheckoutResult.outcome)
    lastWord,   \* the user's latest word on the card: none, yes, no
    touches,    \* the user's yeses so far
    asks,       \* fill-and-pay requests sent: each may charge the card
    charges,    \* what the site actually charged
    blind,      \* a payment may have gone through and nobody has said it didn't
    afterNo,    \* a payment was asked for while the user's last word was no
    againBlind, \* a payment was asked for while an earlier one may have gone through
    restarts,
    forgets

vars == <<provider, status, signed, link, run, site, word, lastWord, touches, asks, charges,
          blind, afterNo, againBlind, restarts, forgets>>

TypeOK ==
    /\ provider \in Providers
    /\ status \in Statuses
    /\ signed \in BOOLEAN
    /\ link \in LinkStates
    /\ run \in Runs
    /\ site \in {"idle", "asked", "answered"}
    /\ word \in Words
    /\ lastWord \in {"none", "yes", "no"}
    /\ touches \in 0..MaxTouches
    /\ asks \in Nat
    /\ charges \in Nat
    /\ blind \in BOOLEAN
    /\ afterNo \in BOOLEAN
    /\ againBlind \in BOOLEAN
    /\ restarts \in 0..MaxRestarts
    /\ forgets \in 0..MaxForgets

\* Atlas proposed the purchase: approvals.propose (a Link one with its spend request asked).
Init ==
    /\ provider \in Providers
    /\ status = "pending"
    /\ signed = FALSE
    /\ link = IF provider = "link" THEN "waiting" ELSE "none"
    /\ run = "none"
    /\ site = "idle"
    /\ word = "none"
    /\ lastWord = "none"
    /\ touches = 0
    /\ asks = 0
    /\ charges = 0
    /\ blind = FALSE
    /\ afterNo = FALSE
    /\ againBlind = FALSE
    /\ restarts = 0
    /\ forgets = 0

----------------------------------------------------------------------------
(* What the store's writes allow.                                         *)

\* approvals.finish: fenced on `sending` (APPROVALS.move, sources=("sending",)); a card a
\* restart or Forget everything already moved keeps what it has.
Finish(to) == status' = IF status = "sending" THEN to ELSE status

\* passkeys.take: `taken_at IS NULL` makes a signature good for one yes.
Take == signed' = FALSE

\* failed_cards._SHOWN: the cards Try again is offered on.
Shown == {"failed"}

\* approvals.dismiss: `sources=("pending",)`.
Dismissable == {"pending"}

\* start_sending's `WHERE status = 'pending'`, which the Link job claims an allowed card with.
StartSendingFrom == {"pending"}

\* What start-up makes of a purchase left paying (purchases.settle_left_paying,
\* approvals.settle_interrupted).
LeftPaying == "unknown"

----------------------------------------------------------------------------
(* The user.                                                              *)

\* spend_approval.challenge, then the window's passkey signs it (Touch ID).
YouSign ==
    /\ provider = "ramp"
    /\ status \in {"pending"} \cup Shown
    /\ touches < MaxTouches
    /\ signed' = TRUE
    /\ touches' = touches + 1
    /\ UNCHANGED <<provider, status, link, run, site, word, lastWord, asks, charges, blind,
                   afterNo, againBlind, restarts, forgets>>

\* ApprovalDesk.decide: approvals.approve (waiting_card, check_approval with
\* spend_approval.check taking the challenge, start_sending), then
\* loop.call_soon(self._in_background, self._execute, card). Nothing in it awaits.
YouApprove ==
    /\ provider = "ramp"
    /\ status = "pending"
    /\ signed
    /\ Take
    /\ status' = "sending"
    /\ run' = "queued"
    /\ lastWord' = "yes"
    /\ UNCHANGED <<provider, link, site, word, touches, asks, charges, blind, afterNo,
                   againBlind, restarts, forgets>>

\* ApprovalDesk._try_again: failed_cards.stuck, check_approval (the passkey again),
\* failed_cards.try_again, call_soon(_execute). Link's is refused by check_approval.
YouTryAgain ==
    /\ provider = "ramp"
    /\ status \in Shown
    /\ signed
    /\ Take
    /\ status' = "sending"
    /\ run' = "queued"
    /\ lastWord' = "yes"
    /\ UNCHANGED <<provider, link, site, word, touches, asks, charges, blind, afterNo,
                   againBlind, restarts, forgets>>

\* ApprovalDesk.dismiss -> approvals.dismiss: the user's Deny, a chat card expiring, the
\* task's Stop (withdraw_task). A Link card's spend request is then cancelled at Link in the
\* background (link_purchases.cancel), which may fail: the model lets Link still allow it.
YouDecline ==
    /\ status \in Dismissable
    /\ status' = "dismissed"
    /\ lastWord' = "no"
    /\ UNCHANGED <<provider, signed, link, run, site, word, touches, asks, charges, blind,
                   afterNo, againBlind, restarts, forgets>>

\* approvals.bring_back (What Atlas did's Bring back); a Link card's is refused (`let_go`).
YouBringBack ==
    /\ provider = "ramp"
    /\ status = "dismissed"
    /\ status' = "pending"
    /\ lastWord' = "none"
    /\ UNCHANGED <<provider, signed, link, run, site, word, touches, asks, charges, blind,
                   afterNo, againBlind, restarts, forgets>>

\* task.resolve -> action_reviews.resolve: the user checked their Ramp or Link activity and
\* says whether it went.
YouSayItWent ==
    /\ status = "unknown"
    /\ status' = "sent"
    /\ UNCHANGED <<provider, signed, link, run, site, word, lastWord, touches, asks, charges,
                   blind, afterNo, againBlind, restarts, forgets>>

YouSayItDidnt ==
    /\ status = "unknown"
    /\ status' = "failed"
    /\ blind' = FALSE
    /\ UNCHANGED <<provider, signed, link, run, site, word, lastWord, touches, asks, charges,
                   afterNo, againBlind, restarts, forgets>>

\* The user in Link, on their phone. Link's 30 minutes running out (or Atlas's own clock a
\* minute past them, which cancels the request at Link) is LinkExpires.
LinkAllows ==
    /\ link = "waiting"
    /\ link' = "approved"
    /\ lastWord' = "yes"
    /\ touches' = touches + 1
    /\ UNCHANGED <<provider, status, signed, run, site, word, asks, charges, blind, afterNo,
                   againBlind, restarts, forgets>>

LinkDenies ==
    /\ link = "waiting"
    /\ link' = "denied"
    /\ lastWord' = "no"
    /\ UNCHANGED <<provider, status, signed, run, site, word, touches, asks, charges, blind,
                   afterNo, againBlind, restarts, forgets>>

LinkExpires ==
    /\ link = "waiting"
    /\ link' = "expired"
    /\ UNCHANGED <<provider, status, signed, run, site, word, lastWord, touches, asks, charges,
                   blind, afterNo, againBlind, restarts, forgets>>

----------------------------------------------------------------------------
(* Paying.                                                                *)

\* checkouts.pay sends CloudComputer.fill_and_pay. The cloud computer gives a task's browser
\* one turn at a time, so a new fill-and-pay waits for one still going.
Ask ==
    /\ site = "idle"
    /\ run' = "paying"
    /\ site' = "asked"
    /\ asks' = asks + 1
    /\ afterNo' = (afterNo \/ lastWord # "yes")
    /\ againBlind' = (againBlind \/ blind)
    /\ blind' = TRUE

\* ApprovalDesk._execute -> _carry_out -> approvals.execute (waits_for, before_request) ->
\* carrying's _through_connection -> ramp_purchases.execute up to `await ramp.agent_card`.
\* It fails first, nothing asked, when Ramp's connection is gone, the work's authority
\* changed, Ramp is switched off or there is no cloud computer.
RampStarts ==
    /\ provider = "ramp"
    /\ run = "queued"
    /\ \/ /\ Finish("failed")
          /\ run' = "none"
       \/ /\ run' = "card"
          /\ UNCHANGED status
    /\ UNCHANGED <<provider, signed, link, site, word, lastWord, touches, asks, charges, blind,
                   afterNo, againBlind, restarts, forgets>>

\* `ramp.agent_card` answers: a ProviderError or HTTPError ends it failed, nothing charged;
\* else checkouts.pay sends the fill-and-pay.
RampHandsCard ==
    /\ provider = "ramp"
    /\ run = "card"
    /\ \/ /\ Finish("failed")
          /\ run' = "none"
          /\ UNCHANGED <<site, asks, afterNo, againBlind, blind>>
       \/ /\ Ask
          /\ UNCHANGED status
    /\ UNCHANGED <<provider, signed, link, word, lastWord, touches, charges, restarts, forgets>>

\* The cloud computer's fill-and-pay (browser_private_input.fill_and_pay, checkout.pay):
\* confirmed only if charged; declined covers the site's decline and every take over or
\* refusal before the click, nothing charged; unknown either way.
SiteClicks ==
    /\ site = "asked"
    /\ \E w \in {"confirmed", "declined", "unknown"}, paid \in BOOLEAN :
          /\ (w = "confirmed" => paid)
          /\ (w = "declined" => ~paid)
          /\ site' = "answered"
          /\ word' = w
          /\ charges' = charges + (IF paid THEN 1 ELSE 0)
    /\ UNCHANGED <<provider, status, signed, link, run, lastWord, touches, asks, blind, afterNo,
                   againBlind, restarts, forgets>>

\* checkouts._settled, then card_endings.finish (Ramp) or link_purchases._finished (Link).
EngineHears ==
    /\ run = "paying"
    /\ site = "answered"
    /\ Finish(CASE word = "confirmed" -> "sent"
                [] word = "declined" -> "failed"
                [] OTHER -> "unknown")
    /\ blind' = (word # "declined")
    /\ run' = "none"
    /\ site' = "idle"
    /\ word' = "none"
    /\ UNCHANGED <<provider, signed, link, lastWord, touches, asks, charges, afterNo,
                   againBlind, restarts, forgets>>

\* checkouts.pay's `except NoAnswer`: no answer came back, so the card may have been charged.
\* The click may still be going on the cloud computer.
EngineGivesUp ==
    /\ run = "paying"
    /\ Finish("unknown")
    /\ run' = "none"
    /\ UNCHANGED <<provider, signed, link, site, word, lastWord, touches, asks, charges, blind,
                   afterNo, againBlind, restarts, forgets>>

\* An answer nobody waits for any more.
AnswerLost ==
    /\ site = "answered"
    /\ run # "paying"
    /\ site' = "idle"
    /\ word' = "none"
    /\ UNCHANGED <<provider, status, signed, link, run, lastWord, touches, asks, charges, blind,
                   afterNo, againBlind, restarts, forgets>>

----------------------------------------------------------------------------
(* The `link.purchases` job (link_purchases.follow), one run at a time.  *)

\* A run starts while a purchase waits or is being paid (purchases.wake_if_under_way,
\* rest_while_idle): first a card a cut-off run left `sending` ends unknown, then each
\* pending card is asked of Link (`await link_spend.status`).
JobRuns ==
    /\ provider = "link"
    /\ run = "none"
    /\ status \in {"pending", "sending"}
    /\ IF status = "sending"
       THEN /\ status' = "unknown"
            /\ UNCHANGED run
       ELSE /\ run' = "status"
            /\ UNCHANGED status
    /\ UNCHANGED <<provider, signed, link, site, word, lastWord, touches, asks, charges, blind,
                   afterNo, againBlind, restarts, forgets>>

\* Link's answer (_follow): allowed, the card is claimed for paying (start_sending) and
\* `_pay` asks Link for the one-time card; denied or expired, it ends failed
\* (purchases.settle_waiting, fenced on pending); still waiting, or Link didn't answer, the
\* run ends.
JobHearsLink ==
    /\ provider = "link"
    /\ run = "status"
    /\ \/ /\ link = "approved"
          /\ IF status \in StartSendingFrom
             THEN /\ status' = "sending"
                  /\ run' = "card"
             ELSE /\ run' = "none"
                  /\ UNCHANGED status
       \/ /\ link \in {"denied", "expired"}
          /\ status' = IF status = "pending" THEN "failed" ELSE status
          /\ run' = "none"
       \/ /\ run' = "none"
          /\ UNCHANGED status
    /\ UNCHANGED <<provider, signed, link, site, word, lastWord, touches, asks, charges, blind,
                   afterNo, againBlind, restarts, forgets>>

\* `link_spend.one_time_card` answers (_pay): no cloud computer, the authority changed or
\* Link didn't hand it over ends it failed, nothing charged; else checkouts.pay.
JobGetsCard ==
    /\ provider = "link"
    /\ run = "card"
    /\ \/ /\ Finish("failed")
          /\ run' = "none"
          /\ UNCHANGED <<site, asks, afterNo, againBlind, blind>>
       \/ /\ Ask
          /\ UNCHANGED status
    /\ UNCHANGED <<provider, signed, link, word, lastWord, touches, charges, restarts, forgets>>

\* Worker._run_held: a run past its longest (thirty minutes) is cancelled where it is.
JobCutOff ==
    /\ provider = "link"
    /\ run \in {"status", "card", "paying"}
    /\ run' = "none"
    /\ UNCHANGED <<provider, status, signed, link, site, word, lastWord, touches, asks, charges,
                   blind, afterNo, againBlind, restarts, forgets>>

----------------------------------------------------------------------------
(* The engine stopping, and Forget everything.                            *)

\* Every run in engine memory is gone; at start approvals.settle_interrupted
\* (purchases.settle_left_paying for Ramp, cards.settle_interrupted for the rest) ends a card
\* left `sending`. The cloud computer's click, if asked for, goes on.
Restart ==
    /\ restarts < MaxRestarts
    /\ restarts' = restarts + 1
    /\ run' = "none"
    /\ status' = IF status = "sending" THEN LeftPaying ELSE status
    /\ UNCHANGED <<provider, signed, link, site, word, lastWord, touches, asks, charges, blind,
                   afterNo, againBlind, forgets>>

\* The card goes with its chat (forget_everything_tables: approvals go with the sessions). A
\* run already carrying it goes on with the card it holds in memory.
ForgetEverything ==
    /\ forgets < MaxForgets
    /\ status # "gone"
    /\ forgets' = forgets + 1
    /\ status' = "gone"
    /\ UNCHANGED <<provider, signed, link, run, site, word, lastWord, touches, asks, charges,
                   blind, afterNo, againBlind, restarts>>

Next ==
    \/ YouSign \/ YouApprove \/ YouTryAgain \/ YouDecline \/ YouBringBack
    \/ YouSayItWent \/ YouSayItDidnt
    \/ LinkAllows \/ LinkDenies \/ LinkExpires
    \/ RampStarts \/ RampHandsCard \/ SiteClicks \/ EngineHears \/ EngineGivesUp \/ AnswerLost
    \/ JobRuns \/ JobHearsLink \/ JobGetsCard \/ JobCutOff
    \/ Restart \/ ForgetEverything

Fair ==
    /\ WF_vars(RampStarts \/ RampHandsCard)
    /\ WF_vars(JobRuns \/ JobHearsLink \/ JobGetsCard)
    /\ WF_vars(SiteClicks)
    /\ WF_vars(EngineHears \/ AnswerLost)

Spec == Init /\ [][Next]_vars /\ Fair

\* For the user-flow chart: a card nothing more happens to rests there.
Done == ~ENABLED Next /\ UNCHANGED vars

FlowSpec == Init /\ [][Next \/ Done]_vars

----------------------------------------------------------------------------
(* The promises, in the user's words.                                     *)

\* Atlas pays at a checkout only on a yes of yours that no other payment used (Approve or Try
\* again with your passkey for Ramp, Allow in Link for Link), and never once your last word
\* was no.
PaidOnlyOnYourYes == asks <= touches /\ ~afterNo

\* Once a payment may have gone through (no answer, a restart mid-pay, the site unsure),
\* Atlas never pays that purchase again unless the site said it declined or you said it
\* didn't go.
NeverPaidAgainBlind == ~againBlind

\* A purchase card in `sending` always settles out of `sending` (even after a cut-off Link job).
SendingPurchaseSettles == (status = "sending") ~> (status # "sending")

\* Every active purchase run eventually completes back to `none`.
ActiveRunFinishes == (run # "none") ~> (run = "none")

=============================================================================
