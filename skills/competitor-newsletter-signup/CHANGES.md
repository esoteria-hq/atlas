# What changed from the captured text

The text is the 'subscribe' skill of Grok Bot's marketplace template stalk-bot, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

- "If a teammate identity bot holds the inbox, send AUTH REQUEST need: code." — Atlas has no teammate bots (.scratch/template-skills/spec.md).

## Replaced

- "2. For each: submit the research identity on my browser." → "2. For each: have a computerUse Subagent through Task submit the research identity in the cloud computer's browser; each form goes out through its card (ProposeElementClick)." — Atlas fills the form in the cloud computer's browser, through a computerUse Subagent, and a form that sends goes through its review card. Only a computerUse Subagent holds ProposeElementClick (see "Browser steps go to a computerUse Subagent").
- "Check the identity's inbox for confirmation emails" → "Check the identity's inbox (the AgentMail connection) for confirmation emails" — Names the connection Atlas reads the inbox through.
- "/workspace/dossiers/" → "dossiers/" — The bot's folder becomes the Project's `dossiers/` folder (the dossiers line above).

## Added

- "The dossiers are a folder, `dossiers/`, in the Project selected for this work (project_list): one folder per competitor, `_us/` for the user's own company. With no Project selected, keep them in this task's folder and tell the user they won't carry into another chat until they select a Project for it." — Grok's bot kept its dossiers in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so dossiers that last live in a Project.
- "The research identity is the inbox of the user's AgentMail connection (the using-agentmail skill); with none connected, offer its Connect card (AskToConnect) once. That is one inbox, so it is one research identity for every competitor; making one inbox per competitor:" — Atlas's AgentMail connection is one inbox; the identity ladder's other sources (a teammate bot, raw API keys, self sign-up) don't come with it.

## Can't-do lines added

- Atlas can't do this step yet: AgentMail operations beyond one inbox's mail

## Browser steps go to a computerUse Subagent

- Since 1 Nov the run that loads this skill, the chat or a routine run, never clicks, types or scrolls in the browser: every browser step goes to a computerUse Subagent through Task, and only that Subagent holds ProposeElementClick, so a click card it proposes waits in the chat for the user (atlas/harness/delegating_prompt.py, the Screen rule; atlas/tools/offered_toolsets.py, drives_the_screen). The template's bot worked its own browser ("my browser"), and Atlas's first import had the reader work the cloud computer's browser and put buttons on ProposeElementClick cards itself, so those lines now hand that step to a computerUse Subagent through Task, which proposes the click. Each such line is listed under Replaced or Added.

## Frontmatter

- `name` is competitor-newsletter-signup, Atlas's name for the template's 'subscribe': a name that says what it does: signing a competitor research identity up for their newsletters and updates.
- `description` was rewritten: identity-ladder's alias rule, merged in, is part of the job now.

## Merged: stalk-bot's `identity-ladder`

The identity ladder's neutral-alias naming rule comes in, as the manifest's note says; its source ladder, raw AgentMail API calls, bot-to-bot protocol and why-my-own-email speech don't.

## Added

- "The research alias is a neutral two-word alias plus "Research", for example "Northwind Research", made once and reused across competitors so it looks like one small research shop. It never exposes the user's company or a person and never claims to be a customer. Tell the user once: "Your research identities appear as <alias> Research." The user can override the alias." — Identity-ladder's display-name rule, the one part the manifest takes.

## Not taken

- "(A) A teammate bot that provisions identities exists" — Atlas has no teammate bots.
- "(C) AgentMail API key without the plugin: secret-request with label "AgentMail API key"" — Atlas reaches AgentMail through its connection; the cloud computer holds no vendor keys.
- "(D) AgentMail self sign-up: POST https://api.agentmail.to/v0/agent/sign-up" — Signing up for AgentMail is the user's, through the Connect card.
- "(F) Gmail plugin with plus-addressing <user>+stalk-<competitor>@gmail.com" — Putting competitor mail on the user's own address is what a research identity avoids.
- "## Bot-to-bot protocol" — Atlas has no teammate bots.
- "## AgentMail API shape (fallback when the plugin is not connected)" — Atlas uses the AgentMail connection's operations, not raw HTTP.
- "## Why my own email (in my words when the user asks)" — The bot's explanation of its own inbox; Atlas's identity is the user's AgentMail inbox.
