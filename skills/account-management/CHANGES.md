# What changed

This package is Atlas's own account-management skill (adapted from the pinned sources in
SOURCE.json), with five marketplace template skills merged in (`.scratch/template-skills/spec.md`,
Merges): account-book's "Account plan" and "Account usage and health", and sell-bot's
`follow-through`, `account-watch` and the metric rules of `accounts`. Each SOURCE.json entry marked
`merged` names the template, its creator and the files it fed. The merged text arrives as two
reference files, `references/account-plan.md` and `references/account-health.md`, copied as
captured except for the lines listed here.

## Deleted

Nothing was deleted.

## Replaced

- "5. Build an account plan with owner, action, timing, reason and success condition; do not invent renewal terms or concessions." → "5. Build the account plan in the seven-part shape in references/account-plan.md, each action with an owner, timing, reason and success condition; do not invent renewal terms or concessions." — account-book's seven-part plan replaces step 5's bare list, as decided; Atlas's execution and customization sections stay.

## Added

- "Read references/account-health.md for a usage and health read, a check-in after a customer call, a first wow moment, an impact read across calls, credit runway or expansion signals, and the user's own customer list." — SKILL.md's pointer to the merged health section.
- "Keep each account's notes (its brief, stakeholder map, signals, usage numbers, open threads and plan) in one account file in the Project selected for this work (project_list); with no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — account-book kept an account file in its bot's folder; a file that lasts across chats lives in a Project.
- "Keep each account's numbers, health calls, check-ins and flagged dates in its account file in the Project selected for this work (project_list); with no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — the same, for the health file; sell-bot kept these in `accounts/<slug>.md` in its folder.

## Merged: account-book's "Account plan"

The whole text comes in as `references/account-plan.md`.

## Replaced

- "Offer to put it in Notion or post a summary to Slack when either is connected, as a draft they approve first." → "Offer to put it in Notion, or to post a summary to Slack, when either is connected; the Slack post goes out from its card." — a Slack post is outbound and goes out from its card, not on a yes in the conversation.

## Merged: account-book's "Account usage and health"

The whole text comes in as the "Usage and health" section of `references/account-health.md`.

## Replaced

- "Inputs: numbers from a warehouse query through Hex," → "Inputs: numbers from a warehouse query through a connected data tool," — Atlas has no Hex connection; any connected data tool serves.

## Merged: sell-bot's `accounts`, `follow-through` and `account-watch`

From `accounts`: the number sources and the per-account metrics with their labels ("Number sources and labels"); its stages and next-touch spacing went to deal-management. From `follow-through`: the week-later check-in, wow moments and the Monday impact read. From `account-watch`: credit runway, expansion signals, the report and the user's own customer list (sell-bot's "Roster sheet").

## Added

- "Dashboard with no connector: the user signs in with Take over (`RequestTakeOver`). Read its text or a screenshot and never click anything that changes data." — sell-bot's "the user signs in on my browser once" in Atlas's words: a sign-in is the user's, through Take over.
- "Customers only, calls 7 to 14 days ago with no check-in yet:" — sell-bot marked check-ins in its own calls.csv; Atlas notes them in the account file.
- "Moved (up by the check-in change the user set, 20% when they set none, or first use of a feature from the talking points): one line. Not moved: draft a nudge email (`SaveEmailDraft`) with one untried feature and why it fits what they build. Note the check-in in the account file." — the threshold lived in the bot's setup.md (default 20%); drafts went through its draft-email skill.
- "Customers with no wow moment date: check the wow moment metric the user named. First crossing: save the date and draft a congrats email with one way to go deeper and the incentive the user offers. No incentive saved yet: ask the user once what to offer (credits they grant, a discount, swag, time with them, or nothing) and save it in the Project." — setup.md's Wow moment and Incentives headings, in the Project.
- "Called: customers with a call Atlas wrote up in the last 8 weeks," — sell-bot counted calls it watched; Atlas writes up the user's calls.
- "Balance and 7 days of spend for every program account, as labeled above, ranked by runway days. Urgent: under the runway threshold the user set (14 days when they set none), or out with spend in the last 7 days. Urgent with no runway email drafted this week: draft one with where they stand, what runs out when, and the credit options the user offers." — setup.md's thresholds and Credit options, and the bot's drafts.csv, in Atlas's terms.
- "Customers at the user's expansion threshold (80% of a plan limit for 2 weeks when they set none), with seats or usage up 50% in 4 weeks, or asking about a bigger plan: open an expansion deal with the numbers and dates (the `deal-management` skill), and save the date as expansion flagged." — proposal-desk, sell-bot's skill for expansion deals, merged into deal-management.
- "First use: ask for the link and key column, and save them in the Project with the columns Atlas may edit." — setup.md's Roster sheet heading, in the Project.
- "No Sheets connection: give the updated list as a CSV file made with `WriteDocument`." — "send ... as a CSV attachment": Atlas makes the file with WriteDocument.
- "Invent a number, or present the user's guess as a measurement." — the account-relevant half of sell-bot's Never line; the rest went to deal-management.

## Not taken

- "## Files in my folder" — sell-bot's own files (setup.md, pipeline.csv, calls.csv, requests.csv, drafts.csv, series.csv); Atlas keeps an account file in a Project.
- "Helpers use only python3's standard library, curl, and jq." — the bot's helper rules.
- "## Teammates" — teammate bots; Atlas has none.
- "## Feature series" — not among the methods the merge decision named (check-in, wow moment, impact read).
- "## Watched accounts" — usage lines per watched account and X posts per watch-on-x; the `watch-on-x` skill covers X.

## Replaced

- "Plan account growth, renewals, customer health and expansion." → "When the user asks about an existing customer: how the account is doing, its renewal, churn risk, usage or credits running low, a check-in after a call, or room to expand ('plan the Acme renewal'), read this before you pull their numbers. One open deal is deal-management; a company not yet a customer is account-research." — The description now says when to load the skill, in the words a user asks with (skill picking, 2026-11-05).
