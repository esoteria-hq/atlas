------------------------------ MODULE Campaigns ------------------------------
(***************************************************************************)
(* A campaign's outreach and the user's Pause, Resume and Stop. One        *)
(* campaign takes one route:                                               *)
(*                                                                         *)
(* - mailbox: SendCampaignMessage (atlas/tools/campaign_send.py) sends     *)
(*   each person's email from the user's mailbox, one draft card each;     *)
(* - provider: LaunchCampaign (atlas/tools/campaign_launch.py) launches    *)
(*   the campaign Atlas made in Instantly, one launch card a revision      *)
(*   (instantly.send, atlas/approvals/launch_cards.py), and Instantly      *)
(*   sends it to everyone.                                                 *)
(*                                                                         *)
(* Each send or launch is an operation: a receipt in campaign_operations   *)
(* (atlas/store/campaign_operations.py, begin), keyed on the person and    *)
(* step or on the launch's revision, so a run never begins it twice. Its   *)
(* card is decided on the approval desk (atlas/api/approval_cards.py) and  *)
(* carried out once (approvals.execute). Pause, Resume and Stop            *)
(* (atlas/store/campaigns.py: control, stop_tasks, pause_for_safety,       *)
(* revise) each move the campaign and advance its revision, so a card      *)
(* made before them is refused (atlas/store/campaign_cards.py, check).     *)
(*                                                                         *)
(* That check runs before each request (Reach._patiently's before_request, *)
(* atlas/connections/reach.py). The request then waits its turn in the     *)
(* provider's pace (Reach.keep_within for Gmail,                           *)
(* atlas/integrations/instantly.py's keep_within for Instantly), an await, *)
(* and is checked again when the wait ends (errors.still_allowed) before   *)
(* it goes.                                                                *)
(*                                                                         *)
(* Every action is one step of the engine's one event loop: what the code  *)
(* does between two awaits.                                                *)
(***************************************************************************)
EXTENDS Naturals, FiniteSets

CONSTANTS
    Routes,             \* the routes the campaign may take: "mailbox", "provider"
    Emails,             \* mailbox route: the person/step slots (campaign_messages)
    Launches,           \* provider route: the launches Atlas may begin, one a revision
    MaxControls,        \* the user's Pause, Resume and Stop, all told
    MaxRestarts

Ops == Emails \cup Launches

\* CAMPAIGNS.group("going"): its outreach may go on.
Going == {"draft", "running"}

OpStates == {"none", "started", "waiting", "completed", "failed", "uncertain"}
CardStates == {"none", "pending", "sending", "sent", "failed", "unknown", "dismissed"}
\* Where a card's request is: pacing has passed the check and waits its turn in the provider's
\* pace; out has left Atlas; took and refused are the provider's answer on its way back.
ReqStates == {"idle", "pacing", "out", "took", "refused"}

VARIABLES
    route,      \* the campaign's route
    status,     \* campaigns.status
    rev,        \* campaigns.revision
    controls,   \* how many of the user's Pause, Resume and Stop were used
    op,         \* each operation's receipt (campaign_operations.status), none before begin
    opRev,      \* the campaign revision each receipt was begun at
    inRun,      \* operations begun whose run hasn't proposed their card yet
    card,       \* each operation's card (approvals.status), none before it is proposed
    req,        \* where each card's request is
    landed,     \* whether the card's latest try reached the provider
    delivered,  \* how many times each person got their email
    instantly,  \* the Instantly campaign: paused, sending, done
    ctl,        \* campaign_controls.status of the latest provider pause, none before one
    ctlRev,     \* the revision that pause is for
    preq,       \* the provider pause's request: idle or out
    restarts,
    fenced,     \* operations begun before a Pause, Resume or Stop since
    staleOut    \* requests out that left for a fenced operation, or while the campaign wasn't
                \* going, until their answer (or a restart) ends them

vars == <<route, status, rev, controls, op, opRev, inRun, card, req, landed, delivered,
          instantly, ctl, ctlRev, preq, restarts, fenced, staleOut>>

Revs == 0..(MaxControls + 1)

TypeOK ==
    /\ route \in Routes
    /\ status \in {"draft", "running", "paused", "stopped", "completed"}
    /\ rev \in Revs
    /\ controls \in 0..MaxControls
    /\ op \in [Ops -> OpStates]
    /\ opRev \in [Ops -> Revs]
    /\ inRun \subseteq Ops
    /\ card \in [Ops -> CardStates]
    /\ req \in [Ops -> ReqStates]
    /\ landed \in [Ops -> BOOLEAN]
    /\ delivered \in [Emails -> Nat]
    /\ instantly \in {"paused", "sending", "done"}
    /\ ctl \in {"none", "started", "completed", "failed", "uncertain"}
    /\ ctlRev \in Revs
    /\ preq \in {"idle", "out"}
    /\ restarts \in 0..MaxRestarts
    /\ fenced \subseteq Ops
    /\ staleOut \subseteq Ops

Init ==
    /\ route \in Routes
    /\ status = "draft"         \* campaigns.create
    /\ rev = 1
    /\ controls = 0
    /\ op = [o \in Ops |-> "none"]
    /\ opRev = [o \in Ops |-> 0]
    /\ inRun = {}
    /\ card = [o \in Ops |-> "none"]
    /\ req = [o \in Ops |-> "idle"]
    /\ landed = [o \in Ops |-> FALSE]
    /\ delivered = [e \in Emails |-> 0]
    /\ instantly = "paused"     \* CreateInstantlyCampaign makes it paused
    /\ ctl = "none"
    /\ ctlRev = 0
    /\ preq = "idle"
    /\ restarts = 0
    /\ fenced = {}
    /\ staleOut = {}

OnRoute(o) == IF o \in Emails THEN route = "mailbox" ELSE route = "provider"

\* campaign_cards.check, which action_reviews.check runs at the yes, at Try again and before each
\* request: the receipt is of the campaign's current revision, and the campaign is going.
CardCheck(o) == opRev[o] = rev /\ status \in Going

-----------------------------------------------------------------------------
(* Atlas's run                                                             *)

\* campaign_operations.begin (from campaign_execution.run): `current` fences the campaign on the
\* revision the tool read and on its going; an existing receipt under the operation's key is
\* reused and nothing is begun (for an email, SendCampaignMessage also finds its slot's receipt
\* in campaign_messages first). A launch's key names the revision, so a revision has one.
Begin(o) ==
    /\ OnRoute(o)
    /\ op[o] = "none"
    /\ o \in Launches => \A m \in Launches : op[m] # "none" => opRev[m] # rev
    /\ status \in Going
    /\ op' = [op EXCEPT ![o] = "started"]
    /\ opRev' = [opRev EXCEPT ![o] = rev]
    /\ inRun' = inRun \cup {o}
    /\ status' = "running"
    /\ fenced' = fenced \ {o}
    /\ UNCHANGED <<route, rev, controls, card, req, landed, delivered, instantly, ctl, ctlRev,
                   preq, restarts, staleOut>>

\* The run's dispatch proposes the card (DraftExternalMessage's draft card, or
\* LaunchInstantlyCampaign's launch card) and `finish` records the receipt waiting. Its last check
\* ran before the reads that precede the card, so the card can be made after a Pause.
Propose(o) ==
    /\ o \in inRun
    /\ card' = [card EXCEPT ![o] = "pending"]
    /\ op' = [op EXCEPT ![o] = "waiting"]
    /\ inRun' = inRun \ {o}
    /\ UNCHANGED <<route, status, rev, controls, opRev, req, landed, delivered, instantly, ctl,
                   ctlRev, preq, restarts, fenced, staleOut>>

\* The run's guard (campaign_execution.run's `guard`) refuses a read on the way: no card, and
\* `finish` records the receipt failed.
Refused(o) ==
    /\ o \in inRun
    /\ ~CardCheck(o)
    /\ op' = [op EXCEPT ![o] = "failed"]
    /\ inRun' = inRun \ {o}
    /\ UNCHANGED <<route, status, rev, controls, opRev, card, req, landed, delivered, instantly,
                   ctl, ctlRev, preq, restarts, fenced, staleOut>>

-----------------------------------------------------------------------------
(* The user's card                                                         *)

\* ApprovalDesk.decide: action_reviews.check, then approvals.approve; _execute is scheduled.
Approve(o) ==
    /\ card[o] = "pending"
    /\ CardCheck(o)
    /\ card' = [card EXCEPT ![o] = "sending"]
    /\ UNCHANGED <<route, status, rev, controls, op, opRev, inRun, req, landed, delivered,
                   instantly, ctl, ctlRev, preq, restarts, fenced, staleOut>>

\* The user's no, or a task Stop withdrawing its pending cards (ApprovalDesk.withdraw_task).
Dismiss(o) ==
    /\ card[o] = "pending"
    /\ card' = [card EXCEPT ![o] = "dismissed"]
    /\ UNCHANGED <<route, status, rev, controls, op, opRev, inRun, req, landed, delivered,
                   instantly, ctl, ctlRev, preq, restarts, fenced, staleOut>>

\* Ending a card's try: approvals.cards.finish, then action_reviews.settle, whose
\* campaign_operations.settle_card moves the receipt (sent: completed, failed, unknown:
\* uncertain).
Ends(o, how) ==
    /\ card' = [card EXCEPT ![o] = how]
    /\ op' = [op EXCEPT ![o] = CASE how = "sent" -> "completed"
                                 [] how = "failed" -> "failed"
                                 [] OTHER -> "uncertain"]
    /\ req' = [req EXCEPT ![o] = "idle"]
    /\ staleOut' = staleOut \ {o}

\* ApprovalDesk._execute carrying the card out (approvals.execute): the check before the
\* request (Reach._patiently's before_request, action_reviews.check). Refused, the card fails
\* with nothing sent; passed, the request waits its turn in the provider's pace.
Checked(o) ==
    /\ card[o] = "sending"
    /\ req[o] = "idle"
    /\ IF CardCheck(o)
       THEN /\ req' = [req EXCEPT ![o] = "pacing"]
            /\ landed' = [landed EXCEPT ![o] = FALSE]
            /\ UNCHANGED <<card, op, staleOut>>
       ELSE /\ Ends(o, "failed")
            /\ UNCHANGED landed
    /\ UNCHANGED <<route, status, rev, controls, opRev, inRun, delivered, instantly, ctl, ctlRev,
                   preq, restarts, fenced>>

\* The pace's wait ends (Reach.keep_within for Gmail, instantly.keep_within) and the call is
\* checked again (errors.still_allowed): refused, the card fails with nothing sent (a
\* ProviderError not_allowed); passed, the request leaves: gmail.send, or
\* launch_cards._launch's POST /activate. Reach.keep_within checks again only after a real wait;
\* with none, no step comes between the two checks, so checking here describes it too.
Leaves(o) ==
    /\ req[o] = "pacing"
    /\ IF ~CardCheck(o)
       THEN Ends(o, "failed")
       ELSE /\ req' = [req EXCEPT ![o] = "out"]
            /\ staleOut' = IF ~CardCheck(o) \/ o \in fenced THEN staleOut \cup {o} ELSE staleOut
            /\ UNCHANGED <<card, op>>
    /\ UNCHANGED <<route, status, rev, controls, opRev, inRun, landed, delivered, instantly, ctl,
                   ctlRev, preq, restarts, fenced>>

\* The provider does it: Gmail sends the email; Instantly starts sending the campaign.
Takes(o) ==
    /\ req[o] = "out"
    /\ req' = [req EXCEPT ![o] = "took"]
    /\ landed' = [landed EXCEPT ![o] = TRUE]
    /\ IF o \in Emails
       THEN /\ delivered' = [delivered EXCEPT ![o] = @ + 1]
            /\ UNCHANGED instantly
       ELSE /\ instantly' = IF instantly = "done" THEN "done" ELSE "sending"
            /\ UNCHANGED delivered
    /\ UNCHANGED <<route, status, rev, controls, op, opRev, inRun, card, ctl, ctlRev, preq,
                   restarts, fenced, staleOut>>

\* The provider refuses it outright (nothing gone).
RefusesIt(o) ==
    /\ req[o] = "out"
    /\ req' = [req EXCEPT ![o] = "refused"]
    /\ UNCHANGED <<route, status, rev, controls, op, opRev, inRun, card, landed, delivered,
                   instantly, ctl, ctlRev, preq, restarts, fenced, staleOut>>

\* The provider is busy (a 429, nothing done): Reach._patiently waits and tries again, checking
\* before the next try.
Busy(o) ==
    /\ req[o] = "out"
    /\ req' = [req EXCEPT ![o] = "idle"]
    /\ staleOut' = staleOut \ {o}
    /\ UNCHANGED <<route, status, rev, controls, op, opRev, inRun, card, landed, delivered,
                   instantly, ctl, ctlRev, preq, restarts, fenced>>

\* The provider's answer arrives: the card ends sent, or failed with nothing gone.
Answer(o) ==
    /\ req[o] \in {"took", "refused"}
    /\ Ends(o, IF req[o] = "took" THEN "sent" ELSE "failed")
    /\ UNCHANGED <<route, status, rev, controls, opRev, inRun, landed, delivered, instantly, ctl,
                   ctlRev, preq, restarts, fenced>>

\* The request is cut off (no answer, or a 5xx): the card ends unknown, since it may have gone.
CutOff(o) ==
    /\ req[o] \in {"out", "took"}
    /\ Ends(o, "unknown")
    /\ UNCHANGED <<route, status, rev, controls, opRev, inRun, landed, delivered, instantly, ctl,
                   ctlRev, preq, restarts, fenced>>

\* An email left unknown is looked for in Sent (checked_sends.settle_by_looking): found, it went;
\* not found once it can no longer land (LANDS_WITHIN, mail.sent_lags_by), it didn't. A launch
\* isn't looked for: it stays unknown for the user to answer.
Look(o) ==
    /\ o \in Emails
    /\ card[o] = "unknown"
    /\ req[o] = "idle"
    /\ Ends(o, IF landed[o] THEN "sent" ELSE "failed")
    /\ UNCHANGED <<route, status, rev, controls, opRev, inRun, landed, delivered, instantly, ctl,
                   ctlRev, preq, restarts, fenced>>

\* ApprovalDesk._try_again: only a card that failed with nothing gone (failed_cards.stuck), checked
\* as any yes is, goes again exactly as approved.
TryAgain(o) ==
    /\ card[o] = "failed"
    /\ CardCheck(o)
    /\ card' = [card EXCEPT ![o] = "sending"]
    /\ UNCHANGED <<route, status, rev, controls, op, opRev, inRun, req, landed, delivered,
                   instantly, ctl, ctlRev, preq, restarts, fenced, staleOut>>

-----------------------------------------------------------------------------
(* The user's Pause, Resume and Stop                                       *)

\* campaigns.control (UpdateCampaign, and the same move from stop_tasks, pause_for_safety and
\* revise): the campaign moves and its revision advances, in one transaction.
Control(to) ==
    /\ controls < MaxControls
    /\ status' = to
    /\ rev' = rev + 1
    /\ controls' = controls + 1
    /\ fenced' = {o \in Ops : op[o] # "none"}
    /\ UNCHANGED <<route, op, opRev, inRun, card, req, landed, delivered, instantly, ctl, ctlRev,
                   preq, restarts, staleOut>>

Pause == status \in {"draft", "running", "completed"} /\ Control("paused")

Resume == status = "paused" /\ Control("running")

Stop == status # "stopped" /\ Control("stopped")

\* campaign_controls.pause, after a Pause or Stop (manage, task_methods.stop, delete_task), or
\* again when CheckCampaignMailbox finds Instantly still sending: the control row is written
\* started for this revision, and its request leaves while the campaign is still paused or
\* stopped at that revision. Never over a completed one.
PauseInstantly ==
    /\ route = "provider"
    /\ status \in {"paused", "stopped"}
    /\ \E l \in Launches : op[l] # "none"
    /\ preq = "idle"
    /\ ~(ctlRev = rev /\ ctl = "completed")
    /\ ctl' = "started"
    /\ ctlRev' = rev
    /\ preq' = "out"
    /\ UNCHANGED <<route, status, rev, controls, op, opRev, inRun, card, req, landed, delivered,
                   instantly, restarts, fenced, staleOut>>

\* Instantly pauses the campaign and says so: CAMPAIGN_CONTROLS.move to completed.
InstantlyPauses ==
    /\ preq = "out"
    /\ instantly' = IF instantly = "done" THEN "done" ELSE "paused"
    /\ ctl' = "completed"
    /\ preq' = "idle"
    /\ UNCHANGED <<route, status, rev, controls, op, opRev, inRun, card, req, landed, delivered,
                   ctlRev, restarts, fenced, staleOut>>

\* The pause is refused (failed) or cut off (uncertain); the campaign shows it as a blocker.
PauseFails ==
    /\ preq = "out"
    /\ ctl' \in {"failed", "uncertain"}
    /\ preq' = "idle"
    /\ UNCHANGED <<route, status, rev, controls, op, opRev, inRun, card, req, landed, delivered,
                   instantly, ctlRev, restarts, fenced, staleOut>>

-----------------------------------------------------------------------------
(* The world and the engine                                                *)

\* Instantly sends the campaign's last step.
InstantlyFinishes ==
    /\ instantly = "sending"
    /\ instantly' = "done"
    /\ UNCHANGED <<route, status, rev, controls, op, opRev, inRun, card, req, landed, delivered,
                   ctl, ctlRev, preq, restarts, fenced, staleOut>>

\* campaigns.finish_if_done: nothing left to send (every email's receipt completed, or Instantly
\* done with no launch unresolved), so a going campaign is completed.
Finish ==
    /\ status \in Going
    /\ IF route = "mailbox"
       THEN Emails # {} /\ \A e \in Emails : op[e] = "completed"
       ELSE /\ instantly = "done"
            /\ \A l \in Launches : op[l] \notin {"started", "waiting", "uncertain"}
    /\ status' = "completed"
    /\ UNCHANGED <<route, rev, controls, op, opRev, inRun, card, req, landed, delivered,
                   instantly, ctl, ctlRev, preq, restarts, fenced, staleOut>>

\* The engine restarts. A run between begin and its card is gone, its receipt left started; a
\* card still sending ends unknown (approvals.settle_interrupted) and is never sent again by
\* itself; a provider pause in flight is left started, begun again later.
Restart ==
    /\ restarts < MaxRestarts
    /\ restarts' = restarts + 1
    /\ inRun' = {}
    /\ card' = [o \in Ops |-> IF card[o] = "sending" THEN "unknown" ELSE card[o]]
    /\ req' = [o \in Ops |-> "idle"]
    /\ preq' = "idle"
    /\ staleOut' = {}
    /\ UNCHANGED <<route, status, rev, controls, op, opRev, landed, delivered, instantly, ctl,
                   ctlRev, fenced>>

Next ==
    \/ \E o \in Ops :
          \/ Begin(o) \/ Propose(o) \/ Refused(o)
          \/ Approve(o) \/ Dismiss(o) \/ Checked(o) \/ Leaves(o)
          \/ Takes(o) \/ RefusesIt(o) \/ Busy(o) \/ Answer(o) \/ CutOff(o)
          \/ Look(o) \/ TryAgain(o)
    \/ Pause \/ Resume \/ Stop
    \/ PauseInstantly \/ InstantlyPauses \/ PauseFails
    \/ InstantlyFinishes \/ Finish
    \/ Restart

Fair ==
    /\ \A o \in Ops :
        /\ WF_vars(Checked(o) \/ Leaves(o) \/ Answer(o))
        /\ SF_vars(Takes(o) \/ RefusesIt(o) \/ CutOff(o))
    /\ \A e \in Emails : WF_vars(Look(e))
    /\ WF_vars(InstantlyPauses \/ PauseFails)

Spec == Init /\ [][Next]_vars /\ Fair

-----------------------------------------------------------------------------
(* What the user is promised.                                              *)

\* After you pause, stop or change a campaign, nothing Atlas prepared before leaves for it: no
\* email and no launch goes out while it is paused or stopped, nor after you resume. A request
\* that left before your Pause may still land; one that leaves after it breaks this.
NothingLeavesAfterPause == staleOut = {}

\* Each person gets each campaign email at most once, through retries, Try again, Atlas looking
\* for a send it couldn't confirm, and restarts.
SentOnce == \A e \in Emails : delivered[e] <= 1

\* Every unknown campaign email is eventually resolved to sent or failed by looking in Sent.
UnknownEmailResolves == \A e \in Emails : (card[e] = "unknown") ~> (card[e] \in {"sent", "failed"})

\* Every sending campaign card eventually leaves `sending` once transient 429s subside.
SendingCardSettles == \A o \in Ops : (card[o] = "sending") ~> (card[o] # "sending")
=============================================================================
