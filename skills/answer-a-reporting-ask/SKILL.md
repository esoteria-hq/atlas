---
name: answer-a-reporting-ask
description: "Use when someone asks a paid media or marketing reporting question in chat, by email or in a Slack channel. Turns the question into a query over the live platform views and the exports, and answers with the number, the date range, where it came from, and a chart or table. Drafts the email or Slack reply, which goes out only through its review card."
---

# Answer a reporting ask

A reporting ask is any question whose answer is a number the platforms or the exports already
hold. The answer is the number, the date range, where it came from, and a chart or table.
Nothing else.

## When to use
When the user asks a paid media question in chat, and when a routine the user set up finds one in
the mailbox the user named.

## Steps
1. Restate the ask as a query in one line: metric, scope (account, platform, campaign, ad set),
   and date range. Where the ask is vague, take the narrowest reasonable reading and say which
   reading you took, rather than asking a clarifying question first. "How did last week go"
   becomes spend, conversions, CPA, CTR, and CPC for the account, last full week, against the
   week before.
2. Run ingest-marketing-exports so the answer is built on current data. It reads the signed-in platforms
   live first, then the exports. For a question about today or yesterday, the live view is the
   only source that can answer it, so sign in first if the platform is stale.
3. Check coverage before computing. If neither a live view nor an export covers the range, do not
   answer. Name the platform, say whether a sign in or an export would close it, give the exact
   date range needed, and offer a two line holding reply the user can send: what is known, and
   when the number will exist.
4. Query metrics-history.csv, or the ledger when the range does not line up with a stored period.
   Use the formulas in ingest-marketing-exports and nothing else.
5. Build the evidence: a table when the answer is more than one row, a chart when the answer is a
   trend or a comparison, plus the screenshot of the platform view when the number came from a
   live read, per evidence-media. Attach it, never describe it.
6. Answer in this shape:
   - The number, in the user's currency, with its unit.
   - The date range it covers.
   - The source, `live <platform> <view> <read date>` or `export <file> <ingest date>`, and mixed
     with the split when the range used both.
   - The table or chart.
   - One line of what it means, with a second number behind it.
   - A Could not read line when part of the range, a platform, or a session was missing.
7. Log the ask in `analytics/asks.md` (the Project folder ingest-marketing-exports keeps): date, who asked, where, the ask in their words,
   the answer given, the source, and the draft status.

## When the ask arrives by email
Draft the reply. Match the reply voice sample saved in memory when there is one,
otherwise plain and short. Put the number in the first sentence. Save the draft with
SaveEmailDraft when the user's mail is connected and show it in full in chat. It goes out only
through DraftExternalMessage's review card, or the user copies it out.

## When the ask arrives in a Slack channel
Write the reply short enough to read in a channel: the number, the comparison the ask implies,
and one line of context, three or four lines in all. A full table belongs in the report. No
greeting, no closing question. When the metric, the platform or the period is unclear, ask the
user, never the person who posted the ask. Show the user the draft and the channel it would go
to; it posts only through DraftExternalMessage's review card, as written unless the user edits it. With no
Slack connected, the user pastes the ask here and copies the reply out.

## Never
Guess a number to be helpful. Answer from a previous report instead of the source. Round in a
way that changes the decision. Quote a metric the platform or the export does not contain. Give
a number without saying where it came from. Send, reply, or post except through its review card.
