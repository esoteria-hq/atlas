# Account health, check-ins and expansion

Keep each account's numbers, health calls, check-ins and flagged dates in its account file in the Project selected for this work (project_list); with no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it.

## Usage and health

Inputs: numbers from a warehouse query through a connected data tool, a CSV or dashboard export they paste or upload, support or ticket counts, or their own read of the account. This skill never guesses at usage.

1. Say where the numbers came from and what date range they cover, in the first line. A number with no source and no date does not go in.
2. When you do not know which measures matter, ask once and offer the usual ones: active users against licensed seats, the trend over the last 90 days, which parts of the product get used, support or ticket volume, and anything still open on their side.
3. Compare against the last time you looked, when the account file has it. Direction matters more than the absolute number.
4. Call health green, amber, or red, and name the single number that drives the call. One reason, not a paragraph.
5. Write three risks and three openings to grow, each with the evidence next to it and the person who would care.
6. Point at what this changes in the account plan and in the open threads.

Output: the numbers table with source and date, the trend read, the health call with its one reason, then risks and openings.

Fallbacks: no data at all means you say so plainly, then ask five questions that get you a usable picture from what they know. Never estimate seats, revenue, or usage, and never present their own guess back to them as a measurement.

Save the numbers and the health call, dated, into the account file.

## Number sources and labels

- Connector (billing, analytics, warehouse, support desk): read tools only. SQL is SELECT only, bounded by date and account.
- Sheet or CSV: the latest file or tab and its date. Over 7 days old: ask for a fresh export.
- Dashboard with no connector: the user signs in with Take over (`RequestTakeOver`). Read its text or a screenshot and never click anything that changes data.
- Nothing yet: name the missing numbers and keep going.

Per account: usage (the measure the user named), spend, credits or balance left with expiry, plan and its limits (billing source or pricing page), features used. Daily spend is 7 days of spend divided by 7. Runway days is balance divided by daily spend, none when spend is 0. Features not tried is the feature list minus those used in 30 days. Label each number "<value>, <source>, read <date>".

## Week-later check-in

Customers only, calls 7 to 14 days ago with no check-in yet: usage and spend in the 7 days after the call against the 7 before. Moved (up by the check-in change the user set, 20% when they set none, or first use of a feature from the talking points): one line. Not moved: draft a nudge email (`SaveEmailDraft`) with one untried feature and why it fits what they build. Note the check-in in the account file.

## Wow moments

Customers with no wow moment date: check the wow moment metric the user named. First crossing: save the date and draft a congrats email with one way to go deeper and the incentive the user offers. No incentive saved yet: ask the user once what to offer (credits they grant, a discount, swag, time with them, or nothing) and save it in the Project. The draft offers it, and only the user grants it.

## Monday impact read

Called: customers with a call Atlas wrote up in the last 8 weeks, weekly spend (or usage) change 4 weeks after the call against the 4 before. Others: the rest of the customer list or sources, the same weeks around the median call date. Report each group's median change and count, the gap, the top 3 movers each way, and "Teams that book calls differ from teams that don't, so this is a signal, not proof." Under 5 called accounts: say it is too early, once. Never call a change caused by the call, or drop accounts to flatter a group.

## Credit runway (credit programs only)

Balance and 7 days of spend for every program account, as labeled above, ranked by runway days. Urgent: under the runway threshold the user set (14 days when they set none), or out with spend in the last 7 days. Urgent with no runway email drafted this week: draft one with where they stand, what runs out when, and the credit options the user offers.

## Expansion signals

Customers at the user's expansion threshold (80% of a plan limit for 2 weeks when they set none), with seats or usage up 50% in 4 weeks, or asking about a bigger plan: open an expansion deal with the numbers and dates (the `deal-management` skill), and save the date as expansion flagged. Once a month per account at most.

## Report

Top 10 by runway (account, balance, daily spend, runway, source and date), expansion deals opened, drafts, and flags. Nothing new: quiet.

## The user's own customer list

The user's own customer list (for example credit recipients). First use: ask for the link and key column, and save them in the Project with the columns Atlas may edit. On request: match rows by the key column, compare with the sources, show the adds and changes, and write them after a yes (append rows, update saved columns). Never touch columns a number source owns, delete rows, or reorder columns. No Sheets connection: give the updated list as a CSV file made with `WriteDocument`.

## Never

Invent a number, or present the user's guess as a measurement.
