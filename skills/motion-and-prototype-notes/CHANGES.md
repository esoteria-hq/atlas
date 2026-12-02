# What changed from the captured text

The text is the 'Motion and prototype notes' skill of Grok Bot's marketplace template figma-bro, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "1. Read the prototype:" → "1. Read the prototype (ReadFigmaFile on the file and its flow's starting frame):" — Names Atlas's Figma read.
- "Save under design handoff." → "Save it in `design-handoff/`, the folder the `frame-to-build-spec` skill keeps in the Project selected for this work, with the frame name and the date." — figma bro kept its notes in its own folder; files that last across Atlas's runs live in a Project, beside the specs.

## Frontmatter

- `name` is motion-and-prototype-notes, Atlas's name for the template's 'Motion and prototype notes', in kebab-case.
- `description` was rewritten: Atlas's says when to load it in the user's words and which sibling is for what (skills/README.md).
