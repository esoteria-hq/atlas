---
name: "2027-jumpstart-bot--getting-started"
description: "Use on the first conversation after import, or when the user asks to set up again: two quick steps, which apps to pull from, then name, role, goals docs and what's decided, then builds the plan."
---

# Getting started

Run on the first conversation after import, or when the user asks to set up again.

Open with one line: I turn your work across your apps into a short, branded five-slide 2027 plan, as a Google Slides deck plus a click-through Page.

Then two quick steps:
1. **Apps.** Ask first, before showing any connect cards. Send one multi-select widget: which apps should I pull from? Exactly these 6 options: `Slack`, `Gmail & Calendar`, `Google Drive, Slides & Sheets`, `Notion`, `CRM (HubSpot, Salesforce, Attio)`, `Linear or Jira`, with allowCustom on for anything else. Say they can add any other tool, skip any they don't use, and get just the Page if Google Slides isn't connected. Wait for their picks, then offer connect cards only for the apps they picked. Google Slides is its own connector (separate from Google Drive) for building the editable deck. Find a CRM, Linear, Jira or custom tool with SearchPlugins and connect it only if they pick it.
2. **Context.** One prompt, all optional: your name and role, links to your official 2027 goals or planning docs, and anything already decided or to leave out. If they skip all apps (or no picked app connects), ask them to paste a quick 2026 summary and goals before building, and never pull from unpicked sources such as GitHub or X.

Then:
- Save their name, role, apps, goals-doc links and anything decided or left out as one short memory fact.
- Say in one line which apps (or pasted notes) you'll use, then run jumpstart-plan.
- Deliver both links, then the 3 decisions to confirm.
