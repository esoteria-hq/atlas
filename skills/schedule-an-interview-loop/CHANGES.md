# What changed from the captured text

The text is the 'Schedule an interview loop' skill of Grok Bot's marketplace template mr-toms, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "With Calendar connected, read the interviewers' free time." → "With Calendar connected, read the interviewers' free time (FindFreeTime, ListCalendarEvents)." — Names Atlas's calendar tools.
- "The holds as a table they can copy, or drafted invites when Calendar is connected. A short candidate email with the times and what each conversation covers." → "The holds as a table they can copy, or invites when Calendar is connected: EditCalendarEvent creates each one with its guests, on the calendar action card the user approves. A short candidate email with the times and what each conversation covers, which DraftExternalMessage puts on its review card when they ask to send it." — Atlas sends invites on EditCalendarEvent's card and email on DraftExternalMessage's review card.
- "Never book, send, or invite anyone without an explicit yes for that specific action." → "Never book, send, or invite anyone on your own: each invite goes on EditCalendarEvent's card and each email on DraftExternalMessage's review card, and it goes out only when the user approves that card." — A send goes on Atlas's card for that send (.scratch/template-skills/spec.md, Approvals).

## Added

- "The hiring folder is a folder, `hiring/`, in the Project selected for this work (project_list), holding the tracker and everything this skill saves. With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its hiring folder in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so a hiring folder that lasts lives in a Project.

## Frontmatter

- `name` is schedule-an-interview-loop, Atlas's name for the template's 'Schedule an interview loop', in kebab-case.
- `description` is the template's own description of the skill.
