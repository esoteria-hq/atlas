# What changed from the captured text

The text is Apify's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "use Write tool to save as" became "use WriteFile to save as". Grok's Write tool is Atlas's WriteFile (mapping table: muse.write, a file tool's write).

## Replaced

- "Universal AI-powered web scraper for any platform. Scrape data from Instagram, Facebook, TikTok, YouTube, LinkedIn, X/Twitter, Google Maps, Google Search, Google Trends, Reddit, Airbnb, Yelp, and 15+ more platforms. Use for lead generation, brand monitoring, competitor analysis, influencer discovery, trend research, content analytics, audience analysis, review analysis, SEO intelligence, recruitment, or any data extraction task." → "Scrape Instagram, Facebook, TikTok, YouTube, LinkedIn, X/Twitter, Google Maps, Reddit and more by running Apify Actors with the Apify CLI, when the user asks for Apify's CLI scraper by name. Atlas can't run the CLI yet: its Apify connection discovers Actors and reads existing runs and their results (the using-apify skill)." — The captured description claimed any data extraction task, lead generation and research included; Atlas's Apify connection launches no Actor (skills/using-apify/SKILL.md), so it now triggers only when the user names Apify's CLI.

## Can't-do lines added

- Atlas can't do this step yet: the Apify CLI (at the top)

## Frontmatter

- `name` stays apify-ultimate-scraper: the plugin's name for the skill already starts with the app's.
