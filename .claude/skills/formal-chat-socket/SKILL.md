---
name: formal-chat-socket
description: "Check a change to how a window follows a chat's events or how a press runs once against the TLA+ models in formal/chat_events and formal/request_keys. Use when `scripts/formal.py covers` names followed-sessions.ts, the EngineClient's catch-up or lost-request code, request-keys.ts, sent-once.ts, session_follow.py, event_buffers.py, live_sessions.py's sending or request_keys.py, or when asked whether a window can miss, repeat or reorder an event, or a press run twice."
---

# The chat socket models

Two models of the socket between a window and the engine, through dropped sockets, reconnects
and restarts.

**`formal/chat_events/ChatEvents.tla`**: a window shows a chat's events once and in order. The
engine numbers each event and keeps the latest for replay. It sends an event to the sockets
attached to the chat, and a card's events and a title to every socket of the profile. After a
reconnect the window catches up (`session.events.since`), and an event that comes ahead of its
cursor waits in `FollowedSessions` until the catch-up brings the ones before it.

- **ShownInOrder**: the window has shown exactly the events through its cursor.
- **ShownOnce**: no event is shown twice.
- **CaughtUp**: an open socket with no catch-up going and nothing queued has shown every event.

**`formal/request_keys/RequestKeys.tla`**: a press runs once, by the rule of
`docs/adr/2026-11-09-one-request-key-per-user-intent.md` and its 2026-11-19 amendment (a method
that runs again when its outcome is unknown, `again`; a handler that turns a request down or
breaks). The window sends a press under its intent's key; the engine joins a key going, answers
one accepted before, and accepts a new one in the store before running it. A socket the window
gave up on may still bring a press to the engine later, after the window's new socket asked about
it (`request.status`). A chat message goes the same way: its id is its intent's key, and
`prompt.status` saying it never arrived (`NeverReceived`) keeps the key, so the message sent again
goes under the same id.

- **RunsOnce**: the user's one intent runs at most once, under whichever keys it went; one whose
  method runs again, once more for each run that ran and ended with no answer stored.
- **NothingRunsOnceAnswered**: nothing runs under a key once its answer was stored.
- **RefusedOnlyWhenNothingRan**: a key is stored as turned down only when nothing ran under it.
- **ToldTruly**: the window is told it is done only when it ran.

## Does the change touch it

`covers.json` in each folder lists the code its model describes. `scripts/formal.py covers` (in
`python-static` and the pre-push check) fails when any of it changed since `sync`. A new event
sent to every socket (`_TO_EVERY_CLIENT`), a new way a socket attaches to a chat, or a new path
that sends a keyed request or lets a key go touches it too.

## Run it

```
uv run python scripts/formal.py check chat_events request_keys
bun run --cwd desktop test tests/renderer/engine-connection.test.ts tests/renderer/engine-request-keys.test.ts
```

## Read a violation

Retell TLC's trace as steps the user could see, one line each.

| Model | Action | Code |
|---|---|---|
| chat_events | `Publish(everyone)` | `LiveSession._send`; `everyone` for `_TO_EVERY_CLIENT` |
| chat_events | `Connect` | `EngineClient.opened` then `catchUp` |
| chat_events | `AnswerCatchUp` | `_session_events_since`: attach and read in one step, the answer queued at once (`_answer_into`) |
| chat_events | `Receive` | `EngineClient.dispatch` or `replay`, through `FollowedSessions` |
| chat_events | `Drop`, `Restart` | a lost socket; a restart, whose numbering goes on (`event_numbers`) and whose buffer starts empty |
| request_keys | `Press`, `GiveUp`, `Reconnect`, `Hear` | `EngineClient.command`, a socket given up on (`RequestKeys.lost`), `opened` and `askLost`, an answer heard |
| request_keys | `Read`, `Accept`, `Run`, `Finish` | `answer_once` and `status`; `carried_out`'s accept, `carry_out`, its answer stored and kept |
| request_keys | `Refuse`, `Break` | `carry_out` answering an `RpcError` before it ran; `carry_out` raising `Broke` (`_carried`), its outcome stored by the ADR's rule |
| request_keys | `CloseOld`, `Restart` | the engine closing a socket the window left; a restart, which keeps `answered_requests` |

If a step can't happen in the code, fix the model and say what was wrong. If every step can, it
is a bug: reproduce it in `desktop/tests/renderer/engine-connection.test.ts` (its `Peer` can hold
a catch-up's answer, `slowCatchUp`) or `engine-request-keys.test.ts` (a press held back and
delivered late), fix it, and keep the property.

## Update it

1. Read the change against the actions above. What the code does without an `await` between is
   one action.
2. Change the model to say what the code now does. Change a property only when the promise
   changed on purpose (an ADR says so). Add a break for any new check the code makes.
3. Check both models, commit the code, then `scripts/formal.py covers --update` and commit the
   record on its own, so `sync` names a commit on the branch.

For drift across many commits, use `/maintain-formal-verification-skill`.

## What it leaves out

- More windows: each has its own client, socket and cursor, so one stands for all.
- What a reload shows: the model counts a truncated catch-up's reload as showing every event
  through the engine's latest.
- The ten minutes a key is held and the fifteen an answer is kept: the model has no clock.
- Forget everything's wait before a key is accepted, and a key sent with other params
  (`ANOTHER_REQUEST`).
- A handler that refuses after it ran, and one of a method that doesn't run again breaking after
  it ran: the rule takes both for a request that changed nothing, so the model has them happen
  only before it ran.
- A card's decision: it is checked by its decision id (`card-decision-receipts.ts`), not by
  `request.status`.
