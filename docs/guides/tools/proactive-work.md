# Proactive work

Writing first, the proactive tools and Open items, a card of Atlas's own work, what work nobody asked for may do, proactive questions and initial discovery. Moved from `atlas/tools/AGENTS.md`.

`SetWritingFirst` (`writing_first.py`, Grok Bot's EditProactivityPreferences and
SetProactiveMessaging made settings) saves the user's word on Atlas writing to them first
(GLOSSARY: Writing first) as config.yaml's `writing_first:`: `hours` (start and end, HH:MM on their
clock; one end given alone keeps the other as saved) and `notifications_a_day`; a field left out
keeps what is saved, null clears it, and every call returns what is saved after it with the
default number apart (`default_notifications_a_day`) and two lines Atlas follows:
`about_the_number` says whether the number in force is Atlas's default or the user's own, and
that it counts only Atlas's own work's cards (routines, Open item checks and cards posted in a
chat only wait for the hours); `about_the_hours` says none set means any hour. At 0 Atlas says that its own work's cards
notify only when urgent (the reply's `at_zero` line has it say so, which the description alone
didn't do reliably live), while routines and follow-ups the user set up still notify within their
hours. Offered in the user's chat and their discussion of a card or a brief (a chat stored before
it gains it at its next rebuild, `registry._ROOT_KEEPS`), never a routine's run, and a change is refused outside work
their own words started (`memory_writes` "full"). The notice claim holds it, and a saved value
that isn't valid counts as not given (`config.writing_first`)
(docs/adr/2026-11-09-the-users-word-on-writing-first-is-a-setting.md).

Proactive productivity, as it works now: `docs/specs/2026-10-15-atlas-event-workflows.md` and
`docs/specs/2026-10-15-proactive-coverage-and-acceptance.md`. The proactive tools are
`UpdateOpenItems` (the private record of anything the user has going on, short or long, until it's
over, a deal only while something is going on with it; chat and Compose add to it too: Atlas
reads the list one line per item and one item as its block with its version, writes one item's
block (or one snippet of it, `old_string`/`new_string`) carrying that item's version, which a
write returns anew, and is refused only when that item changed, with its block and version as
they are now; every block it gives names the earlier runs on the item on its Work so far line,
without the run reading it (`open_items._reader`, `store/open_item_work.py`), for that run to open
with ReadTranscript; takes sources off with `remove_sources`; closes an item
into CLOSED_ITEMS.md with why and searches the closed ones (`tools.open_items.as_store_operation`
turns each into the store's fenced revision; the row actions stay accepted until the tests move
off them), never a card or a Task checklist; a Next check at or before now has the item's check
run at the scheduler's next look; work Atlas started itself opens no item whose Sources name mail
the Decision model's `automated` stop left asleep and nothing woke Atlas for since, refused saying
to add it to an open item or leave it, while the user's own work opens one on anything
(`open_items_control._on_mail_left_asleep`, `ambient_decision.left_asleep_unwritten`; every card
of that work belongs to an item, so no new card or Finding rests on that mail either), and adds no
item citing a source an open item already cites, refused with that item's block to write onto unless
the write names it in `separate_from` (`open_items.add`, `_sharing`: a whole account's or Mac's
source and an item the run wrote itself aside),
`PublishResultCard` (the only way a proactive run's result reaches the user, on
its owning card; ordinary model text stays private), `AskUserQuestion` (a blocking question on that same
card), `GetConnectorStatus` (capability and health, read-only) and `ReadMeetingTranscript`. Source text
and Open item entries are evidence, never permission. Work Atlas started itself
(`execution_cards.atlas_initiated`) is never executed by `stacked_sales.decide`, so its sends and
sales actions wait on their exact card; a round (trigger `round`, Atlas's own) brings no card at
all: a card its step would make is withdrawn at once (`when_a_card_is_made`, `LeftToCheck`), telling Atlas
to start a Wake-up for that Open item (`StartWakeUp`), which prepares it on the item's own card; its browser and computer steps follow the ordinary
`within_scope` check (reading and navigating need no card). Only user-requested work keeps scoped
Stacked execution
(`docs/adr/2026-10-14-proactive-work-brings-cards-before-external-action.md`).

A card of Atlas's own work (`execution_cards.atlas_initiated`, a saved routine's run aside) belongs
to the Open item it is about (`.scratch/proactive-rounds/spec.md`, Cards belong to Open items): the
first open item its work adds or writes with `UpdateOpenItems` claims a card that has none
(`execution_cards.claim`, from `api/open_items_control._invoke`; a later write to another item
leaves it, and the user's own work claims nothing), so a card waiting on a draft is its item's
before any result (`docs/adr/2026-11-14-an-open-item-owns-its-works-card-from-the-first-write.md`).
The result may name it in `open_item` (`PublishFirstDiscovery` forwards its `outcome_id`), which
moves the card there, and the engine refuses one naming none on a card with no item, or a closed
item other than one this work itself closed (`open_items.changed_last_by`), saying to find or add
the item first. An Open item check's card
already has its check's item and refuses another one: news about another item goes on that item.
A run of a routine Atlas scheduled for exactly one open item (`open_item_routines`) starts with
that item on its card too, so its result needn't name it.
The user's own work (chat, Compose, a card's discussion) may name an item and never has to. An item
can carry several live cards.

`UpdateOpenItems` reads show each item's `live_cards` at the run's clock (a Finding that faded off
Home is none: `execution_cards.live_cards`, `card_liveness.faded`). When a run's news concerns what one of them
already asks, `PublishResultCard` names it in `join_card` with the news in `text` (and
`evidence`; no heading, category or reason): the tool checks this work's side (its item, no
review or question of its own waiting) and hands the rest to `api/item_cards.join` through
`routine_control` (`card_join`), which refuses another item's card, a brief, the user's own work,
a card not live or the run's own, and gives that card's work the news. `UpdateOpenItems`
`withdraw_card` (`id`, `card`, `reason`) withdraws a live card whose ask is done or no longer
applies (`api/item_cards.withdraw`, same refusals). Its `card` may instead be the `approval_id` of a
draft still waiting for the user (`card_kinds.in_family("draft")`) that Atlas's own earlier work
proposed, as `also_waiting` or a thread read's `waiting_cards` names it: withdrawn as
`api/one_reply` withdraws a replaced reply (`desk.dismiss`, as Atlas's, the reason its problem, the
work waiting on it hearing "withdrawn by Atlas"), only when `id` is the item the draft's own card
belongs to, and never a draft of work the user asked for, a brief's, or one that is theirs
(`thread_replies.theirs`); each refusal says the card still waits. An item closed as merged names
the item it was merged into, for joining and withdrawing alike (`item_cards._surviving`). Closing an
item takes its cards on Home, set
aside to come back the next morning, or still to come (never yet shown: its work at it, its
delivery time, the Coordinator), with it, whoever closes it, in the closing transaction
(`store.open_item_cards.leave_with`, from
`store.open_items.change`): withdrawn "Its Open item closed: <why>", its work stopped and let go
(`api/item_cards.let_go`), Bring back kept; the closing work's own card is left alone, so is a
card already taken out of view with its work (`execution_cards.hide`), and on a
close as done so is a card that only reports what happened (nothing of its work waits on the
user), which ends at its own moment or the end of its day
(`docs/adr/2026-11-07-a-done-items-result-card-stays.md`). An item closed as "merged into <id>" of
an open item takes none: its outstanding cards and the closing work's own card belong to that item
from then. UpdateOpenItems and PublishResultCard's `closes_item` both tell the model the closing
work's own card and drafts stay (`tools.open_item_words.KEEPS_ITS_OWN`), and UpdateOpenItems that a met
Done when closes the item, a go-ahead in that news ending it rather than asking anew, while what
follows (a kickoff, an invoice, a thank-you) gets an item only once a message names that step with
a promise or a date: live, a Wake-up kept an accepted quote's item open to save its own thank-you
draft, another opened "kickoff and invoicing owed" nobody asked for, and a third read the buyer's
"Proceed" as an ask for a kickoff (ESO-281, runs `2026-11-25-15-21-00-1366966`,
`2026-11-25-15-40-41-1498351` and `2026-11-25-15-58-57-1662903`).
`PublishFirstDiscovery` publishes through
`proactive_result.publish`, never joining.

Private Open item creation, revisions, waits and future-check scheduling stay quiet, even on
first discovery or when the promise has a future deadline. A result that merely announces
tracking is not a deliverable. The `PublishResultCard` contract still calls for independently useful
prepared/completed work, meaningful developments such as newly verified customer acceptance,
requested reports/reminders when due, and genuine blockers or decisions. Normal private replies
are how tracking-only work finishes. This is model guidance, not a text-based card filter.

Investigation and preparation are not external commitments. Work Atlas starts itself (an event, a
Connection assessment or an Open item's check) reads permitted sources, researches public pages
with WebSearch and WebFetch, saves private drafts (`SaveEmailDraft`), writes and publishes its own
files and maintains Open items without a card. Browser driving belongs to computerUse; a
Connection assessment cannot delegate and keeps only the read-only page and Screen tools
(`docs/adr/2026-10-30-atlas-coordinates-and-delegates-past-two-rounds.md`). It also edits CRM records directly (`edits.waits` lets a `crm.change` through
from any origin; What Atlas did shows it "On its own"). A step that would reach someone or change
another business record (a send, a submitted form, a tracker write, a payment, a launch) prepares
its exact review card and waits for the user's decision on it; Stacked execution never covers it
(`execution_cards.atlas_initiated`). Waiting on that card surfaces the owning card and notifies it
once, "Needs your yes" with the card's heading (`store/notifications.py`).

Proactive questions retrieve permitted context and complete unaffected preparation first. Ask only
for a blocking decision, unavailable fact, required input file or access repair, explaining the gap
and what it unblocks. AskUserQuestion retitles the owning non-routine card with its question only when
the heading check (`card_headings.checked`) keeps it. Its `happened` (what changed and what is
prepared) stays with the question: `task.questions` returns it for an Atlas card, which shows it
above the question, and '' in chat or the user's own discussion of a card; the card's own words
are never changed by a question. Its versioned wait and owned inputs survive restart. Subagents and child Tasks never ask the user: an open question comes back to Atlas,
which asks on the owning card, and answers target the exact waiting Task/version. Answers and
uploads grant no unrelated action permission.

## Initial discovery

`PublishFirstDiscovery` is only offered on the admitted initial-discovery toolset. It publishes through the normal `PublishResultCard` checks after rereading the exact batch source, verifying the literal quote, full-thread fingerprint, own/other direction, Left out people and due/weekday timing. A changed conversation is returned for reassessment, not published stale. Every finding, including information alone, requires a retained Open item id matched to the exact thread/account; reconnect-safe account identity and the outcome id prevent changed quote/category wording from consuming another delivery. Card publication and the profile-wide three-finding ledger are atomic; failed publication consumes no successful delivery. A citation near enough is put right, never refused whole, and what was put right comes back in the result's `put_right`: a thread outside the batch is its message's own conversation when that is in the batch, and any conversation of the mailbox's month discovery reads (`first_discovery.listed`) is kept even when another batch holds it; the quote is taken in its message's own spacing (`mail_evidence.words_in`), from whichever sent message of the thread says it; and this run's own Open item takes the conversation as its source. A refusal names the batch's conversations and why (outside the month, a message now in the bin or spam, a read past 30 seconds).

The toolset excludes `AskUserQuestion`, `RequestTakeOver`, delegation and routine creation; its surface instructs autonomous continuation or independently valuable information when material is missing. This does not remove questions or review cards from ordinary user-requested tasks. Alias metadata is optional; the verified primary mailbox remains usable when aliases cannot be read. Initial discovery never grants outbound authority.
