# What changed from the captured text

The text is the 'Build the event brief' skill of Grok Bot's marketplace template event-producer, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "then save it and start the run of show in the same reply." → "then save it and start the run of show (the `run-of-show` skill) in the same reply." — Names Atlas's name for the template's Run of show skill.
- "Save under the event folder as the event brief. One folder per event, named for the event and its date." → "Save it as the event brief in the event's folder, `events/<event>-<date>/`, in the Project selected for this work (project_list): one folder per event, named for the event and its date. With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its working files in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so files that last live in a Project.

## Added

- "Offer once the routines that keep an event on track: a countdown check each weekday morning, a day-of brief on the morning of the event, and a recap draft two days after, all in the user's timezone. Set up only the ones they say yes to, with the `writing-routines` skill." — The template offered these three routines from its Getting started skill, which isn't imported (the manifest's note); in Atlas a routine is set up by asking, through writing-routines.

## Frontmatter

- `name` is build-the-event-brief, Atlas's name for the template's 'Build the event brief', in kebab-case.
- `description` was rewritten: The template's description never says what an event is or that this starts planning one; Skill finds a skill by its description, so it names the kinds of event and the words a user asks for event planning in.
