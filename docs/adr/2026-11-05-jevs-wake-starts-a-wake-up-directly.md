# Jev's wake starts a Wake-up directly

Status: accepted (2026-11-05). Amends
[Background work reports to a Coordinator](2026-10-31-background-work-reports-to-a-coordinator.md),
[Jev decides which ambient app changes wake Atlas](2026-11-01-jev-decides-which-ambient-events-wake-atlas.md)
and [Wake-ups read the chat's prompt](2026-11-04-wake-ups-read-the-chats-prompt.md). Its wait for
a busy thread is replaced by [One run per Open item at a time](2026-11-15-one-run-per-open-item.md).

A change in the user's apps that no routine owns goes to the Decision model (Jev), and its answer
is the only decision: don't wake, and nothing happens; wake, and the change's Wake-up starts at
once (`proactive.events.enqueue`). The Coordinator no longer reads app changes. Its notices,
`LookIntoNotice`, `DismissNotice` and the `UpdateOpenItems` it held to set an item's check due for
one are gone, with the `coordinator_notices` table. The Wake-up gets what changed, a fresh read of
its source, and Jev's guess at the Open item it is about as a hint to check. Jev only routes: no
Open item changes until the Wake-up decides. The Wake-up's card is then shown, valued by the money
check and placed (Needs you and the rest) as before.

Jev decides every change in the user's apps and on their Mac: mail, chat, calendar, documents,
issues, meeting transcripts, the CRM and the Mac's watched apps (`ambient_decision.DECIDED`). Code
keeps only stops that are facts: a switched-off app or proactivity, Atlas's own sends, the same
change twice, and mail the mailbox put in spam or the bin, which Atlas reads nowhere. Gmail's
Promotions now reach Jev, which reads that Gmail filed the email there.

A change a routine owns, whether the user set the routine up or Atlas did, skips Jev and runs
that routine, whose report still goes to the Coordinator, as Grok Bot's routine runs reach the
user only through their parent agent. Changes on one thread still start one Wake-up at a time:
one that waits for a busy thread starts from the background upkeep once the thread is free
(`api.thread_waits`), its account's fence checked again. Linear, which tells Atlas through its
own webhook, takes the same way: Jev decides its change, then the thread is checked. Before, the
Coordinator's notice stood in for both, so a Linear change never reached Jev.

Why: the developer wants Jev to filter everything and nothing to decide twice. With the
Coordinator between them, a change Jev let through was judged again before any work began, by an
agent that read less of it than the Wake-up would; the Wake-up's own steps already let a change
go quietly. The Coordinator's job is the one after the work: whether a finished report is worth a
card.

## Considered options

- **Keep the Coordinator between Jev and the Wake-up.** Rejected: two gates asking the same
  question, and a slower card.
- **Let Jev's Open item pick set the item's check due.** Rejected by the developer: Jev routes; the
  Wake-up reads the change and the item, and acts.
- **Send spam and the bin to Jev too.** Rejected: Atlas's mail reading leaves them out everywhere
  (Gmail's reads, Outlook's Inbox), so a Wake-up would find no email to read.
