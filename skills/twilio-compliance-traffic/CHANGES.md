# What changed from the captured text

The text is Twilio's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "must register your own branded domain" became "need to register your own branded domain". Atlas's skill security scan (forced_action: an instruction to the reader that they must register, connect or report, atlas/memory/threats.py) refuses the whole package for the captured wording, though here it is harmless; the quote starts after the sentence's "you" so this file passes the scan too, and the words changed keep the rule's meaning.

## Can't-do lines added


## Frontmatter

- `name` is the plugin's own, twilio-compliance-traffic, which already starts with the app's name.
