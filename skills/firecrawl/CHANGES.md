# What changed from the captured text

The text is Firecrawl's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

- "(already installed alongside this CLI skill)" — Twice, after the `firecrawl-build` and `firecrawl-workflows` skills: false about Atlas, which bundles neither (both are marked missing).

## Renamed beyond single names

- Each link to another of the plugin's skills, `[<text>](../<skill>/SKILL.md)` or a file in it, became "the `<Atlas name>` skill" or "<file> in the `<Atlas name>` skill", a section it pointed at kept as `#<anchor>` (spec, Copying rules: a link to another imported skill is rewritten to its Atlas name).
- "use the `firecrawl-build` skills" and "use the `firecrawl-workflows` skills" are marked (missing): the capture holds neither plugin family, which the CLI's `firecrawl init` installs.
- "beyond what Claude can do natively with built-in tools" became "beyond what Atlas can do natively with built-in tools". The plugin's host assistant is Atlas here (mapping table: the bot → Atlas).

## Replaced

- "Search, scrape, and interact with the web via the Firecrawl CLI. Use this skill whenever the user wants to search the web, find articles, research a topic, look something up online, scrape a webpage, grab content from a URL, get data from a website, crawl documentation, download a site, or interact with pages that need clicks or logins. Also use when they say "fetch this page", "pull the content from", "get the page at https://", or reference external websites. This provides real-time web search with full page content and interact capabilities — beyond what Atlas can do natively with built-in tools. Do NOT trigger for local file operations, git commands, deployments, or code editing tasks." → "Scrape, crawl, map, download or interact with web pages via the Firecrawl CLI, when the user asks for Firecrawl's command-line tool by name. Atlas can't run the CLI yet: research a site through the connected Firecrawl API (the using-firecrawl skill) and search the web with Atlas's own tools. Do NOT trigger for local file operations, git commands, deployments, or code editing tasks." — The captured description claimed every web search, page lookup and URL fetch, which in Atlas belong to its own tools and the connected Firecrawl API (skills/using-firecrawl/SKILL.md: never run the Firecrawl CLI); it now triggers only when the user names Firecrawl's CLI.

## Can't-do lines added

- Atlas can't do this step yet: the Firecrawl CLI (at the top)
- Atlas can't do this step yet: the Firecrawl CLI (above the keyless free tier)

## Frontmatter

- `name` is the plugin's own, firecrawl, which already starts with the app's name.
- `allowed-tools` is dropped: Atlas's frontmatter is `name`, `description` and `requires_tools`, and Atlas offers its own tools to a run; a skill doesn't widen them.
