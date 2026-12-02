# One run per Open item at a time

Status: accepted (2026-11-15). Replaces the one-run-per-thread wait of
[Jev's wake starts a Wake-up directly](2026-11-05-jevs-wake-starts-a-wake-up-directly.md) and the
Round's "already being worked on" refusal for running work in
[The round starts Wake-ups](2026-11-05-the-round-starts-wake-ups.md). Ticket 01 of
`.scratch/one-inbox/spec.md`.

Atlas's own work on one Open item runs one task at a time, however it got ready: a new Wake-up
from an app's change, a Round's or tidy-up's start, the user's answer resuming waiting work, or
news carried on to a card. The rule sits at task pickup (`store.open_item_runs`, asked by
`task_recovery._held`): a root task of Atlas's own work waits while another task is at work on
what it works on: its card's Open item, the thread of the change that started it, every item
its work reached and every thread it acted in. A run reaches an item when it reads it, cites it,
writes it, or joins or withdraws one of its cards, or is given it back as the item its new one
already is; it acts in a thread when it drafts, sends or saves a reply there (an email thread, a
Slack thread). A run that reaches an item, or acts in a thread, other work is at work on waits for
that work before it acts. Every change
is admitted at once; none waits before admission any more (`observations.thread_busy` and
`ThreadWaits` are gone). A change whose source an open item already cites (the email thread,
document or record, matched as `open_items._sharing` matches at add time) is that item's from its
admission: its Wake-up's card is written with the item, as a Round's already was.

Why: on 2026-11-14 two Wake-ups each opened an item for one signed order form, because the wait
was per email thread and a run waiting on the user held nothing. One rule at pickup serialises
every way work starts, where each path had its own wait or none. Keys from the card alone left two
holes, seen live the same night: a DocuSign Wake-up that had read Dana's item and withdrew its
draft woke the draft's work while it still ran, since its card had no item yet (runs
`2026-11-14-23-51-35-89384` and `-23-51-44-89437`), and Dana's email and DocuSign's "Completed"
on two threads ran together on one item (`2026-11-14-23-39-18-75358`, `-23-39-42-75671`).
Items alone left a third: two emails about one deal seconds apart, before either run had made an
item, both drafted a reply on Dana's thread at once (`2026-11-15-18-24-28-82129`,
`2026-11-15-19-03-08-69140`: a second apart, and two items for the one deal).

## Decisions inside it

- **A task's keys are its item, its thread and the items it reached, not one or the other.** A
  Wake-up admitted before its item existed keys on its thread until its run reaches an item; a
  Round's start on that item keys on both, so it still waits for the email Wake-up working the
  item's thread. A reached item stays a key of that task (`open_item_touches`), so when it
  carries on later it waits for work on the item too.
- **The run that reaches a held item is the one that waits.** The call naming the item (a tool
  declares the items its calls name, `Effects(open_items=...)`, read once in dispatch) doesn't
  run: the run gives its task back ready at once, its later calls not run, and pickup holds it
  until the other work ends or waits on the user; the call's result tells the model to read the
  item again when it carries on. An item a call gives back without changing anything (the one a
  refused second item already is) counts too: the run waits instead of reading that result. So a
  second email's run waits as soon as it finds the first run's item, before it drafts a second
  reply. A helper never waits (it is its parent's run),
  though what it reaches is its root's.
- **An item made meanwhile is shown before a second one is made.** Two changes about one deal
  seconds apart, on two threads, each find no item when their runs start, and keys can't hold
  what doesn't exist yet. So work Atlas started itself that adds an item is refused, adding
  nothing, while an open item other work made or changed since its root task started is one it
  hasn't seen: it is shown each, to write onto, or to add again naming it in `separate_from`
  (`open_items.MadeMeanwhile`). The refusal names no item, so the run waits for no one until it
  writes onto one. Live run `2026-11-15-20-02-39-56862`: DocuSign's run made an item for the
  Northwind order form a minute before Dana's run, started earlier, made a second.
- **A run carrying on is told what changed.** Its Task note lists what other work changed on
  what it works on since its task began (`changed_meanwhile`): each item written or closed, as
  it reads now, and each card of other work there that asked the user a decision since, with
  what it asks. Live run `2026-11-16-05-31-02-43838`: Dana's run, back from a busy model and
  then held behind DocuSign's, drafted her a reply at once, never having seen the draft
  DocuSign's run had left waiting on her thread. Since its task began, not since its model last
  answered: in run `2026-11-16-07-21-06-10885` Dana's draft came while DocuSign's run worked,
  before its last answer, and that run had not looked.
- **A thread a run acts in is held as its item is.** A reply drafted, sent or saved in a thread
  holds that thread, named as the app's change names it (an email's thread, a Slack thread's
  channel and first message), so the run working the change on that thread and the run drafting
  there never run together, before or after either has an item. A tool declares the thread its
  calls act in (`Effects(in_thread=...)`); dispatch reads it once the call is bound to its
  account, before it runs (`thread_touches`). A new message starts no thread and holds none, nor
  does a text, whose conversations start no Wake-up.
- **At work** means running (in this engine, or on a live lease), or waiting on its own helpers,
  a command or a busy model's retry (`waits.ON_ITS_WAY`, `waits.RESUMING`), each of which carries
  it on by itself. Work waiting on the user, only queued, or left running by an engine that
  stopped holds nothing. A helper never waits: it is its parent's run. A busy model's retry counts
  since `2026-11-15-19-24-34-13717`: DocuSign's draft parked behind Dana's run, then ran while
  Dana's run waited on DeepSeek's retry, and Dana's run, carrying on, drafted over it.
- **A busy model's retry holds until the model answers it** (amended 2026-11-18, ESO-204). When
  the retry comes due its task turns ready, and a ready task held nothing, so the work parked
  behind it, ready since, was picked up first in that same pass and carried on before the retry
  (CI's `assert 4 < 3` in `test_a_run_waiting_on_a_busy_model_still_holds_its_thread`, which
  passed only when it read the requests before the retry landed). A task whose model call failed
  keeps its `task_retries` row until a call succeeds (`task_progress.RETRYING`), and while it
  waits ready with that row it is at work. It never holds another task carrying on a retry, so
  two of them never wait for each other and nothing waits in a circle: every other ready task
  still holds nothing.
- **Never held:** the user's chat and Compose and a discussion of a card. Cards of origin event,
  connection or check carry keys for everything their work reaches.
- **Changes on one deal share its waiting Wake-up** (amended 2026-11-16). An app's change on
  the thread of a Wake-up that still waits to start (ready, no run yet), or on a source of the
  Open item that Wake-up's card belongs to, joins it instead of starting a run of its own
  (`observations.waiting_wake_up`), and its Task note names every change that came with it
  (`task_context._arrived_with`). Before, three emails on one thread ran three Wake-ups one after
  another, the later ones reading a thread the first had read. A Wake-up that started read its
  app once, so a later change still has its own; and only an item that already cites both
  changes' sources joins them, never the Decision model's guess. Each change keeps its own row
  in the Wake-up inbox, ending as the shared work ends.
- **A routine's run is held for what it acts on** (amended 2026-11-16). A saved routine's run
  works unattended as a Wake-up does, so its reply on a thread a Wake-up is working, or its write
  to an item one is working, waits for that work, and a Wake-up for a thread or item the routine's
  run acted on waits for that run (`open_item_runs._HOLDS`). What it only reads holds nothing and
  waits for nothing: a brief or a weekly report reads every Open item, and holding them all would
  stop Atlas's own work for as long as it writes. Its reply beside another card that waits on the
  user still goes by the one-reply rule, not as news for that card.
- **The Round's refusals.** A start for an item whose work is at work on it is admitted and held;
  the judgment refusals stay: closed, paused or stopped, already started this round, a draft
  waiting for the user's yes, the item's work waiting on the user (its card is in front of them),
  and work the Decision model only guessed is about the item, since pickup never holds by a guess.
- **News for a card at work** waits with the run that found it: naming the card's item, that
  run waits for the card's work to end, then joins the card as it would ended work. News a helper
  joins, which never waits, carries on in a follow-up of the card, held at pickup until that work
  ends. Its opening is hidden so it moves after the turn that overtook it
  (`task_openings.moved_after_overtaking`). Withdrawing a card while its work runs is still
  refused.
- **Proactivity off holds** a held Round start as it holds any Wake-up, instead of dropping it; an
  item closed or no longer followed while its start waits ends that start at pickup, saying why.

## Considered options

- **One run per user.** Rejected: one long piece of research would hold a buyer's email.
- **Keep the wait before admission, keyed by item.** Rejected: answers and news resume tasks that
  were admitted long ago, so only pickup sees every path.
- **The Decision model's guessed item as a key.** Rejected: it is a hint the Wake-up checks, and
  a wrong guess would hold unrelated work.
- **Refuse the call and let the model end its turn.** Rejected: the run would go on with other
  calls (a draft among them) beside the work on the item, as the model chose.
- **Reading a thread holds it.** Rejected: research reads wide. In `-82129` Dana's run read six
  threads, four about other things (the lead form among them), so reads would have held the
  Globex lead's Wake-up behind Dana's work.
- **The run that holds the item waits for the one that reached it.** Rejected: the holder is mid
  turn and already acting on the item; the one that reached it has done nothing to it yet.

## Consequences

A held task stays `ready` with no wait reason; the next Round reads a Round start still ready as
"waiting to start". Rows still waiting on "a run on its thread is still working" from the release
before: an app's change is picked up again by `observations.pending`; a Round's start, which only
`ThreadWaits` tried, is cancelled by migration `202611151200_round_starts_no_longer_wait.sql`, and
the next Round can start it again. An Outlook email (`graph.mail`) is matched by its message, not
its conversation, so it finds its item only when the item cites that message.
