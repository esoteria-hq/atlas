# What changed from the captured text

The text is the 'ebr-deck' skill of Grok Bot's marketplace template ebr-value-deck-builder, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "2. Calls (Gong, if connected):" → "2. Calls (Atlas's own recordings through ReadMeetingTranscript, or Gong if connected):" — Atlas records meetings itself and reads Fireflies; Gong and Granola come through hosted connectors.
- "Apply the brand profile from `brand-kit`, generate the pptx, run `pptx-compat`, and deliver the file" → "Apply the brand profile from `deck-brand-kit`, build the deck by the `slides` skill, which draws and looks at every slide, and deliver the file" — The slides skill is Atlas's deck workflow (Grok Bot's own): WriteDocument builds each slide on a layout of the start deck, with charts and speaker notes, and checks every slide; the template's pptx-compat skill is merged into Atlas's pptx skill. brand-kit is deck-brand-kit in Atlas.

## Added

- "The `slides` skill's stops hold here as for any new deck: send the outline and stop for their yes, then the look and the storyboard. Only their own words, such as "just make it", skip them; a brief to a Subagent never says one shot unless they did." — Asked for an EBR and a recap deck, Atlas built each in one shot, telling the Subagent "This is a one-shot build: no outline approval" and that the user had already seen the slide text, though the user never asked for one shot (PR #262's run); the outline is the user's to approve, by the `slides` skill.

## Can't-do lines added

None: the `slides` skill builds a deck on its template's layouts, with charts and speaker notes.

## Frontmatter

- `name` is ebr-deck, Atlas's name for the template's 'ebr-deck'.
- `description` was rewritten: the template's description, naming QBR beside EBR, the words a user asks for this deck in.
