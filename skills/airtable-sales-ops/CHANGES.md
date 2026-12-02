# What changed from the captured text

The text is Airtable's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "`show-airtable-link`" became "`airtable-show-airtable-link`". A sibling skill is named by its Atlas name, `<app>-<skill>` (16 times, in SKILL.md and its references).
- "`agent-activity-log`" became "`airtable-agent-activity-log`". A sibling skill is named by its Atlas name, `<app>-<skill>` (3 times, in SKILL.md and its references).
- "WebFetch ZoomInfo's MCP documentation" became "Fetch ZoomInfo's MCP documentation with WebFetch". references/integrations.md. Fetch with WebFetch: Grok's WebFetch is Atlas's WebFetch (mapping table); the sentence keeps its verb.
- "WebFetch Apollo's MCP documentation" became "Fetch Apollo's MCP documentation with WebFetch". references/integrations.md. Fetch with WebFetch: Grok's WebFetch is Atlas's WebFetch (mapping table); the sentence keeps its verb.
- "(WebFetch the relevant page for any non-trivial layout)" became "(fetch the relevant page with WebFetch for any non-trivial layout)". references/schema-shapes.md. Fetch with WebFetch: Grok's WebFetch is Atlas's WebFetch (mapping table); the sentence keeps its verb.
- The short word for a sales representative, the vendor's word for a team's salespeople, became "Seller", "salespeople", "salesperson", "seller", "sellers", "tenant representation" (27 times, in SKILL.md and its references, a field name among them). Atlas's words call the person Atlas works for the user and never use that short word (tests/harness/test_the_user_in_model_words.py); here it means a team's salespeople (or, once, a tenant's representation in real estate), so it becomes the plain word for the role.

## Can't-do lines added


## Frontmatter

- `name` is airtable-sales-ops, Atlas's name for the plugin's sales-ops: a plugin skill is named `<app>-<skill>` unless its name already starts with the app's.
- `license`, `metadata` are dropped: Atlas's frontmatter is `name`, `description` and `requires_tools`; the licence (`license: MIT`) is recorded in SOURCE.json.
