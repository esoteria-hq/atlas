----------------------------- MODULE ChatEvents -----------------------------
(***************************************************************************)
(* A window shows a chat's events once and in order, through dropped       *)
(* sockets, catch-ups and engine restarts.                                 *)
(*                                                                         *)
(* The engine numbers each event of a session one past the last            *)
(* (LiveSession._send, atlas/api/live_sessions.py) and keeps the latest    *)
(* for replay (RecentEvents, atlas/api/event_buffers.py). It sends an      *)
(* event to every socket attached to the session; a card's events and a    *)
(* title also go to every socket connected to the profile                  *)
(* (_TO_EVERY_CLIENT), attached or not. The window follows the session     *)
(* (desktop/src/shared/followed-sessions.ts): after a reconnect it asks    *)
(* for what it missed (session.events.since), and the engine attaches the  *)
(* socket and reads the missed events in one step and queues the answer    *)
(* (atlas/api/session_follow.py), on the same outbox as the live events,   *)
(* so they reach the window in the order they were queued. A catch-up the  *)
(* buffer no longer reaches is answered truncated and the window reloads   *)
(* the chat. A restart keeps the numbering (atlas/store/event_numbers.py)  *)
(* but none of the buffer.                                                 *)
(*                                                                         *)
(* One window, one session: each window has its own client, socket and     *)
(* cursor, so more windows only repeat this one.                           *)
(***************************************************************************)
EXTENDS Naturals, Sequences, FiniteSets

CONSTANTS
    MaxEvents,      \* events the session publishes
    Replay,         \* events RecentEvents keeps
    MaxDrops,
    MaxRestarts,
    NoAsk

VARIABLES
    latest,     \* LiveSession._latest_seq
    dropped,    \* RecentEvents._dropped_through: every event up to here may be gone
    up,         \* the window's socket is open, and connected to the profile
    attached,   \* the socket is attached to the session
    wire,       \* frames queued to the socket, oldest first
    asking,     \* the last_seen of the window's catch-up in flight, or NoAsk
    cursor,     \* the window's cursor: the events it has shown run through here
    shown,      \* the events the window has shown
    held,       \* events that came ahead of the cursor, kept until it reaches them
    twice,      \* the window showed an event a second time
    drops,
    restarts

vars == <<latest, dropped, up, attached, wire, asking, cursor, shown, held, twice, drops,
          restarts>>

Seqs == 0..MaxEvents
Event(n) == [type |-> "event", seq |-> n]
Answer(events, through, truncated) ==
    [type |-> "replay", events |-> events, through |-> through, truncated |-> truncated]
Frames == {Event(n) : n \in 1..MaxEvents}
          \cup {Answer(e, t, b) : e \in SUBSET (1..MaxEvents), t \in Seqs, b \in BOOLEAN}

TypeOK ==
    /\ latest \in Seqs /\ dropped \in Seqs /\ cursor \in Seqs
    /\ up \in BOOLEAN /\ attached \in BOOLEAN /\ twice \in BOOLEAN
    /\ wire \in Seq(Frames)
    /\ asking \in Seqs \cup {NoAsk}
    /\ shown \in SUBSET (1..MaxEvents)
    /\ held \in SUBSET (1..MaxEvents)
    /\ drops \in 0..MaxDrops /\ restarts \in 0..MaxRestarts

Max(a, b) == IF a > b THEN a ELSE b

(* How far the window can show from cursor c with events h to hand. *)
Reach(c, h) == CHOOSE m \in c..MaxEvents : (\A k \in (c + 1)..m : k \in h) /\ (m + 1) \notin h

(* FollowedSessions.take: the window takes events, each shown once its turn comes. *)
Take(events) ==
    LET ready == (held \cup events) \ (1..cursor)
        through == Reach(cursor, ready)
        now == (cursor + 1)..through
    IN /\ shown' = shown \cup now
       /\ twice' = (twice \/ now \cap shown # {})
       /\ cursor' = through
       /\ held' = {k \in ready : k > through}

(* A truncated catch-up: the window follows from the engine's latest and reloads the chat
   (session.resume, then session.history), so it shows every event through it. *)
Reload(through) ==
    LET c == Max(cursor, through)
    IN /\ cursor' = c
       /\ shown' = 1..c
       /\ twice' = twice
       /\ held' = {k \in held : k > c}

Init ==
    /\ latest = 0 /\ dropped = 0
    /\ up = TRUE /\ attached = TRUE   \* session.create attached the socket
    /\ wire = <<>> /\ asking = NoAsk
    /\ cursor = 0 /\ shown = {} /\ held = {} /\ twice = FALSE
    /\ drops = 0 /\ restarts = 0

(* LiveSession._send. everyone: an approval card's events or a title (_TO_EVERY_CLIENT). *)
Publish(everyone) ==
    /\ latest < MaxEvents
    /\ latest' = latest + 1
    /\ dropped' = Max(dropped, latest + 1 - Replay)
    /\ wire' = IF up /\ (attached \/ everyone) THEN Append(wire, Event(latest + 1)) ELSE wire
    /\ UNCHANGED <<up, attached, asking, cursor, shown, held, twice, drops, restarts>>

(* RecentEvents.since: the kept events after last_seen, or none (truncated) when the buffer no
   longer reaches back to it. *)
Since(lastSeen) ==
    IF dropped <= lastSeen /\ lastSeen <= latest
    THEN Answer({k \in (lastSeen + 1)..latest : k > dropped}, latest, FALSE)
    ELSE Answer({}, latest, TRUE)

(* _session_events_since: attached in the same step the missed events are read. *)
AnswerCatchUp ==
    /\ up /\ asking # NoAsk
    /\ attached' = TRUE
    /\ wire' = Append(wire, Since(asking))
    /\ asking' = NoAsk
    /\ UNCHANGED <<latest, dropped, up, cursor, shown, held, twice, drops, restarts>>

(* The window reads the next frame. *)
Receive ==
    /\ wire # <<>>
    /\ wire' = Tail(wire)
    /\ LET f == Head(wire) IN
         IF f.type = "event" THEN Take({f.seq})
         ELSE IF f.truncated THEN Reload(f.through)
         ELSE Take(f.events)
    /\ UNCHANGED <<latest, dropped, up, attached, asking, drops, restarts>>

Down ==
    /\ up' = FALSE /\ attached' = FALSE /\ wire' = <<>> /\ asking' = NoAsk

(* The socket drops; what was queued to it is lost. *)
Drop ==
    /\ up /\ drops < MaxDrops
    /\ Down
    /\ drops' = drops + 1
    /\ UNCHANGED <<latest, dropped, cursor, shown, held, twice, restarts>>

(* The engine restarts: the numbering goes on, the buffer starts empty. *)
Restart ==
    /\ restarts < MaxRestarts
    /\ Down
    /\ dropped' = latest
    /\ restarts' = restarts + 1
    /\ UNCHANGED <<latest, cursor, shown, held, twice, drops>>

(* EngineClient.opened: connected to the profile, then catchUp from the cursor. *)
Connect ==
    /\ ~up
    /\ up' = TRUE
    /\ asking' = cursor
    /\ UNCHANGED <<latest, dropped, attached, wire, cursor, shown, held, twice, drops, restarts>>

Next ==
    \/ \E everyone \in BOOLEAN : Publish(everyone)
    \/ AnswerCatchUp
    \/ Receive
    \/ Drop
    \/ Restart
    \/ Connect

Fair ==
    /\ WF_vars(Connect)
    /\ WF_vars(AnswerCatchUp)
    /\ WF_vars(Receive)

Spec == Init /\ [][Next]_vars /\ Fair

(* Liveness: every published event is eventually shown, and any dropped or catching-up window
   eventually reconnects and drains its wire. *)
PublishedEventuallyShown == \A k \in 1..MaxEvents : (latest >= k) ~> (k \in shown)

WindowCatchesUp == (~up \/ asking # NoAsk \/ wire # <<>>) ~> (up /\ asking = NoAsk /\ wire = <<>>)

(* The window has shown exactly the events through its cursor: none skipped, none ahead. *)
ShownInOrder == shown = 1..cursor

ShownOnce == ~twice

(* A window whose socket is open, with no catch-up going and nothing queued to it, has shown
   every event the session published. *)
CaughtUp == (up /\ asking = NoAsk /\ wire = <<>>) => (cursor = latest /\ held = {})
=============================================================================
