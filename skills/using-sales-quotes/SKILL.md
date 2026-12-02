---
name: using-sales-quotes
description: "When the user wants Atlas itself to find leads, emails or phones, write and send a campaign, or buy mailboxes, for steps no tool of theirs covers, or asks what that costs or to change a quote, read this before you propose the Quote card."
requires_tools: [ProposeSalesQuote]
---

# Using Sales quotes

1. ProposeSalesQuote shows the user a Quote card for the work Atlas supplies: who it is for and each step with how many at most (companies, people, work_emails, US phones when the user asks, research_and_writing), and for a campaign Atlas runs what it sends (`sending`) and any Atlas mailboxes it buys (`mailboxes`). Give the plan only: the engine prices it from Atlas's price list, and the card shows the price each, the most each step and the whole can cost, and the user's Atlas balance.
2. A step the user names a tool of theirs for runs on that tool, Stacked, and stays off the quote, which then holds only the steps Atlas supplies (Mixed).
3. A campaign sends from one of the user's connected Gmail or Outlook mailboxes, from the Atlas mailboxes the quote buys, or, naming neither, from the Atlas mailboxes the user already has. How many people, how many emails each and over how long are what the user said, or what Atlas chose when they said nothing; the card shows them and the user changes them with Change.
4. Nothing is set aside, looked up or bought before the user presses Pay and start, which only a click does. Then this task carries on by itself with the tools the quote's answer names. Each lookup is charged for what it found, a miss is free, and what isn't used goes back to the balance when the quote settles; work needing more than the quote covers stops for a new quote.
5. Change in words revises the quote, priced afresh. A quote a day old, or priced before Atlas's prices changed, has gone stale and holds Pay back until it is changed or quoted again; so does a maximum past the balance.

Additional paid steps are `jobs` (individual job postings) and `enrichment` (person/company
profiles, reverse email/phone identification, domain/LinkedIn resolution and employee
distributions). Load using-atlas-lookups to choose the operation and its matching quote step.
Free data status, current time, API updates and retained-result reads need no quote.

Only what Atlas supplies is charged: companies, people, emails, phones, job postings,
enrichment and Atlas mailboxes. Atlas's own research and writing are free; retrieving a paid
supplier profile is enrichment even when it supports research.
