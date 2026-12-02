# What changed from the captured text

The text is the 'Weekly ad review' skill of Grok Bot's marketplace template apple-search-ads-review, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "This week's harvest and negative candidates from the search terms and negatives skill, and the bid changes from bids and budgets." → "This week's harvest and negative candidates from search-terms-and-negatives, and the bid changes from bids-and-budgets." — Atlas's names for the template's sibling skills, which Skill loads.
- "Save the dated review under the Apple Search Ads folder and attach it, then deliver it to the destination they picked. Anything that posts or emails goes to them as a draft first." → "Save the dated review in an `apple-search-ads/` folder in the Project selected for this work (project_list). With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it. Attach it to your reply (PublishFile, then the file on a MEDIA: line), then deliver it where the user asked. A post or an email goes out only through its review card." — Grok's bot kept its files in its own folder, which every run of the bot shares; an Atlas task's folder is its own, so files that last live in a Project. A post or an email waits on its action's review card in Atlas, not on a draft the user answers in chat.

## Frontmatter

- `name` is weekly-ad-review, Atlas's name for the template's 'Weekly ad review', in kebab-case.
- `description` was rewritten: The template's routine doesn't come with the skill; the user sets up a routine by asking, and Skill finds a skill by its description.
