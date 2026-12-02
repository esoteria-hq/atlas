# The engine's services declare what they need, and one owner holds its one-off tasks

Status: accepted (2026-11-09). Amends
[The engine's own work is one list, stopped in reverse](2026-11-06-the-engines-own-work-is-one-list.md)
and builds on [Forget everything holds new work until it has finished](2026-11-09-forget-everything-holds-new-work.md).

The engine's own work was one list (`api/own_work.py`), but what it ran on was not. `create_app`'s
lifespan closed the clients and collaborators by hand after the work, in an order nobody wrote
down: recordings, sessions, the task leases, the agent, Your voice, the desk, the followers, the
providers, the cloud computer, the paid clients, the database. Beside it, about twenty engine files
started tasks of their own with `asyncio.create_task`. Forget everything's pause stopped the loops,
but not these one-off tasks: a meeting recording's transcript, a Rolodex page's overview, the
write-ups being read, a chat's title. Each read the user's data, waited, and could write after the
delete (`.scratch/forget-everything/issues/09-work-outside-the-loops.md`).

Two rules now hold.

**Every service and every piece of the engine's own work is one declared concern, with what it
needs.** `own_work.concerns` lists the services first (the database, the paid clients, the cloud
computer, the providers, the Rolodex's followers, the desk, Your voice's learning, the agent, the
task leases, the sessions, the recording processor, the custom apps' connections, the one-off
tasks), then the work. Each `Concern` names the concerns it `needs`. `engine_work.start_order` puts
each after everything it needs; the list's own order only breaks ties. Starting runs that order and
stopping runs it backwards, so each concern closes before anything it needs. The lifespan now only
starts and stops `EngineWork`. The needs reproduce the old hand order exactly. For example, the
sessions need the task leases, because a chat's run keeps its task's lease while its session
forwards it. So the sessions close first, and the leases are let go only after that. The pass
loop's steps still run in the order they are listed, since that order is what one pass does.
`restart_yield` is now a need too: the loops that stop before the yield waits, and `ready_work`,
need it. They no longer depend on where they sit in the list.

**One-off background tasks have one owner.** `atlas/one_off_tasks.py` holds them by kind
(`OneOffKind`: title, app setup, transcript, overview, write-up reading, documents changed, page
drawing, card action, reply after run, answer after run). `BackgroundLoops` owns one (`one_offs`),
and so it is one of the services. Forget everything's pause cancels each one-off task whose kind
reads, waits and writes, along with the loops. One started while the pause holds is cancelled
before it begins. The work that must still happen (a transcript, a title, the write-ups, an app's
setup) gives an `again`, which is called once Forget everything has finished, so it reads what is
left. Four kinds keep going (`GOES_ON_THROUGH_FORGET`). A reply or an answer waiting for a run to
end only waits, and the run it starts next waits on Forget everything's hold. A file's pages being
drawn read and keep only the user's files, which Forget everything keeps, so a preview open
meanwhile still gets them. A card's action is what the user decided, and cutting it off partway
could leave their app half changed or a send unknown. But its call through the tools can write
what Forget everything deletes (a held Rolodex write), so that call runs inside
`OneOffTasks.writing`: Forget everything waits for each such write going to end before its first
delete step, within the same `STOPS_WITHIN` the loops get, and one still going after that fails
Forget everything before it deletes anything. A write that would begin while Forget everything
runs writes nothing then: it waits for Forget everything to finish, or be refused, and begins
again, so the user's approval isn't lost and the card ends as it would have. Its card is read
again first, and one that went with what Forget everything deleted (its chat, a Wake-up's) is not
carried out. A CRM change keeps its Rolodex page in step outside `writing`, which is safe because
the page's rewrite refuses a page that is gone. Only the write is waited for, never the rest of
its task: an Allow carried on once the run that made the card ends (a run Forget everything
itself stops), a send waiting out a rate limit, a later look at whether a send went. Waiting on
those would hold Forget everything for `STOPS_WITHIN` and then refuse it. The engine's stop
cancels them all.

**The boundary is enforced.** `scripts/check_background_tasks.py`, run by
`scripts/check python-static`, fails any `create_task`, `ensure_future`, `run_coroutine_threadsafe`
or `TaskGroup` in `atlas/` outside the two owners, and its error names the fix. Its `EXCEPTIONS`
are listed in one place, each with why it needs no owner:

- races and fan-outs the caller awaits before it returns;
- one socket's pumps;
- the run a session forwards;
- work handed to a loop's pass;
- the cloud computer's wake;
- Your voice's learning, which starts on a worker thread and is stopped by Forget everything
  itself;
- the gateway, which is its own process.

Each exception names its function and how many tasks it starts, so a second start added inside
an excused function fails, and so does an exception whose call is gone. An import that renames
one of these calls fails too, since each call under its new name would read as any other. The
coverage test of Forget everything now has a
recording's transcript in flight. It fails when that task is started outside the owner.

## Considered options

- **Declare the start order as a second list.** Rejected: the order would again be a position in a
  list, and a new service would need a place in two lists.
- **Keep the services outside the concern list, closed by the lifespan.** Rejected: the order
  between them was real but nowhere written, and a new client had nowhere to declare it.
- **Find the owner through the running event loop, with no handle passed in.** Rejected: hidden
  state, and two engines on one loop in tests would share it. The owner is handed in where it is
  used (`ApprovalDesk`, `RecordingProcessor`, `InstantSources`, `WriteUpReader`, `Agent`,
  `office_pages.pages`), or reached through the connection's `loops` or the agent.
- **A ruff banned-api rule, as for the clock.** Rejected: `loop.create_task` is a method on an
  object, which ruff's banned-api can't see, and per-line suppressions would scatter the
  exceptions' reasons.

## Consequences

- A new client or service is one `Concern` in `_services`, with its `needs` and its close. A new
  one-off task is a `spawn` with a kind, and a new kind is a line in `OneOffKind`. A new kind is
  stopped by Forget everything unless it goes in `GOES_ON_THROUGH_FORGET`.
- A one-off task Forget everything cuts off without an `again` is dropped. A page's overview is
  asked for again by the page's next read. The Mac's documents are asked about again next hour.
- `tests/api/test_own_work.py` checks that every concern closes before what it needs, and that the
  same holds with the list reversed. `tests/api/test_engine_services.py` checks that the engine
  starts and closes every declared concern.
