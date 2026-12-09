--------------------------- MODULE CardGroupPress ---------------------------
(***************************************************************************)
(* A card group's one press wakes its chat once                            *)
(* (docs/adr/2026-11-09-one-card-for-many-approvals.md). The press is      *)
(* approval.decide_all (atlas/api/card_decisions.py, decide_all); it hands *)
(* each card it decided to GroupPresses (atlas/api/group_presses.py),      *)
(* which holds each card's outcome until the last one settles and then     *)
(* wakes the chat once. A card settles through ApprovalDesk                *)
(* (atlas/api/approval_cards.py): dismiss, _execute, _ended_quietly.       *)
(*                                                                         *)
(* The engine runs on one event loop. decide_all decides its cards without *)
(* giving the loop up (desk.decide awaits nothing on approve or dismiss),  *)
(* and every settle runs from a callback or a task that loop runs          *)
(* (loop.call_soon, _in_background), so no settle can happen while a press *)
(* is deciding. DecidingPauses = TRUE describes the code if desk.decide    *)
(* ever awaited.                                                           *)
(***************************************************************************)
EXTENDS Naturals, FiniteSets

CONSTANTS
    Cards,          \* the cards of one chat's card group
    Presses,        \* the user's presses (each one approval.decide_all call)
    NoPress,        \* GroupPresses._presses has no entry for the card
    NoCard,
    MaxTries,       \* outcomes one card can have: its first, then each Try again's
    MaxRestarts,
    DecidingPauses

VARIABLES
    card,       \* where each card's action is: waiting, going, settled, forgotten
    tries,      \* how many outcomes each card has had (its latest is tries[c])
    wakesLast,  \* whether the card's latest outcome wakes the chat (settled's `wakes`)
    pressOf,    \* GroupPresses._presses: the press each card is in
    pstate,     \* each press: unused, deciding, waiting, woke, forgotten
    asked,      \* the cards a deciding press's request names that it hasn't reached
    pcards,     \* _Press.cards: the cards the press decided
    held,       \* _Press.settled: the outcome held for each card, 0 for none yet
    heldWakes,  \* _Press.settled: the held outcomes that wake the chat
    pausedOn,   \* a card desk.decide decided whose `pressed` hasn't run (DecidingPauses)
    told,       \* how many times the chat was told each card's each outcome
    woken,      \* how many times each press woke the chat
    news,       \* outcomes Atlas hears as news because a restart forgot their press
    restarts,
    chatGone    \* Forget everything deleted the chat and its cards

vars == <<card, tries, wakesLast, pressOf, pstate, asked, pcards, held, heldWakes,
          pausedOn, told, woken, news, restarts, chatGone>>

Tries == 1..MaxTries

TypeOK ==
    /\ card \in [Cards -> {"waiting", "going", "settled", "forgotten"}]
    /\ tries \in [Cards -> 0..MaxTries]
    /\ wakesLast \in [Cards -> BOOLEAN]
    /\ pressOf \in [Cards -> Presses \cup {NoPress}]
    /\ pstate \in [Presses -> {"unused", "deciding", "waiting", "woke", "forgotten"}]
    /\ asked \in [Presses -> SUBSET Cards]
    /\ pcards \in [Presses -> SUBSET Cards]
    /\ held \in [Presses -> [Cards -> 0..MaxTries]]
    /\ heldWakes \in [Presses -> SUBSET Cards]
    /\ pausedOn \in Cards \cup {NoCard}
    /\ told \in [Cards -> [Tries -> Nat]]
    /\ woken \in [Presses -> Nat]
    /\ news \subseteq Cards \X Tries
    /\ restarts \in 0..MaxRestarts
    /\ chatGone \in BOOLEAN

Init ==
    /\ card = [c \in Cards |-> "waiting"]
    /\ tries = [c \in Cards |-> 0]
    /\ wakesLast = [c \in Cards |-> FALSE]
    /\ pressOf = [c \in Cards |-> NoPress]
    /\ pstate = [p \in Presses |-> "unused"]
    /\ asked = [p \in Presses |-> {}]
    /\ pcards = [p \in Presses |-> {}]
    /\ held = [p \in Presses |-> [c \in Cards |-> 0]]
    /\ heldWakes = [p \in Presses |-> {}]
    /\ pausedOn = NoCard
    /\ told = [c \in Cards |-> [t \in Tries |-> 0]]
    /\ woken = [p \in Presses |-> 0]
    /\ news = {}
    /\ restarts = 0
    /\ chatGone = FALSE

Deciding == {p \in Presses : pstate[p] = "deciding"}

\* The event loop runs callbacks and tasks: no press is deciding, or one paused inside desk.decide.
LoopFree == Deciding = {} \/ (DecidingPauses /\ pausedOn # NoCard)

Waiting == {c \in Cards : card[c] = "waiting"}

\* _done: every card the press decided has an outcome held (`_all_in`).
AllHeld(p, h) == \A c \in pcards[p] : h[c] > 0

\* _done once AllHeld: the press's cards leave _presses, and the chat is woken once with the
\* held outcomes that wake it (none: no wake).
WakePress(p, h, hw) ==
    /\ pstate' = [pstate EXCEPT ![p] = "woke"]
    /\ pressOf' = [c \in Cards |-> IF c \in pcards[p] THEN NoPress ELSE pressOf[c]]
    /\ IF pcards[p] \cap hw # {}
       THEN /\ woken' = [woken EXCEPT ![p] = @ + 1]
            /\ told' = [c \in Cards |->
                          IF c \in pcards[p] \cap hw
                          THEN [told[c] EXCEPT ![h[c]] = @ + 1]
                          ELSE told[c]]
       ELSE UNCHANGED <<woken, told>>

\* decide_all begins: the cards still pending (`waiting`) that the request names.
BeginPress(p, S) ==
    /\ LoopFree
    /\ ~chatGone
    /\ Deciding = {}
    /\ pstate[p] = "unused"
    /\ S \subseteq Waiting
    /\ Cardinality(S) >= 2
    /\ pstate' = [pstate EXCEPT ![p] = "deciding"]
    /\ asked' = [asked EXCEPT ![p] = S]
    /\ UNCHANGED <<card, tries, wakesLast, pressOf, pcards, held, heldWakes, pausedOn, told,
                   woken, news, restarts, chatGone>>

\* decide_all's loop reaches card c: `decide` approves or dismisses it (desk.decide), which lets
\* go each card `alike` with it (auto_review_cards.allow_alike). A card an earlier Allow already
\* let go is the press's too. Then `pressed(card.id)`, at once unless desk.decide paused.
Decide(p, c, alike) ==
    /\ pstate[p] = "deciding"
    /\ pausedOn = NoCard
    /\ c \in asked[p]
    /\ card[c] \in {"waiting", "going"}
    /\ alike \subseteq Waiting \ {c}
    /\ card[c] = "going" => alike = {}
    /\ asked' = [asked EXCEPT ![p] = @ \ {c}]
    /\ card' = [d \in Cards |-> IF d = c \/ d \in alike THEN "going" ELSE card[d]]
    /\ IF DecidingPauses
       THEN /\ pausedOn' = c
            /\ UNCHANGED <<pressOf, pcards>>
       ELSE /\ pressOf' = [pressOf EXCEPT ![c] = p]
            /\ pcards' = [pcards EXCEPT ![p] = @ \cup {c}]
            /\ UNCHANGED pausedOn
    /\ UNCHANGED <<tries, wakesLast, pstate, held, heldWakes, told, woken, news, restarts,
                   chatGone>>

\* GroupPresses.pressing's `decided` after a desk.decide that paused.
Pressed(p) ==
    /\ pstate[p] = "deciding"
    /\ pausedOn # NoCard
    /\ pressOf' = [pressOf EXCEPT ![pausedOn] = p]
    /\ pcards' = [pcards EXCEPT ![p] = @ \cup {pausedOn}]
    /\ pausedOn' = NoCard
    /\ UNCHANGED <<card, tries, wakesLast, pstate, asked, held, heldWakes, told, woken, news,
                   restarts, chatGone>>

\* decide_all leaves card c as it was (CardLeft): refused, or no longer in the group.
Leave(p, c) ==
    /\ pstate[p] = "deciding"
    /\ pausedOn = NoCard
    /\ c \in asked[p]
    /\ asked' = [asked EXCEPT ![p] = @ \ {c}]
    /\ UNCHANGED <<card, tries, wakesLast, pressOf, pstate, pcards, held, heldWakes, pausedOn,
                   told, woken, news, restarts, chatGone>>

\* GroupPresses.pressing's `finally`: deciding ends and _done runs.
EndPress(p) ==
    /\ pstate[p] = "deciding"
    /\ asked[p] = {}
    /\ pausedOn = NoCard
    /\ IF AllHeld(p, held[p])
       THEN WakePress(p, held[p], heldWakes[p])
       ELSE /\ pstate' = [pstate EXCEPT ![p] = "waiting"]
            /\ UNCHANGED <<pressOf, told, woken>>
    /\ UNCHANGED <<card, tries, wakesLast, asked, pcards, held, heldWakes, pausedOn, news,
                   restarts, chatGone>>

\* A card decided on its own: approval.decide, a typed "send it" (typed_yes), or an Allow
\* letting go the cards alike with it.
DecideAlone(c, alike) ==
    /\ LoopFree
    /\ ~chatGone
    /\ c \in Waiting
    /\ alike \subseteq Waiting \ {c}
    /\ card' = [d \in Cards |-> IF d = c \/ d \in alike THEN "going" ELSE card[d]]
    /\ UNCHANGED <<tries, wakesLast, pressOf, pstate, asked, pcards, held, heldWakes, pausedOn,
                   told, woken, news, restarts, chatGone>>

\* GroupPresses.settled: card c has its outcome. `w` is whether it wakes the chat: a dismissed
\* card's (dismiss) and a carried-out one's (_execute) do; one whose carrying out broke doesn't
\* (_ended_quietly). In a press, its first outcome is held (`setdefault`) and _done runs; alone,
\* it wakes the chat at once.
Settle(c, w) ==
    /\ LoopFree
    /\ card[c] = "going"
    /\ LET t == tries[c] + 1
           p == pressOf[c]
       IN /\ card' = [card EXCEPT ![c] = "settled"]
          /\ tries' = [tries EXCEPT ![c] = t]
          /\ wakesLast' = [wakesLast EXCEPT ![c] = w]
          /\ IF p = NoPress
             THEN /\ told' = IF w THEN [told EXCEPT ![c][t] = @ + 1] ELSE told
                  /\ UNCHANGED <<pressOf, pstate, held, heldWakes, woken>>
             ELSE LET h == IF held[p][c] = 0 THEN [held[p] EXCEPT ![c] = t] ELSE held[p]
                      hw == IF held[p][c] = 0 /\ w THEN heldWakes[p] \cup {c}
                            ELSE heldWakes[p]
                  IN /\ held' = [held EXCEPT ![p] = h]
                     /\ heldWakes' = [heldWakes EXCEPT ![p] = hw]
                     /\ IF pstate[p] # "deciding" /\ AllHeld(p, h)
                        THEN WakePress(p, h, hw)
                        ELSE UNCHANGED <<pressOf, pstate, told, woken>>
    /\ UNCHANGED <<asked, pcards, pausedOn, news, restarts, chatGone>>

\* Try again on a card whose yes failed with nothing gone (ApprovalDesk._try_again): a press
\* still holding the card forgets its outcome (GroupPresses.going_again), and the card is
\* carried out once more (_execute) and settles again.
TryAgain(c) ==
    /\ LoopFree
    /\ ~chatGone
    /\ card[c] = "settled"
    /\ tries[c] < MaxTries
    /\ card' = [card EXCEPT ![c] = "going"]
    /\ LET p == pressOf[c]
       IN IF p = NoPress
          THEN UNCHANGED <<held, heldWakes>>
          ELSE /\ held' = [held EXCEPT ![p][c] = 0]
               /\ heldWakes' = [heldWakes EXCEPT ![p] = @ \ {c}]
    /\ UNCHANGED <<tries, wakesLast, pressOf, pstate, asked, pcards, pausedOn, told, woken, news,
                   restarts, chatGone>>

\* The engine restarts. GroupPresses lives in its memory, so every press is forgotten: the
\* outcomes a press held are heard as news on the chat's next turn, and a card still going
\* settles alone (as unknown, at the next start).
Restart ==
    /\ restarts < MaxRestarts
    /\ LET live == {p \in Presses : pstate[p] \in {"deciding", "waiting"}}
       IN /\ news' = news \cup UNION {{<<c, held[p][c]>> : c \in heldWakes[p]} : p \in live}
          /\ pstate' = [p \in Presses |-> IF p \in live THEN "forgotten" ELSE pstate[p]]
    /\ pressOf' = [c \in Cards |-> NoPress]
    /\ asked' = [p \in Presses |-> {}]
    /\ pausedOn' = NoCard
    /\ restarts' = restarts + 1
    /\ UNCHANGED <<card, tries, wakesLast, pcards, held, heldWakes, told, woken, chatGone>>

\* Forget everything deletes the chat and its cards. A card still going ends all the same: it
\* settles if its carrying out had begun, else raises CardForgotten (ApprovalDesk._written),
\* which ends it quietly in its press (_ended_quietly): a Settle either way.
ForgetEverything ==
    /\ LoopFree
    /\ ~chatGone
    /\ chatGone' = TRUE
    /\ card' = [c \in Cards |-> IF card[c] = "going" THEN "going" ELSE "forgotten"]
    /\ UNCHANGED <<tries, wakesLast, pressOf, pstate, asked, pcards, held, heldWakes, pausedOn,
                   told, woken, news, restarts>>

Next ==
    \/ \E p \in Presses, S \in SUBSET Cards : BeginPress(p, S)
    \/ \E p \in Presses, c \in Cards, alike \in SUBSET Cards : Decide(p, c, alike)
    \/ \E p \in Presses : Pressed(p) \/ EndPress(p)
    \/ \E p \in Presses, c \in Cards : Leave(p, c)
    \/ \E c \in Cards, alike \in SUBSET Cards : DecideAlone(c, alike)
    \/ \E c \in Cards, w \in BOOLEAN : Settle(c, w)
    \/ \E c \in Cards : TryAgain(c)
    \/ Restart
    \/ ForgetEverything

PressStep(p) ==
    \/ \E c \in Cards, alike \in SUBSET Cards : Decide(p, c, alike)
    \/ \E c \in Cards : Leave(p, c)
    \/ Pressed(p)
    \/ EndPress(p)

CardSettles(c) == \E w \in BOOLEAN : Settle(c, w)

Fair ==
    /\ \A p \in Presses : WF_vars(PressStep(p))
    /\ \A c \in Cards : WF_vars(CardSettles(c))

Spec == Init /\ [][Next]_vars /\ Fair

\* Liveness: every begun press finishes (wakes or is forgotten on restart), and every waking
\* settled outcome reaches the chat unless Forget everything deletes it or Try again supersedes it.
PressResolves ==
    \A p \in Presses : (pstate[p] \in {"deciding", "waiting"}) ~> (pstate[p] \in {"woke", "forgotten"})

WakingOutcomeDelivered ==
    \A c \in Cards, t \in Tries :
        (tries[c] = t /\ card[c] = "settled" /\ wakesLast[c]) ~>
            (chatGone \/ told[c][t] > 0 \/ <<c, t>> \in news \/ tries[c] > t)

-----------------------------------------------------------------------------
(* What the user is promised.                                              *)

\* The chat is woken at most once per press, and told each outcome at most once.
WakesOnce ==
    /\ \A p \in Presses : woken[p] <= 1
    /\ \A c \in Cards, t \in Tries : told[c][t] <= 1

\* A press finishes (wakes the chat, or lets its cards go when none wakes it) only once every card
\* it decided has had an outcome; one that finished sooner would leave the rest to wake it alone.
NeverEarly ==
    \A p \in Presses : pstate[p] = "woke" => \A c \in pcards[p] : tries[c] > 0

\* A press waiting in the engine's memory waits on a card that can still settle: none is held
\* there forever, Forget everything or not.
NoPressHeldForever ==
    \A p \in Presses :
        pstate[p] = "waiting" => \E d \in pcards[p] : held[p][d] = 0 /\ card[d] = "going"

\* The press holding c can still wake the chat with c's latest outcome: it holds that outcome,
\* and it is still deciding or waits on a card that can still settle.
OnItsWay(c) ==
    LET p == pressOf[c]
    IN /\ p # NoPress
       /\ held[p][c] = tries[c]
       /\ \/ pstate[p] = "deciding"
          \/ pstate[p] = "waiting" /\ \E d \in pcards[p] : held[p][d] = 0 /\ card[d] = "going"

\* Every outcome that wakes the chat reaches it: it was told, it is on its way in a press, or a
\* restart made it news. A card decided alone wakes the chat as it settles. Forget everything
\* deleted the chat, so nothing is owed to it after.
NothingLost ==
    \/ chatGone
    \/ \A c \in Cards :
          (card[c] = "settled" /\ wakesLast[c]) =>
              \/ told[c][tries[c]] > 0
              \/ <<c, tries[c]>> \in news
              \/ OnItsWay(c)
=============================================================================
