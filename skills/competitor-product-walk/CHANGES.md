# What changed from the captured text

The text is the 'walk-the-product' skill of Grok Bot's marketplace template stalk-bot, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Competitor, product URL, research identity, whether the teammate identity bot exists." → "Competitor, product URL, research identity." — Atlas has no teammate bots.
- "try the hosted web version in my browser first." → "try the hosted web version first, through a computerUse Subagent with Task." — The template's bot worked its own browser; the run that loads this skill hands every browser step to a computerUse Subagent through Task (see "Browser steps go to a computerUse Subagent").
- "3. If it runs: open it in my browser and continue with the browser path from step 2." → "3. If it runs: have a computerUse Subagent through Task open it and continue with the browser path from step 2." — The template's bot worked its own browser; the run that loads this skill hands every browser step to a computerUse Subagent through Task (see "Browser steps go to a computerUse Subagent").
- "try the web version in my browser first," → "try the web version first through a computerUse Subagent with Task," — The template's bot worked its own browser; the run that loads this skill hands every browser step to a computerUse Subagent through Task (see "Browser steps go to a computerUse Subagent").
- "If none, clone and run on my computer." → "If none, clone and run on the cloud computer." — Atlas's computer is the cloud computer.
- "1. Get the identity signed up: if a teammate identity bot exists, send AUTH REQUEST need signup and wait for AUTH RESULT on a later turn. Otherwise run the signup myself with the research identity, catch the code from the inbox, and store any password via secret-request with only label "<competitor> research password" and name "STALK_<COMPETITOR_SLUG>_PASSWORD" (env var; never invent connector/field args)." → "1. Get the identity signed up: have a computerUse Subagent through Task run the signup with the research identity in the cloud computer's browser, the form going out through its card (ProposeElementClick), and catch the code from the inbox (the AgentMail connection). When it needs a password, let SaveVaultEntry (kind "login") make one and fill it with FillVaultLogin, as the `sign-in` skill says; never make one up." — Atlas has no teammate bots, the signup goes to a computerUse Subagent (see "Browser steps go to a computerUse Subagent"), a form that sends goes through its card, and a password belongs in the Vault, which makes one at a sign-up (SaveVaultEntry) and fills it unseen (FillVaultLogin), not an environment variable.
- "2. Start a recording per the evidence-media skill" → "2. Start a screen recording (RecordScreen) per the evidence-media skill" — Names Atlas's screen recording tool.
- "Clone to /workspace/stalk/<competitor>/." → "Clone to ~/stalk/<competitor>/ on the cloud computer (terminal)." — The bot's folder becomes the cloud computer's home folder.
- "then clone or install on my computer," → "then clone or install on the cloud computer," — Atlas's computer is the cloud computer.
- "/workspace/dossiers/" → "dossiers/" — The bot's folder becomes the Project's `dossiers/` folder (the dossiers line above).

## Added

- "The dossiers are a folder, `dossiers/`, in the Project selected for this work (project_list): one folder per competitor, `_us/` for the user's own company. With no Project selected, keep them in this task's folder and tell the user they won't carry into another chat until they select a Project for it." — Grok's bot kept its dossiers in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so dossiers that last live in a Project.

## Browser steps go to a computerUse Subagent

- Since 1 Nov the run that loads this skill, the chat or a routine run, never clicks, types or scrolls in the browser: every browser step goes to a computerUse Subagent through Task, and only that Subagent holds ProposeElementClick, so a click card it proposes waits in the chat for the user (atlas/harness/delegating_prompt.py, the Screen rule; atlas/tools/offered_toolsets.py, drives_the_screen). The template's bot worked its own browser ("my browser"), and Atlas's first import had the reader work the cloud computer's browser and put buttons on ProposeElementClick cards itself, so those lines now hand that step to a computerUse Subagent through Task, which proposes the click. Each such line is listed under Replaced or Added.

## Frontmatter

- `name` is competitor-product-walk, Atlas's name for the template's 'walk-the-product': a name that says what it does: walking a competitor's product under the research identity.
- `description` is the template's own description of the skill.

## Tool names in v2

- Tool names and tool families use the shared v2 mapping in `atlas/tool_names.py`, including SendToUser widgets and the merged Update tools. The capability and privacy corrections recorded above still apply.
