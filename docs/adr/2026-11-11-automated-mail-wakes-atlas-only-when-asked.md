# Automated mail wakes Atlas only when the user asked it to watch that thing

Status: accepted (2026-11-11). Amends
[Jev decides which ambient app changes wake Atlas](2026-11-01-jev-decides-which-ambient-events-wake-atlas.md).
Amended by
[What the user asked Atlas to watch always wakes it](2026-11-18-what-the-user-asked-atlas-to-watch-always-wakes-it.md)
(2026-11-18): a passed check on a PR the user asked Atlas to watch no longer stays asleep. News
about an Open item the user asked for and Atlas still tracks wakes Atlas past every stop, and the
Wake-up decides whether it is worth telling them.
Amended on 2026-11-25 (ESO-284): an automatic reply to the user's own mail
(`Auto-Submitted: auto-replied`, RFC 3834) that says only that its sender is away is a stop of
its own, `automatic_reply`. The Decision model is asked of email whether it says only that (until
when, whom to reach meanwhile), and its answer counts only when the header says the mail is an
automatic reply. A sure "buyer" or "money" doesn't lift it, because the thread it answers is the
user's own: Priya's out-of-office on the user's quote thread scored both 0.87, which lifted
`automated`, and woke Atlas 12 times in 12 on the real Decision model (evals/noise,
`out-of-office`). A sure "problem" lifts it, and so does "asked to watch". The header alone first
settled the stop, and held asleep 10 times in 10 automatic replies that carry news: the buyer left
and names who now owns the renewal, or the order form must go to legal instead, which no other
question told apart from a plain out-of-office (problem 0.46-0.58, ask 0.37-0.78, while a plain
out-of-office on a pricing thread scored ask up to 0.61). Asked, the model scored those 0.03-0.15
and plain out-of-offices, with or without a colleague to reach, 0.93-0.97. Unlike `automated`,
it never stops Atlas's own work from opening an item on the thread: the thread is the user's
conversation with a person.

On the user's live profile from 7 to 10 November, 87 of 119 mail Wake-ups came from GitHub,
Blacksmith and no-reply senders, often two per CI run. The Decision model scored them a problem
(median 0.84), "nothing to act on" stayed under its stop, and once a Wake-up had opened an item
for a pull request, every later CI email about it counted as "about an open item", which lifts that
stop. About 30 of the 39 items opened in those days were per-PR CI items. Their merge emails were
left asleep as "nothing new" (the stop's own words said "it was merged"), so the items stayed open
with checks set after the PRs merged.

Grok Bot alerts on mail only "from a real person who wrote to him directly (not a newsletter,
promo, notification, or automated sender)… When unsure, lean toward not alerting"
(`~/code/atlas-studies/grokbot/PROACTIVITY.md:172-176`); watching CI is a routine the user asks
for, scoped to one PR, that ends by itself on merge or close (`skills/managed/routines/SKILL.md:20,
41`), and a task linked to a pull request is marked done when it merges.

So the rubric gains a stop question, **automated**: no person wrote this to the user; a service, a
bot or a list sent it on its own (a person's own words passed on by a service, a comment or a
review, are a person writing). It is asked only of email and chat messages
(`ambient_decision.MESSAGES`): a buyer moving Thursday's demo on the calendar, a deal moving stage
in the CRM, a transcript landing or a text is never held by it. Two yes questions lift it: **asked
to watch** (a rule, a standing check or an open item the user asked Atlas to follow names this
thing) and **ends item** (the change shows an open item is over: the PR merged or closed, the
payment came). **Ends item** also lifts "nothing new", so a tracked PR's merge email wakes Atlas to
close its item. "About an open item" no longer gets automated mail through, because Atlas's own
items were what kept CI mail awake. "Asked to watch" lifts only this stop, not "nothing to act
on", so a passed check on a watched PR stays asleep. For mail the automated stop holds, "about an
open item" doesn't lift "nothing to act on" either: a PR the user asked to watch from chat has an
Open item, and a live check of this decision saw the passed-check email score "nothing to act on"
0.82 and wake Atlas anyway, because "about an open item" lifted it. A person's email about an open
item still lifts it, as before. "Nothing new" says a later one of the same kind (another failed
run) is new, since one live check held a new commit's failure on the watched PR as a repeat of the
item's earlier "CI failed" line.

Atlas works for a salesperson, and much of what matters to one comes from machines: a lead form
(HubSpot, Typeform), a signed contract (DocuSign "Completed: Dana signed"), a booking (Calendly
"New Event: Dana Reyes"), a customer's failed payment (Stripe). So **buyer** and **money** lift the
automated stop too, but only when sure: at the stop's own threshold (0.7), not the yes threshold
(0.3). The live CI mail scored "buyer" at most 0.22, but "money" at a median of 0.38 and up to 0.55
(the 27 automated emails whose scores the user's profile kept), so a counting "money" would have let
nearly all of it back in. A sure **buyer** also lifts "nothing to act on": DocuSign's "Completed"
mail for a contract no item tracked scored buyer 0.98 and "nothing to act on" 0.80 live, and
stayed asleep (main does the same), though a signed contract is what a salesperson acts on next.
A sure "money" alone doesn't lift it, since the user's own receipts and renewals are a charge with
nothing to do. Which yes lifts which stop, and how sure it must be, is a table in code
(`ambient_decision.LIFTED_BY`), and a change left asleep names the stop that held it, which `atlas
trace why` shows.

To judge this, the state shows the email's List-Id, Precedence and Auto-Submitted headers beside
its sender, and whether it has a List-Unsubscribe header (never its link, which carries the user's
own token), with Gmail's Promotions mark as before, the user's standing checks (HEARTBEAT.md,
which the Decision model didn't read until now), and marks each open item the user asked for (one
whose work started from the user's chat, a routine they accepted or a check finishing their task).
The headers are evidence, never a stop by themselves: a person can write through a list, and there
is no sender list in code, because the model judges what a machine's mail is about and the user
can name any kind in a rule or a standing check.

The cost: an automated email the user never asked about and that isn't surely about a buyer or
their money, such as a security alert or an outage notice, no longer wakes Atlas unless it ends an
item. That is Grok Bot's trade, and one the user can undo per kind with a rule or a standing check. A Wake-up that does run adds a machine's report to
the item for the thing it reports on and closes that item when the thing is over, and a routine
report on a watched thing brings no card the user didn't ask for.

Work Atlas started itself (a Wake-up, a round, an item's check) opens no new Open item whose
Sources name mail this stop left asleep, unless something on that thread has woken Atlas since:
the write is refused, saying to add the mail to an open item it changes or leave it. Otherwise a
Wake-up that reads the mailbox undoes the stop. Twice live, the Wake-up for a watched PR's merge
opened "main red after #512 merged, documents.keep erroring in prod" on the Sentry alert the stop
had dropped, beside the PR's own threads, and showed its Finding; a sentence in the Wake-up's
instructions saying not to didn't hold, so the rule is code
(`ambient_decision.left_asleep_unwritten`, `api/open_items_control`). Any such source refuses the
item, not only an item resting on nothing else, because both live items also named the woken PR's
threads. Every card of Atlas's own work belongs to an Open item, so no new card or Finding rests on
that mail either. The user's own work (a chat, Compose, their discussion of a card) opens an item
on any mail.
