----------------------------- MODULE RequestKeys -----------------------------
(***************************************************************************)
(* A press runs once, through dropped sockets, presses again, engine       *)
(* restarts and handlers that break, by the request-key rule of            *)
(* docs/adr/2026-11-09-one-request-key-per-user-intent.md (with its        *)
(* 2026-11-19 amendment), which this model checks.                        *)
(*                                                                         *)
(* The window sends a press under the key it holds for that intent         *)
(* (RequestKeys.keyFor, desktop/src/shared/request-keys.ts). An answer     *)
(* lost with its socket keeps the key (lost), and once connected again the *)
(* window asks whether it landed (EngineClient.askLost, request.status).   *)
(* The engine (atlas/api/request_keys.py, answer_once) joins a key already *)
(* going, answers a key it accepted before from what it kept or the store, *)
(* and otherwise accepts it in the store before carrying it out.           *)
(*                                                                         *)
(* A socket the window gave up on (its check unanswered within seconds)    *)
(* may still be open on the engine's side, and the engine may still read a *)
(* press sent on it: TCP delivers it late, after the window's new socket   *)
(* asked about it. Frames on one socket arrive in order.                   *)
(*                                                                         *)
(* A chat message goes the same way: under its intent's key as its id     *)
(* (submitOnce in desktop/src/renderer/store/sent-once.ts), asked about    *)
(* with prompt.status, which the window hears as NeverReceived.            *)
(*                                                                         *)
(* Left out: a new chat's session.create, sent again under one key until   *)
(* answered or the user stops it (openedChat). The engine opens the chat   *)
(* that key names (NAMED_BY_THEIR_KEY) and stores nothing for it, so no    *)
(* step here models it.                                                    *)
(*                                                                         *)
(* One intent: the user presses until told it is done. Its method either   *)
(* runs once, or ends the same however often it runs (again:               *)
(* RUN_AGAIN_WHEN_UNKNOWN).                                                *)
(***************************************************************************)
EXTENDS Naturals, Sequences, FiniteSets

CONSTANTS
    MaxKeys,        \* keys the window can make for the intent, numbered in order of making
    MaxSockets,
    MaxPresses,
    MaxRestarts,
    NoKey

VARIABLES
    sock,       \* the window's socket: 1..MaxSockets
    open,       \* the window's socket is open
    closed,     \* the sockets the engine closed
    toEngine,   \* frames on each socket to the engine, oldest first
    toWindow,   \* answers on each socket to the window, oldest first
    key,        \* the key the window holds for the intent, or NoKey
    made,       \* how many keys the window has made
    lost,       \* the key's answer was lost: asked about once connected again
    pending,    \* keys of the presses sent on the window's socket awaiting their answer
    presses,
    done,       \* the window was told the press is done (or was done before)
    going,      \* each key's RequestsGoing entry: none, starting, accepted, ran
    waiters,    \* each key: the sockets whose press or status waits for it to end
    statusWaiters,
    stored,     \* answered_requests: none, accepted (outcome unknown), done, refused
    kept,       \* RequestsGoing._answers: the first answer is kept
    ran,        \* how many times each key's work ran
    restarts,
    again,      \* the intent's method ends the same however often it runs
    cutOff,     \* how many runs that ran ended with no answer stored (a restart, a break)
    reruns      \* the keys going again over an outcome that was unknown

vars == <<sock, open, closed, toEngine, toWindow, key, made, lost, pending, presses, done,
          going, waiters, statusWaiters, stored, kept, ran, restarts, again, cutOff, reruns>>

Sockets == 1..MaxSockets
Keys == 1..MaxKeys
ToEngine == {[type |-> t, key |-> k] : t \in {"press", "status"}, k \in Keys}
Replies == {"first", "unknown", "already", "refused", "broke", "not_received", "status_done",
            "status_unknown", "status_refused"}
ToWindow == {[reply |-> r, key |-> k] : r \in Replies, k \in Keys}

TypeOK ==
    /\ sock \in Sockets /\ open \in BOOLEAN /\ closed \in SUBSET Sockets
    /\ toEngine \in [Sockets -> Seq(ToEngine)]
    /\ toWindow \in [Sockets -> Seq(ToWindow)]
    /\ key \in Keys \cup {NoKey} /\ made \in 0..MaxKeys
    /\ lost \in BOOLEAN /\ pending \in SUBSET Keys
    /\ presses \in 0..MaxPresses /\ done \in BOOLEAN
    /\ going \in [Keys -> {"none", "starting", "accepted", "ran"}]
    /\ waiters \in [Keys -> SUBSET Sockets]
    /\ statusWaiters \in [Keys -> SUBSET Sockets]
    /\ stored \in [Keys -> {"none", "accepted", "done", "refused"}]
    /\ kept \in [Keys -> BOOLEAN]
    /\ ran \in [Keys -> 0..MaxPresses]
    /\ restarts \in 0..MaxRestarts
    /\ again \in BOOLEAN /\ cutOff \in 0..MaxPresses /\ reruns \in SUBSET Keys

Init ==
    /\ sock = 1 /\ open = TRUE /\ closed = {}
    /\ toEngine = [s \in Sockets |-> <<>>] /\ toWindow = [s \in Sockets |-> <<>>]
    /\ key = NoKey /\ made = 0 /\ lost = FALSE /\ pending = {}
    /\ presses = 0 /\ done = FALSE
    /\ going = [k \in Keys |-> "none"]
    /\ waiters = [k \in Keys |-> {}] /\ statusWaiters = [k \in Keys |-> {}]
    /\ stored = [k \in Keys |-> "none"] /\ kept = [k \in Keys |-> FALSE]
    /\ ran = [k \in Keys |-> 0] /\ restarts = 0
    /\ again \in BOOLEAN /\ cutOff = 0 /\ reruns = {}

Engine == <<closed, going, waiters, statusWaiters, stored, kept, ran, restarts, again, cutOff,
            reruns>>

Reply(s, r, k) ==
    IF s \in closed THEN toWindow ELSE [toWindow EXCEPT ![s] = Append(@, [reply |-> r, key |-> k])]

(* Every press and status waiting on key k told how it ended: a press `r`, a status `st`. *)
Told(k, r, st) ==
    [s \in Sockets |->
        IF s \in closed THEN toWindow[s]
        ELSE toWindow[s]
             \o (IF s \in waiters[k] THEN <<[reply |-> r, key |-> k]>> ELSE <<>>)
             \o (IF s \in statusWaiters[k] THEN <<[reply |-> st, key |-> k]>> ELSE <<>>)]

(* EngineClient.command: the user presses; the window sends the press under the intent's key. *)
(* A press made before a start's first socket opens waits for it (FirstOpen.wait) and is     *)
(* pressed then, its key taken only then; one refused there (10 s passed, the user signed    *)
(* out or cancelled it) never took a key or left the window, so it is no Press at all.       *)
Press ==
    /\ open /\ ~done /\ presses < MaxPresses
    /\ key # NoKey \/ made < MaxKeys
    /\ LET k == IF key # NoKey THEN key ELSE made + 1
       IN /\ key' = k
          /\ made' = IF key # NoKey THEN made ELSE made + 1
          /\ toEngine' = [toEngine EXCEPT ![sock] = Append(@, [type |-> "press", key |-> k])]
          /\ pending' = pending \cup {k}
    /\ presses' = presses + 1
    /\ UNCHANGED <<sock, open, toWindow, lost, done>>
    /\ UNCHANGED Engine

(* The window gives up on its socket: an answer it waits for is lost (RequestKeys.lost). *)
GiveUp ==
    /\ open
    /\ open' = FALSE
    /\ lost' = (lost \/ key \in pending)
    /\ pending' = {}
    /\ UNCHANGED <<sock, closed, toEngine, toWindow, key, made, presses, done>>
    /\ UNCHANGED Engine

(* EngineClient.opened: a new socket, then askLost. *)
Reconnect ==
    /\ ~open /\ sock < MaxSockets
    /\ sock' = sock + 1 /\ open' = TRUE
    /\ toEngine' = IF lost /\ key # NoKey
                   THEN [toEngine EXCEPT ![sock + 1] = <<[type |-> "status", key |-> key]>>]
                   ELSE toEngine
    /\ UNCHANGED <<closed, toWindow, key, made, lost, pending, presses, done>>
    /\ UNCHANGED Engine

(* The window hears an answer on its open socket. *)
Hear ==
    /\ open /\ toWindow[sock] # <<>>
    /\ LET a == Head(toWindow[sock]) IN
         /\ toWindow' = [toWindow EXCEPT ![sock] = Tail(@)]
         /\ pending' = pending \ {a.key}
         /\ IF a.key # key THEN UNCHANGED <<key, lost, done>>
            \* command: an answer (first or already) settles it as done; unknown keeps the key.
            ELSE IF a.reply \in {"first", "already", "status_done"}
            THEN /\ done' = TRUE /\ lost' = FALSE /\ key' = IF a.reply = "first" THEN NoKey ELSE key
            ELSE IF a.reply \in {"unknown", "status_unknown"}
            THEN /\ lost' = FALSE /\ UNCHANGED <<key, done>>
            \* command: a refusal lets the key go; so does one that broke, but for a method the
            \* engine runs again (RUN_AGAIN_WHEN_UNKNOWN, command's runsAgain), whose key stays,
            \* as it does for one that ended not finished (NOT_FINISHED, "broke" here too).
            ELSE IF a.reply \in {"refused", "status_refused"} \/ (a.reply = "broke" /\ ~again)
            THEN /\ key' = NoKey /\ lost' = FALSE /\ UNCHANGED done
            \* askLost: not_received keeps the key for its hold (RequestKeys.unreceived): the
            \* press may still reach the engine on the socket the window gave up on.
            ELSE /\ lost' = FALSE /\ UNCHANGED <<key, done>>
    /\ UNCHANGED <<sock, open, toEngine, made, presses>>
    /\ UNCHANGED Engine

(* The engine reads the next frame on a socket it hasn't closed (answer_once, status). A  *)
(* press of a key accepted before is answered from what was kept or stored, but one whose *)
(* method runs again (_runs_again) and whose outcome is unknown starts again.             *)
Read(s) ==
    /\ s \notin closed /\ toEngine[s] # <<>>
    /\ toEngine' = [toEngine EXCEPT ![s] = Tail(@)]
    /\ LET f == Head(toEngine[s]) k == f.key IN
       IF f.type = "press" THEN
         IF going[k] # "none" THEN
           /\ waiters' = [waiters EXCEPT ![k] = @ \cup {s}]
           /\ UNCHANGED <<toWindow, going, statusWaiters, stored, kept, reruns>>
         ELSE IF stored[k] # "none" /\ ~(again /\ stored[k] = "accepted") THEN
           /\ toWindow' = Reply(s, CASE kept[k] -> "first"
                                     [] stored[k] = "accepted" -> "unknown"
                                     [] stored[k] = "refused" -> "refused"
                                     [] OTHER -> "already", k)
           /\ UNCHANGED <<going, waiters, statusWaiters, stored, kept, reruns>>
         ELSE
           /\ going' = [going EXCEPT ![k] = "starting"]
           /\ waiters' = [waiters EXCEPT ![k] = {s}]
           /\ reruns' = IF stored[k] = "accepted" THEN reruns \cup {k} ELSE reruns
           /\ UNCHANGED <<toWindow, statusWaiters, stored, kept>>
       ELSE
         IF going[k] # "none" THEN
           /\ statusWaiters' = [statusWaiters EXCEPT ![k] = @ \cup {s}]
           /\ UNCHANGED <<toWindow, going, waiters, stored, kept, reruns>>
         ELSE
           /\ toWindow' = Reply(s, CASE stored[k] = "none" -> "not_received"
                                     [] stored[k] = "accepted" -> "status_unknown"
                                     [] stored[k] = "refused" -> "status_refused"
                                     [] OTHER -> "status_done", k)
           /\ UNCHANGED <<going, waiters, statusWaiters, stored, kept, reruns>>
    /\ UNCHANGED <<sock, open, closed, key, made, lost, pending, presses, done, ran, restarts>>
    /\ UNCHANGED <<again, cutOff>>

(* carried_out: accepted in the store before it runs. *)
Accept(k) ==
    /\ going[k] = "starting"
    /\ going' = [going EXCEPT ![k] = "accepted"]
    /\ stored' = [stored EXCEPT ![k] = "accepted"]
    /\ UNCHANGED <<sock, open, closed, toEngine, toWindow, key, made, lost, pending, presses,
                   done, waiters, statusWaiters, kept, ran, restarts>>
    /\ UNCHANGED <<again, cutOff, reruns>>

Run(k) ==
    /\ going[k] = "accepted"
    /\ going' = [going EXCEPT ![k] = "ran"]
    /\ ran' = [ran EXCEPT ![k] = @ + 1]
    /\ UNCHANGED <<sock, open, closed, toEngine, toWindow, key, made, lost, pending, presses,
                   done, waiters, statusWaiters, stored, kept, restarts>>
    /\ UNCHANGED <<again, cutOff, reruns>>

(* Its answer stored and kept, and given to every press and status that waited for it. *)
Finish(k) ==
    /\ going[k] = "ran"
    /\ going' = [going EXCEPT ![k] = "none"]
    /\ stored' = [stored EXCEPT ![k] = "done"]
    /\ kept' = [kept EXCEPT ![k] = TRUE]
    /\ toWindow' = Told(k, "first", "status_done")
    /\ waiters' = [waiters EXCEPT ![k] = {}]
    /\ statusWaiters' = [statusWaiters EXCEPT ![k] = {}]
    /\ reruns' = reruns \ {k}
    /\ UNCHANGED <<sock, open, closed, toEngine, key, made, lost, pending, presses, done, ran,
                   restarts>>
    /\ UNCHANGED <<again, cutOff>>

(* The handler turns it down before it runs (an RpcError such as NOTHING_CHANGED): stored as   *)
(* refused, nothing changed; but a run again stays unknown, as the run before it may have.     *)
Refuse(k) ==
    /\ going[k] = "accepted"
    /\ going' = [going EXCEPT ![k] = "none"]
    /\ IF k \in reruns
       THEN /\ toWindow' = Told(k, "unknown", "status_unknown")
            /\ UNCHANGED stored
       ELSE /\ toWindow' = Told(k, "refused", "status_refused")
            /\ stored' = [stored EXCEPT ![k] = "refused"]
    /\ waiters' = [waiters EXCEPT ![k] = {}]
    /\ statusWaiters' = [statusWaiters EXCEPT ![k] = {}]
    /\ reruns' = reruns \ {k}
    /\ UNCHANGED <<sock, open, closed, toEngine, key, made, lost, pending, presses, done, kept,
                   ran, restarts, again, cutOff>>

(* The handler raises (-32603), or a method that runs again ends not finished (NOT_FINISHED, *)
(* Forget everything saying what it left), which answer_once counts as a break. One that     *)
(* runs again stays unknown, whether or not it ran, and may run again with no restart. Any   *)
(* other is stored refused: that rule takes a handler that raised for one that changed       *)
(* nothing, so here one breaks only before it ran.                                           *)
Break(k) ==
    /\ IF again THEN going[k] \in {"accepted", "ran"} ELSE going[k] = "accepted"
    /\ going' = [going EXCEPT ![k] = "none"]
    /\ IF again
       THEN /\ toWindow' = Told(k, "broke", "status_unknown")
            /\ cutOff' = cutOff + (IF going[k] = "ran" THEN 1 ELSE 0)
            /\ UNCHANGED stored
       ELSE /\ toWindow' = Told(k, "broke", "status_refused")
            /\ stored' = [stored EXCEPT ![k] = "refused"]
            /\ UNCHANGED cutOff
    /\ waiters' = [waiters EXCEPT ![k] = {}]
    /\ statusWaiters' = [statusWaiters EXCEPT ![k] = {}]
    /\ reruns' = reruns \ {k}
    /\ UNCHANGED <<sock, open, closed, toEngine, key, made, lost, pending, presses, done, kept,
                   ran, restarts, again>>

(* The engine notices a socket the window gave up on and closes it; what was on it is lost. *)
CloseOld(s) ==
    /\ s \notin closed /\ (s < sock \/ (s = sock /\ ~open))
    /\ closed' = closed \cup {s}
    /\ toEngine' = [toEngine EXCEPT ![s] = <<>>]
    /\ toWindow' = [toWindow EXCEPT ![s] = <<>>]
    /\ UNCHANGED <<sock, open, key, made, lost, pending, presses, done, going, waiters,
                   statusWaiters, stored, kept, ran, restarts>>
    /\ UNCHANGED <<again, cutOff, reruns>>

(* A restart: every socket closes, work going stops, the store stays. *)
Restart ==
    /\ restarts < MaxRestarts
    /\ restarts' = restarts + 1
    /\ closed' = closed \cup 1..sock
    /\ toEngine' = [s \in Sockets |-> <<>>]
    /\ toWindow' = [s \in Sockets |-> <<>>]
    /\ going' = [k \in Keys |-> "none"]
    /\ waiters' = [k \in Keys |-> {}]
    /\ statusWaiters' = [k \in Keys |-> {}]
    /\ kept' = [k \in Keys |-> FALSE]
    /\ open' = FALSE
    /\ lost' = (lost \/ key \in pending)
    /\ pending' = {}
    /\ UNCHANGED <<sock, key, made, presses, done, stored, ran>>
    /\ cutOff' = cutOff + Cardinality({k \in Keys : going[k] = "ran"})
    /\ reruns' = {}
    /\ UNCHANGED again

Next ==
    \/ Press \/ GiveUp \/ Reconnect \/ Hear \/ Restart
    \/ \E s \in Sockets : Read(s) \/ CloseOld(s)
    \/ \E k \in Keys : Accept(k) \/ Run(k) \/ Finish(k) \/ Refuse(k) \/ Break(k)

WorkStep(k) == Accept(k) \/ Run(k) \/ Finish(k) \/ Refuse(k) \/ Break(k)

Fair ==
    /\ WF_vars(Reconnect)
    /\ WF_vars(Hear)
    /\ \A s \in Sockets : WF_vars(Read(s))
    /\ \A k \in Keys : WF_vars(WorkStep(k))

Spec == Init /\ [][Next]_vars /\ Fair

(* Liveness: every in-flight request settles, and every lost key is resolved once a socket
   reconnects (unless all sockets are exhausted while disconnected). *)
InFlightRequestSettles == \A k \in Keys : (going[k] # "none") ~> (going[k] = "none")

LostKeyResolved == lost ~> (~lost \/ (~open /\ sock = MaxSockets))

(* The user's one intent runs at most once, under whichever keys it went; one whose method    *)
(* ends the same however often it runs, once more for each run that ran and ended with no     *)
(* answer stored.                                                                            *)
RunsOnce ==
    \A j, k \in Keys :
        ran[j] + (IF j = k THEN 0 ELSE ran[k]) <= 1 + (IF again THEN cutOff ELSE 0)

(* Nothing runs under a key once its answer was stored. *)
NothingRunsOnceAnswered == \A k \in Keys : stored[k] \in {"done", "refused"} => going[k] = "none"

(* A key is stored as turned down (nothing changed) only when nothing ran under it. *)
RefusedOnlyWhenNothingRan == \A k \in Keys : stored[k] = "refused" => ran[k] = 0

(* The window is told it is done only when it ran. *)
ToldTruly == done => \E k \in Keys : ran[k] >= 1
=============================================================================
