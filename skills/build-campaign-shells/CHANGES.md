# What changed from the captured text

The text is the 'build-shells' skill of Grok Bot's marketplace template performance-marketer, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "verified this session per connect-accounts." → "verified this session per read-dashboards-without-a-connector." — The template's connect-accounts is merged into Atlas's read-dashboards-without-a-connector; the user signs in to a site on the cloud computer's screen through Take over and hands back.
- "I work the web interface in my browser the way a person would, on the session the user signed in." → "I hand the web interface to a computerUse Subagent through Task, which works it in the cloud computer's browser the way a person would, on the session the user signed in with Take over (RequestTakeOver)." — Atlas works a signed-in site in the cloud computer's browser, the user signing in through Take over, and the run that loads this skill hands every browser step to a computerUse Subagent through Task (see "Browser steps go to a computerUse Subagent").
- "If the session has died, run connect-accounts rather than guessing." → "If the session has died, ask the user to sign in again with Take over (RequestTakeOver), per read-dashboards-without-a-connector, rather than guessing." — The template's connect-accounts is merged into Atlas's read-dashboards-without-a-connector; the user signs in to a site on the cloud computer's screen through Take over and hands back.
- "9. Write what happened to /workspace/ads/<platform>/<campaign-slug>/build-log.md:" → "9. Write what happened to `ads/<platform>/<campaign-slug>/build-log.md`, beside the review sheet:" — The build log lives with the review sheet, in the Project selected for the work.
- "Read them from the composer, per review-sheet, and never assume." → "Read them from the composer, per ad-review-sheet, and never assume." — Atlas's name for the template's review-sheet.
- "publishing a paused campaign is allowed and does not spend, and I say that in the same line. Where publishing would activate anything, I stop and the launch gate owns it." → "publishing a paused campaign is allowed and does not spend, and I say that in the same line; the computerUse Subagent still puts the publish button on a `ProposeElementClick` card the user approves in the chat. Where publishing would activate anything, I stop and the launch gate (ad-launch-gate) owns it." — Atlas's website send gate holds a publish button for the user's card, and only a computerUse Subagent holds ProposeElementClick (see "Browser steps go to a computerUse Subagent"); ad-launch-gate is Atlas's name for the template's launch-gate.
- "1. Write one file per campaign to /workspace/ads/<platform>/<campaign-slug>/import.csv, one row per entity, every status paused." → "1. Write one file per campaign to `ads/<platform>/<campaign-slug>/import.csv`, beside the review sheet, one row per entity, every status paused, and attach it to your reply (PublishFile, then the file on a MEDIA: line) so the user can import it." — The import file lives with the review sheet; the user gets it from the reply.

## Added

- "The launch goes through ad-launch-gate." — Atlas's name for the template's launch-gate.

## Browser steps go to a computerUse Subagent

- Since 1 Nov the run that loads this skill, the chat or a routine run, never clicks, types or scrolls in the browser: every browser step goes to a computerUse Subagent through Task, and only that Subagent holds ProposeElementClick, so a click card it proposes waits in the chat for the user (atlas/harness/delegating_prompt.py, the Screen rule; atlas/tools/offered_toolsets.py, drives_the_screen). The template's bot worked its own browser ("my browser"), and Atlas's first import had the reader work the cloud computer's browser and put buttons on ProposeElementClick cards itself, so those lines now hand that step to a computerUse Subagent through Task, which proposes the click. Each such line is listed under Replaced or Added.

## Frontmatter

- `name` is build-campaign-shells, Atlas's name for the template's 'build-shells': a name that says what the shells are: paused paid ad campaigns.
- `description` was rewritten: naming the paid ad campaign and the ad platform lets Skill find it for an ad build.
