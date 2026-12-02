# What changed from the captured text

The text is the 'Private houseplant journal' skill of Grok Bot's marketplace template flora, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

- "--- name: Private houseplant journal description: >- use this when creating or updating the private houseplant journal on the houseplant care Bot’s Grok Bot computer, including first-run when the helper script did not copy ---" — The captured text repeats the skill's own frontmatter; the package's frontmatter is Atlas's.
- "6. Then do the journal walkthrough from the Houseplant care first-run skill." — The template's first-run skill isn't imported (Grok bot onboarding).

## Replaced

- "Use this when creating or updating the private houseplant journal on this Bot's Grok Bot computer. The journal files and the helper script do not copy with a template. On first-run, write the helper from this skill, then build an empty book, then show pictures." → "Use this when creating or updating the private houseplant journal on the cloud computer. On first-run, build an empty book with the helper, then show pictures." — The journal lives on Atlas's cloud computer, and the helper ships in the package.
- "On this Bot's Grok Bot computer, not the owner's Windows PC. `/workspace/plants/` (`index.html`, `plants.json`, `photos/`, `cards/`). Private. Not live." → "On the cloud computer, not the owner's own computer: a `plants/` folder (`index.html`, `plants.json`, `photos/`, `cards/`) in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the owner it won't carry into another chat until they select a Project for it. Private. Not live." — Grok's bot kept the journal on its own computer, which every run shares; an Atlas task's folder is its own, so a journal that lasts lives in a Project.
- "Open `index.html` in the browser on this computer so they can click around. Tell them, in the desktop app: click my name at the top of this chat, then click the computer preview to open it full screen (or Cmd+Shift+I, then the preview). Do not invent another menu. Also send a cover picture in chat." → "Open `index.html` in the cloud computer's browser so they can click around. Do not invent a menu for them to find it. Also send a cover picture in chat (Screenshot)." — The steps to open the bot's computer preview are Grok's app's; Atlas shows the user a picture with Screenshot.
- "1. Create `/workspace/plants/`, `photos/`, `cards/`. 2. If `/workspace/notes/templates/flora-care-card/generate_journal.py` is missing, write it from the helper source in this skill. 3. Write `/workspace/plants/plants.json`" → "1. Create `plants/`, `photos/`, `cards/` where the journal lives (above). 2. The helper is `scripts/generate_journal.py` in this package. 3. Write `plants/plants.json`" — Grok's bot kept the journal on its own computer, which every run shares; an Atlas task's folder is its own, so a journal that lasts lives in a Project. The helper ships in the package as a script, so there is nothing to write.
- "4. Run `python3 /workspace/notes/templates/flora-care-card/generate_journal.py`." → "4. Run `scripts/generate_journal.py` with RunSkillHelper." — Atlas runs a package's helper with RunSkillHelper.
- "Open `index.html` on this computer, screenshot the card" → "Open `index.html` in the cloud computer's browser, screenshot the card (Screenshot)" — Atlas shows the user a picture with Screenshot.
- "Do not publish without an explicit yes. SearchPlugins first. Say what would go public." → "Do not publish without an explicit yes. Say what would go public." — Grok looked for a publishing plugin first; Atlas has no way to publish a page at a public link yet (the can't-do line below).
- "## Helper source This Python file does not copy with a template. If it is missing, write it to `/workspace/notes/templates/flora-care-card/generate_journal.py` exactly, then run it." → "## Helper `scripts/generate_journal.py` in this package builds `index.html` from `plants.json`. Run it with RunSkillHelper." — The helper moved out of the Markdown into the package (spec.md, Helper scripts).

## Moved to scripts

- The code block after "exactly, then run it." is `scripts/generate_journal.py`, byte for byte (its sha256 is in SOURCE.json); the steps run it with RunSkillHelper.

## Can't-do lines added

- Atlas can't do this step yet: in-page JavaScript
- Atlas can't do this step yet: a template helper's own folders
- Atlas can't do this step yet: public pages

## Frontmatter

- `name` is private-houseplant-journal, Atlas's name for the template's 'Private houseplant journal', in kebab-case.
- `description` was rewritten: the captured description placed the journal on the bot's own computer and named the helper not copying with a template; neither applies in Atlas.
