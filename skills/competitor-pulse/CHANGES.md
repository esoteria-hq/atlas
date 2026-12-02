# What changed from the captured text

The text is the 'pulse' skill of Grok Bot's marketplace template stalk-bot, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "1. Re-read the BASELINE memory entry and every competitor's dossier index." → "1. Re-read the baseline (`dossiers/_us/baseline.md`, from the competitive-profile-us skill) and every competitor's dossier index." — Grok's bot kept the baseline as a memory entry; in Atlas it is a file in the Project's dossiers.
- "run the enabled modules: snapshot-site (website, pricing, changelog, positioning, open roles), read-the-mail (newsletter, sequence), watch-x (shipped timeline, positioning, complaints)." → "run the enabled modules: competitor-site-snapshot (website, pricing, changelog, positioning, open roles), competitor-mail-read (newsletter, sequence), competitor-x-watch (shipped timeline, positioning, complaints)." — The stalk-bot skill it names has an Atlas name that says what it does.
- "Product walkthrough is not re-run in a pulse; the deep-dive routine handles that." → "Product walkthrough is not re-run in a pulse; competitor-product-walk runs when the user asks, or in a deep-dive routine they set up." — The template's deep-dive routine doesn't come with the skill; the user sets up a routine by asking.
- "(per competitor, from watch-x cross-referenced with the changelog)" → "(per competitor, from competitor-x-watch cross-referenced with the changelog)" — The stalk-bot skill it names has an Atlas name that says what it does.
- "9. Deliver in this chat, or to the Slack channel saved in setup." → "9. Deliver in this chat, or to the Slack channel the user named (DraftExternalMessage, on its card)." — The template's setup doesn't come with the skill; a Slack post goes through its review card.
- "`/workspace/dossiers/_us/`" → "`dossiers/_us/`" — The bot's folder becomes the Project's `dossiers/` folder (the dossiers line above).
- "When /workspace/dossiers/_us/in" → "When dossiers/_us/in" — The bot's folder becomes the Project's `dossiers/` folder (the dossiers line above).
- "7. Update `/workspace/dossiers/<competitor" → "7. Update `dossiers/<competitor" — The bot's folder becomes the Project's `dossiers/` folder (the dossiers line above).
- "/workspace/dossiers/" → "dossiers/" — The bot's folder becomes the Project's `dossiers/` folder (the dossiers line above).

## Added

- "The dossiers are a folder, `dossiers/`, in the Project selected for this work (project_list): one folder per competitor, `_us/` for the user's own company. With no Project selected, keep them in this task's folder and tell the user they won't carry into another chat until they select a Project for it." — Grok's bot kept its dossiers in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so dossiers that last live in a Project.

## Browser steps go to a computerUse Subagent

- Since 1 Nov the run that loads this skill, the chat or a routine run, never clicks, types or scrolls in the browser: every browser step goes to a computerUse Subagent through Task, and only that Subagent holds ProposeElementClick, so a click card it proposes waits in the chat for the user (atlas/harness/delegating_prompt.py, the Screen rule; atlas/tools/offered_toolsets.py, drives_the_screen). The template's bot worked its own browser ("my browser"), and Atlas's first import had the reader work the cloud computer's browser and put buttons on ProposeElementClick cards itself, so those lines now hand that step to a computerUse Subagent through Task, which proposes the click. Each such line is listed under Replaced or Added.

## Frontmatter

- `name` is competitor-pulse, Atlas's name for the template's 'pulse': a name that says what it does (the spec's own example: `pulse` becomes `competitor-pulse`).
- `description` was rewritten: the template's named its own scheduled pulse; add-competitor and drop-competitor, merged in, are part of the job now.

## Merged: stalk-bot's `add-competitor`

Adding a competitor is watch-list upkeep for the pulse, as the manifest's note says: its five steps come in as a section, with the identity ladder and setup widget replaced by Atlas's routes.

## Added

- "## Add a competitor (when the user names a new one) 1. Ask which modules to run (SendToUser, type widget) unless the user said "same as the others". 2. Use the research identity and alias of the competitor-newsletter-signup skill. 3. Create `dossiers/<competitor>/` with index.md, subscriptions.md, snapshots/, and empty module files. 4. Run competitor-newsletter-signup, competitor-site-snapshot, and competitor-x-watch once. Queue competitor-product-walk if the product module is on and offer to run it now. 5. Report the first-pass lines. Add the competitor to the pulse list, `dossiers/pulse-list.md`." — Add-competitor's steps, too thin for a skill of their own (the manifest's note).

## Not taken

- "1. Ask for modules (same widget as setup)" — Atlas asks with SendToUser (type widget); the template's setup doesn't come with it.
- "2. Provision the research identity via the identity ladder in memory." — The research identity is competitor-newsletter-signup's AgentMail inbox.

## Merged: stalk-bot's `drop-competitor`

Dropping a competitor is the other half of watch-list upkeep: its steps come in as a section, without the teammate identity bot.

## Added

- "## Drop a competitor (when the user stops watching one) 1. Confirm which competitor. 2. Unsubscribe the research identity from every confirmed list in subscriptions.md: have a computerUse Subagent through Task open each List-Unsubscribe link in the browser, and a form it shows goes out through its card (ProposeElementClick). 3. Move `dossiers/<competitor>/` to `dossiers/_archive/<competitor>-<date>/`. 4. Remove it from the pulse list and the feature matrix. 5. Report in two lines." — Drop-competitor's steps (the manifest's note: fold into pulse); its browser step goes to a computerUse Subagent (see "Browser steps go to a computerUse Subagent").

## Not taken

- "If a teammate identity bot holds the inbox, send AUTH REQUEST need unsubscribe." — Atlas has no teammate bots.
