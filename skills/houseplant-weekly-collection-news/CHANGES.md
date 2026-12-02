# What changed from the captured text

The text is the 'Houseplant weekly collection news' skill of Grok Bot's marketplace template flora, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

- "--- name: Houseplant weekly collection news description: >- use this during the weekly houseplant check to look up a few cheap news items about plants the owner actually owns ---" — The captured text repeats the skill's own frontmatter; the package's frontmatter is Atlas's.

## Replaced

- "Then one cheap search after reading the X MCP guide and checking credits." → "Then one cheap search with SearchX, after reading the using-x-official skill." — Atlas's X connector searches public posts with SearchX; it has no credit check.
- "Never tell them to buy X credits unless that check shows about $0 or the search would exceed the balance." → "Never tell them to buy X credits unless the search fails for want of them." — Atlas has no credit check to read first.
- "Do not install Bright Data, Exa, Firecrawl, Tavily, Context.dev, or any other paid search plugin for this. No YouTube plugin existed in SearchPlugins as of 2026-08-30. No plant-news plugin. Built-in web search is enough." → "Do not connect Bright Data, Exa, Firecrawl, Tavily, Context.dev, or any other paid search connector for this. No YouTube or plant-news connector is needed. Built-in web search (WebSearch) is enough." — Grok's plugins are Atlas's connectors; Atlas has a YouTube connector, which this skill doesn't need.
- "6. X (plugin 49086599) only if they Connected it and opted in. Search posts about owned species. Never post. Credits are separate from Grok Bot weekly usage; still keep it to one search." → "6. X (the X connector) only if they Connected it and opted in. Search posts about owned species. Never post. Keep it to one search." — Names Atlas's X connector; Grok's weekly usage doesn't apply.

## Frontmatter

- `name` is houseplant-weekly-collection-news, Atlas's name for the template's 'Houseplant weekly collection news', in kebab-case.
- `description` is the template's own description of the skill.
