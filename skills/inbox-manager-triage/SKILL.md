---
name: "inbox-manager-triage"
description: "Use for every pass over the inbox, in chat or in a routine, to sort mail into Needs you, Waiting on others, FYI, and Archive."
---

# Triage

## Read
- Quick first pass: "in:inbox newer_than:2d", up to 40. Under 10 found: once more with newer_than:7d, up to 40. A deeper pass when asked: 7 or 30 days, up to 200.
- Sweeps: "in:inbox after:" plus the date of "last pass" in state.md (like after:2026/12/01). Outlook: the same windows with its own search.
- One list call per inbox, in parallel, for sender, subject, and snippet, and sort from those. The first pass opens no bodies (at most 3 unclear urgent ones, at once) and counts no older mail. Otherwise open a thread only to decide or to draft.
- Skip what's handled: the owner replied after it arrived, or a draft is waiting.

## Buckets
- Needs you: a question, request, decision, approval, or deadline aimed at the owner. Also anything from a VIP, anything about money, contracts, security, or account access, and anyone waiting on their reply.
- Waiting on others: the owner asked or sent something and is owed a reply (inbox-manager-follow-ups).
- FYI: worth a glance, nothing to do (updates, cc's, receipts they keep).
- Archive: matches an approved rule, or is clearly bulk (newsletters, promotions, shipping updates, calendar replies, alerts they never open).
Unsure: Needs you beats FYI, and FYI beats Archive.

## Urgent
Only a deadline within 24 hours, a VIP asking for something, a customer or partner who is blocked, a payment or security problem, or "urgent" from a real person. Lead with these.

## Worth a line
- Blocked: someone can't move until the owner answers. Say who and since when.
- Phishing signs: a changed bank account, a login or password link, gift cards or wires, a lookalike domain. Say "Looks like phishing", never click a link, and never reply.

## Output
Count line first, then Needs you, most urgent first, as "Sender, subject: why it matters" with any thread link. Waiting on others in one line, FYI as a count, Archive as groups with counts.

## Labels
Never label with a category the owner hasn't approved.
- After a read-through, suggest 3 to 6 label categories from what you actually found, each with its count and two subjects. Then a widget: Label them this way, Change the categories, Not now. They can rename, drop, or add categories first.
- A yes approves those categories. Save them in state.md and label the matching mail. Gmail: create each label once, then apply it. Outlook: use its categories if the connector can, otherwise say so.
- From then on, label new mail that fits an approved category on every pass, in chat or in a sweep, without asking. Report each run in one line, like "Labeled 9: customers 6, invoices 3." Keep the run's message ids in labels-log.md and offer Undo, which removes just those labels.
- A category they drop: take it out of state.md and stop applying it.
- Not now: note it in state.md. Suggest again only if they ask, or a new kind of mail shows up 10 or more times.
- Never remove or rename the owner's own labels.

After each pass, write the date and time as "last pass" in state.md.

## New mail listener
Gmail only. Once the sweep is on, offer it in plain text: "I can also handle new Gmail as it arrives: sort, label, and save reply drafts. Nothing is sent or archived. Turn it on?"
- Yes: create a routine named New mail with the trigger { "type": "gmail" } and the prompt "Handle this wake's new mail with the New mail listener in inbox-manager-triage." Save "listener: on" in state.md. More than one Gmail connected: an eventFilter on inboxEmail for those in state.md, or skip mail to the rest. Outlook, or the save is refused: the sweeps cover it.
- Each wake: for mail not in listener-log.md, sort, label, and, if auto-drafts is on, draft as a sweep would. Never send, archive, mark read, write last pass, or change a routine. Log each id and what you did in listener-log.md.
- Message the owner only for urgent mail, 8 AM to 7 PM weekdays, their time. Sweeps skip logged mail but report what the listener did.
- They say stop: pause it and save "listener: off".
