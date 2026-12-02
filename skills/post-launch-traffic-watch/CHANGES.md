# What changed from the captured text

The text is the 'traffic-watch' skill of Grok Bot's marketplace template performance-marketer, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "1. Open the campaign in the signed-in platform interface." → "1. Have a computerUse Subagent through Task open the campaign in the signed-in platform interface." — The template's bot worked its own browser; the run that loads this skill hands every browser step to a computerUse Subagent through Task (see "Browser steps go to a computerUse Subagent").
- "when the daily routine fires," → "when a daily routine the user set up runs," — The template's routines don't come with its skills; the user sets up a routine by asking.
- "follow the session expiry path in connect-accounts: say it, ask once for a fresh sign in," → "follow the session expiry path in read-dashboards-without-a-connector: say it, ask once for a fresh sign in with Take over (RequestTakeOver)," — The template's connect-accounts is merged into Atlas's read-dashboards-without-a-connector; the user signs in to a site on the cloud computer's screen through Take over and hands back.
- "At or over the cap, pause the campaign immediately, screenshot the paused state, and report it in the same turn." → "At or over the cap, propose the pause at once: have a computerUse Subagent through Task put the campaign's pause button on a `ProposeElementClick` card, screenshot the status, and report it in the same turn, saying the pause waits on its card in the chat for the user's click." — spec.md (Approvals): the traffic watch proposes a pause on a card; it never pauses a live campaign on its own. Only a computerUse Subagent holds ProposeElementClick (see "Browser steps go to a computerUse Subagent").
- "pauses every live campaign in this test on that turn, on every platform it runs on. Pause first, report second, with the screenshot of the paused status. Never ask for confirmation before pausing." → "sends a computerUse Subagent through Task to put the pause button of every live campaign in this test on a `ProposeElementClick` card that turn, on every platform it runs on. Propose first, report second, with the screenshot of the status. Don't ask in the chat whether to pause: the card is the one confirmation, and the campaign keeps spending until the user clicks it." — spec.md (Approvals): the pause is proposed on a card, not done on a word in the chat. Only a computerUse Subagent holds ProposeElementClick (see "Browser steps go to a computerUse Subagent").

## Browser steps go to a computerUse Subagent

- Since 1 Nov the run that loads this skill, the chat or a routine run, never clicks, types or scrolls in the browser: every browser step goes to a computerUse Subagent through Task, and only that Subagent holds ProposeElementClick, so a click card it proposes waits in the chat for the user (atlas/harness/delegating_prompt.py, the Screen rule; atlas/tools/offered_toolsets.py, drives_the_screen). The template's bot worked its own browser ("my browser"), and Atlas's first import had the reader work the cloud computer's browser and put buttons on ProposeElementClick cards itself, so those lines now hand that step to a computerUse Subagent through Task, which proposes the click. Each such line is listed under Replaced or Added.

## Frontmatter

- `name` is post-launch-traffic-watch, Atlas's name for the template's 'traffic-watch': a name that says it watches a paid ad campaign after its launch.
- `description` was rewritten: the template's daily routine doesn't come with the skill, and it paused on its own; in Atlas the pause is proposed on a card. Naming ads and ad spend lets Skill find it.
