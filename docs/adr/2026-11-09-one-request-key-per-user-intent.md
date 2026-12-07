# One request key per user intent: a change the desktop asks for runs once

Status: accepted (2026-11-09).

Every /ws method that changes something carries a **request key**
(`contracts/request_keys.py`, `Keyed`). The desktop's Client makes one key per user intent (the
method and its params) and sends the intent under it; the engine accepts each key once and answers
a repeat with the first answer. One send follows one owned path: the engine stays authoritative,
the Client owns the local replica and its optimistic overlay, a stale attempt loses by its key, and
a reconnect converges instead of sending twice.

## The engine: accepted once, stored first, answered from the store

`ws._answer` hands every keyed request to `request_keys.answer_once`. The key is written to
`answered_requests` before the handler runs, and how it ended (`done` or `refused`) after it.
The same key sent again runs nothing; one still running is waited for. A key sent with other
params, still going or stored, is refused as another request. A key that a restart cut off has
no outcome: sent again it is refused as `OUTCOME_UNKNOWN` ("Atlas stopped before it could say
whether this went through"), never run, since it may have happened. One refused before a restart
is refused again as a refusal (nothing changed), so the desktop lets its key go. Once accepted,
the work runs in a task of its own and finishes even if the socket that asked closes, so a
reconnecting desktop finds it done. `request.status {request_key}` says whether a request
landed (`done`, `refused`, `unknown`, `not_received`), waiting for one still running. A request
with no key runs as it comes.

**What is stored.** Neither the params nor the answer: params carry a pasted API key
(`connection.add_key`, `connect_card.save_key`, `mcp.start`'s token) or the words the user had
Atlas forget (`memory.forget`), and answers carry the user's words (a routine's instruction, a
memory line), while secrets are never put in the database and the rows go into backups. The row
holds an HMAC-SHA256 of the method and params (`fingerprint`), enough to tell the same request
from another, and the outcome. The HMAC is keyed by the profile's own random secret
(`credentials/request-keys.key`), kept with its other local secrets and never in the database:
a plain hash would let anyone holding a backup hash a guessed API key and find its row. The
first answer itself is kept in the engine's memory for fifteen minutes, past the ten a desktop
holds a key: a repeat in that time gets it as it was. A repeat after a restart, or later, is
refused `ALREADY_ANSWERED` ("Atlas already answered this before it restarted, so it won't do it
again"), which the desktop takes as done (below). Chosen over storing each method's id or outcome, which every keyed method
would need its own rule for and a check for each; `tests/api/test_request_keys.py` sends every
keyed method with the same words in every field and in its answer and fails if the table holds
them.

**Forget everything.** It empties each row's fingerprint and the answers kept in memory; a key
sent again after it is refused `ALREADY_ANSWERED` saying it was answered before Forget
everything. `rep.forget`'s own answer is kept after it, so a Forget everything whose answer was
lost, sent again, gets that answer rather than being told it was forgotten. While it runs, a
new key waits to be accepted until it ends, as other new work waits
(`docs/adr/2026-11-09-forget-everything-holds-new-work.md`): the handler holds
`RequestsGoing.forgetting` inside that hold, around the forgetting itself, since every keyed
request comes through this process's /ws.

`notification.claim` takes no key. The desktop claims every five seconds, so a key would
write a row each time (about 17,000 a day a window), and it needs none: a claim leases the
notices it answers to that Device for 30 seconds, so a repeat whose answer was lost finds them
leased, gets them once the lease ends, and each is acknowledged by its own id
(`notification.ack`, keyed). The check names it as a lease.

Three methods keep the id of their own they had before, which is written in the same transaction
as the change and so is stronger than a key written beside it: `prompt.submit`
(`client_message_id`, `sent_once.py`), `approval.decide` (`decision_id`, `card_decisions.py`)
and `calendar.create` (`request_id`). `recording.register` is keyed by its recording's id.

## The desktop: one Client command, enforced by type

`EngineClient.once(method, params)` adds the key. `RequestKeys` (`shared/request-keys.ts`)
holds a key from the first send of an intent until its answer comes, and for ten minutes after
an answer that was lost (a dropped connection, no answer in 30 seconds). So:

- a second press while the first is going, a Try again after a lost answer, a reload, or
  another tab sends the same key (the renderer's keys live in `localStorage`), and the engine
  waits for the first or answers as it first did;
- once connected again, the Client asks `request.status` for each lost key instead of sending it
  again: one never received or refused is let go, so pressing again runs it afresh rather than
  repeating a passing failure; one done, or whose outcome is unknown, keeps its key for its
  ten-minute hold, so pressing again then is answered the same instead of doing it twice (a
  Vault entry saved during a freeze, then Save pressed again); after the hold a press is a new
  intent. For either, every page reads again (`onLanded`, wired in `MainWindow`), so what it
  changed shows.
- pressed again after a restart, one done answers `ALREADY_ANSWERED`, which `once` turns into a
  success (`ALREADY_DONE`): the page treats it as done and reads again, rather than saying it
  wasn't saved. Its type says so, so a caller that needs the answer itself (a new chat's id)
  takes it with `answerOf`, which rejects saying Atlas already did it. One cut off answers
  `OUTCOME_UNKNOWN`, which `once` rejects with "Atlas stopped before it could say whether this
  went through. Check before asking again." Both keep the key for its hold, so a third press is
  answered the same.

**Either release order.** The desktop's auto-update and the engine's deploy are separate steps,
and either can go first or be rolled back. On each connection, before the first keyed request,
the Client asks `request.status` once: an engine from before keys has no such method, and
`once` then sends no key (the request runs as before keys, and a lost answer is not asked
about). A probe that fails any other way (no answer in time) leaves it unknown: the request
waiting on it fails, and the next asks again. An engine with keys takes a request without one, from a desktop built before them.

An intent made of several requests is one `engine.command(name, params, run)`, its steps sent
`under` its key (a background ask: its chat and its message). Only the command's own end is the
intent done: a step done before a restart, its answer gone, fails the command
(`STEP_ANSWER_GONE`) and lets its key go, never answered as done, since the steps after it need
its answer. So a step must be one a repeat can go on from: `session.create` under a key makes the
chat that key names, the same each time, never kept or answered from the store
(`request_keys.NAMED_BY_THEIR_KEY`), and the message goes under its own id in that chat. A
background ask whose chat was made before a restart lost its answer, pressed again, goes on in
that chat and its message runs once, rather than being told it was done with no message sent.
A request that makes something
new each call and is never asked about again goes `fresh`, a key of its own (a new chat for a
first message, whose message has its own id). A command that makes something new
on each press can say a quick second press is the same press (`repeatMs`); a plain `once` does
not, so a switch turned on, off and on again runs all three.

`EngineClient.request` takes only methods without a key: passing a keyed method fails type
checking with words naming the fix ("… changes something: send it with engine.once(…)"). On the
engine side, `tests/api/test_every_change_carries_a_request_key.py` fails a method that is
neither keyed, nor a read it names, nor one of the own-key methods, with the fix in its message.

## Considered

- **Resending after a reconnect, relying on the engine's dedupe.** Simpler, but it runs a
  request the user may have given up on, late. Asking first lets the page decide.
- **A key per call, not per intent.** It stops a resend of the same frame but not a second press
  or a Try again, which were the duplicates found.
- **A flag on each `MethodContract`.** The key is a field of the params, so the TypeScript types
  carry it and the desktop's type rule can read it.

## Consequences

- No release order: against an engine from before keys the desktop sends none, and its second
  press or Try again can run twice, as before keys.
- Every keyed request writes one row; rows older than a day go as new ones are accepted, and
  Forget everything empties their fingerprints (`answered_requests.FORGETTING`).
- A repeat after a restart gets "already answered", not the first answer: the page reads again
  instead, and a caller that needs the answer says Atlas already did it.
- Losing `credentials/request-keys.key` changes every fingerprint: a key sent again is then
  refused as another request rather than run, which is safe.
- Duplicates the engine makes on its own (a model's repeated words across a yielded run, a
  checked send declared failed too early, two Wake-ups for one Slack message) are not requests
  from the desktop; they are tracked in `.scratch/one-send-one-key/`.

## Amended 2026-11-19: a request that breaks, and Forget everything run again

A request whose handler breaks (fails with an internal error rather than answering or turning it
down) is answered as an internal error and kept as turned down, as before: the desktop lets its
key go, and the rule takes a request that broke for one that changed nothing. Only the handler
breaking counts: a failure after it returned (its answer can't be sent) leaves the outcome
unknown, as a restart does.

Forget everything is the exception. It can break after it deleted some chats (ESO-213), and
running it again ends the same as running it once, so its unknown outcome is no reason to refuse
it. For it alone:

- one that broke keeps its outcome unknown, and the desktop keeps its key on that answer, so
  pressing again sends the same key;
- sent again under its key while its outcome is unknown, cut off by a restart or broken, it runs
  again to its end instead of being refused as one that may have happened; once its outcome is
  kept it never runs again;
- a run again that it turns down before it begins (already running, work that wouldn't stop,
  memory it can't read) keeps the outcome unknown and is answered as unknown, since the run
  before it may have deleted some. Only a first run turned down is kept as turned down;
- one that ends not finished (`NOT_FINISHED`, from 2026-12-07: a plan's account for Atlas alone
  not signed out, a folder that won't delete, old copies left on the disk) counts as one that
  broke, for its key and the desktop's, but answers in words that say what is left, which the app
  shows as they are (docs/adr/2026-12-07-atlas-names-the-account-its-plan-runs-on.md).

The request-keys model (`formal/request_keys`) checks this: nothing runs under a key once its
outcome is kept, a key is kept as turned down only when nothing ran under it, and Forget
everything runs once more only for each run that ran and ended with no outcome kept.
