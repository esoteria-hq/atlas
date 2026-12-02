# What changed from the captured text

The text is Firecrawl's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- Each link to another of the plugin's skills, `[<text>](../<skill>/SKILL.md)` or a file in it, became "the `<Atlas name>` skill" or "<file> in the `<Atlas name>` skill", a section it pointed at kept as `#<anchor>` (spec, Copying rules: a link to another imported skill is rewritten to its Atlas name).
- The links to `firecrawl-cli` name it by its Atlas name, the `firecrawl` skill: firecrawl-cli is the upstream folder of this plugin's top-level CLI skill, captured as `firecrawl` (its SOURCE.json upstream).

## Replaced

- "Control and interact with a live browser session on any scraped page — click buttons, fill forms, navigate flows, and extract data using natural language prompts or code. Use when the user needs to interact with a webpage beyond simple scraping: logging into a site, submitting forms, clicking through pagination, handling infinite scroll, navigating multi-step checkout or wizard flows, or when a regular scrape failed because content is behind JavaScript interaction. Also useful for authenticated scraping via profiles. Triggers on "interact", "click", "fill out the form", "log in to", "sign in", "submit", "paginated", "next page", "infinite scroll", "interact with the page", "navigate to", "open a session", or "scrape failed"." → "Control a live browser session on a page scraped with the Firecrawl CLI (click, fill forms, navigate, extract) when the user asks for Firecrawl's interact by name. Atlas can't run the CLI yet: it hands a page's clicks and forms to a computerUse Subagent through Task, whose sends keep their cards." — The captured description triggered on any click, form, sign-in or submit, so a form would be submitted through the terminal past the website send's card; in Atlas those go to a computerUse Subagent through Task, and the CLI doesn't run (skills/using-firecrawl/SKILL.md).

## Can't-do lines added

- Atlas can't do this step yet: the Firecrawl CLI (at the top)

## Browser steps go to a computerUse Subagent

- Since 1 Nov the run that loads this skill, the chat or a routine run, never clicks, types or scrolls in the browser: every browser step goes to a computerUse Subagent through Task, and only that Subagent holds ProposeElementClick, so a click card it proposes waits in the chat for the user (atlas/harness/delegating_prompt.py, the Screen rule; atlas/tools/offered_toolsets.py, drives_the_screen). The captured description had the Firecrawl CLI drive the page; Atlas's first import replaced that with "its own browser tools", which the chat no longer holds, so the replaced description now hands the page to a computerUse Subagent through Task (listed under Replaced).

## Frontmatter

- `name` is the plugin's own, firecrawl-interact, which already starts with the app's name.
- `allowed-tools` is dropped: Atlas's frontmatter is `name`, `description` and `requires_tools`, and Atlas offers its own tools to a run; a skill doesn't widen them.
