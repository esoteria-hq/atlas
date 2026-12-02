# What changed from the captured text

The text is the 'ad-and-creative-analysis' skill of Grok Bot's marketplace template market-researcher, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "Every weekly brief, on demand when the user asks what a competitor is running, and for the Beat 4 first proof." → "Every weekly brief, and on demand when the user asks what a competitor is running." — The Beat 4 first proof is a step of the template's setup wizard, which isn't imported.
- "(only when signed in per connect-accounts, read only)" → "(only when signed in per read-dashboards-without-a-connector, read only)" — The template's connect-accounts is merged into Atlas's read-dashboards-without-a-connector.
- "validated per connect-accounts." → "validated per read-dashboards-without-a-connector." — The template's connect-accounts is merged into Atlas's read-dashboards-without-a-connector.
- "under the working root," → "under the working root (market-capture-and-report)," — The working root is set in market-capture-and-report, now a separate skill.
- "When it is attached in chat, attach a grid composed by theme rather than 30 loose images." → "When it is attached in chat (PublishFile, then the file on a MEDIA: line), attach a grid composed by theme rather than 30 loose images." — Atlas attaches a file to its reply with PublishFile and a MEDIA: line.

## Frontmatter

- `name` is ad-and-creative-analysis, Atlas's name for the template's 'ad-and-creative-analysis'.
- `description` is the template's own description of the skill.
