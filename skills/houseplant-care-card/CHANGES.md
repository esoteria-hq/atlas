# What changed from the captured text

The text is the 'Houseplant care card' skill of Grok Bot's marketplace template flora, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

- "--- name: Houseplant care card description: >- use this when making a generalized species care card after the owner named the plant and said yes, including first-run when render.py did not copy ---" — The captured text repeats the skill's own frontmatter; the package's frontmatter is Atlas's.
- "The helper script does not copy with a template. On first-run, write `render.py` from this skill if it is missing." — The helper ships in the package as a script, so there is nothing to write.
- "3. Warn that a card uses more weekly usage than a text note. No dollar amount." — Grok's weekly plan usage; Atlas has no weekly usage a card draws on.
- "5. If `render.py` is missing, write it from the helper source below." — The helper ships in the package as a script, so there is nothing to write.

## Replaced

- "- Save as `/workspace/plants/cards/<slug>.png`" → "- Save as `cards/<slug>.png` in the journal's `plants/` folder in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the owner it won't carry into another chat until they select a Project for it" — Grok's bot kept the journal on its own computer, which every run shares; an Atlas task's folder is its own, so a journal that lasts lives in a Project.
- "- Helper: `/workspace/notes/templates/flora-care-card/render.py` (write it from this skill if missing)" → "- Helper: `scripts/render.py` in this package, run with RunSkillHelper" — The helper moved out of the Markdown into the package (spec.md, Helper scripts).
- "- Blank layout: `/workspace/plants/cards/_template.png` (created by running the helper with no portrait)" → "- Blank layout: `cards/_template.png` (created by running the helper with no portrait)" — The path is the journal's folder, as above.
- "6. Run `render.py` to typeset" → "6. Run `scripts/render.py` with RunSkillHelper to typeset" — Atlas runs a package's helper with RunSkillHelper.
- "8. No extra plugin. Higgsfield is optional and not required." → "8. No extra connector is needed." — Grok's plugins are Atlas's connectors; Higgsfield is a Grok plugin Atlas doesn't have.
- "## Helper source This Python file does not copy with a template. If it is missing, write it to `/workspace/notes/templates/flora-care-card/render.py` exactly." → "## Helper `scripts/render.py` in this package composes the card: its `render` function typesets a card's facts and portrait, and run on its own it writes the blank layout. Run it with RunSkillHelper." — The helper moved out of the Markdown into the package (spec.md, Helper scripts).
- "4. Generate **only the plant portrait** with the built-in image generator:" → "4. Generate **only the plant portrait** with `GenerateImage`:" — Atlas's image generator is GenerateImage (2026-11-03 verification, issue 72).

## Moved to scripts

- The code block after "/flora-care-card/render.py` exactly." is `scripts/render.py`, byte for byte (its sha256 is in SOURCE.json); the steps run it with RunSkillHelper.

## Can't-do lines added

- Atlas can't do this step yet: a template helper's own folders

## Frontmatter

- `name` is houseplant-care-card, Atlas's name for the template's 'Houseplant care card', in kebab-case.
- `description` was rewritten: the captured description named the helper not copying with a template, which no longer applies: it ships in the package.

## Can't-do lines removed

- "generating images" above "6. Run `scripts/render.py` with RunSkillHelper to typeset the facts on…": Atlas makes pictures with GenerateImage (2026-11-03 verification, issue 72).
