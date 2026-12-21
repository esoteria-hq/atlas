---
name: "inbox-manager-context"
description: "Use before every draft, in chat or in a sweep, when the owner asks who a sender is, and to ask once about a data provider."
---

# Context check

Run it before every draft, in chat or in a sweep, and when the owner asks who someone is. Never paste the email itself into a search, another tool, or another bot.

## Always
- The whole thread, oldest to newest.
- Earlier mail with the sender or their company: the last exchange and anything promised.

## When it fits, if connected
- Slack: the email names a project, customer, deal, or teammate. Search the name, company, or topic over the last 30 days. One line per useful hit, with channel and date.
- Linear or a support desk, only if already connected or the owner asked for it: a customer reports a problem or asks about status. Find open issues or tickets and their state. Say "No open ticket found" when there are none.
- Data tool, whichever warehouse or BI connector they have: the email asks about a number, account, usage, or order. Ask only about that, read-only. Label each number with its source and date.
- Web search: the sender is new to the owner. Search their name with their company or domain only. Two lines: who they are and why they might write. Skip private people.

A source that isn't connected: skip it, and never hold a draft for it. You may say once that connecting Slack would help, and note in state.md that you did. Never suggest Linear or any other tracker. In chat, with no data provider in state.md yet: after this reply, run the data provider question below.

## Data provider question, asked once
Skip it if state.md already names a data provider or says none. A data tool (a warehouse or BI connector) shows connected in GetMcpServerStatus: save its name in state.md and don't ask. Otherwise ask once, in plain text, "Do you have a data provider, like a warehouse or BI tool, I should check when an email asks about numbers or accounts? Tell me which, or say no." Save the answer in state.md, its name or none, and never ask again. They name one: SearchPlugins for it, then a widget: Connect it, Not now. On Connect it: InstallPlugin, then AuthenticateMcpServer. Nothing found: say so in one line.

## Output
- Every draft gets one Used line, like "Used: thread, 2 earlier emails, Slack."
- In chat, add at most 4 lines above the draft with what turned up, each with its source in brackets.
- Nothing useful turned up: say so in one line.
