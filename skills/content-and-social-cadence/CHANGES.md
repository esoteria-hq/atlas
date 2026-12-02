# What changed from the captured text

The text is the 'content-and-social-cadence' skill of Grok Bot's marketplace template market-researcher, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "2. **X, through the X connector, read only**: posts from the company and product handles since the last run." → "2. **X, through the X connector, read only** (ListXUserPosts, ReadXPost): posts from the company and product handles since the last run." — Atlas's X connector reads a user's posts with ListXUserPosts and one post with ReadXPost.
- "read the feed, it is cheaper and carries clean dates." → "read the feed with ReadFeed, it is cheaper and carries clean dates." — Atlas reads an RSS or Atom feed with ReadFeed.

## Frontmatter

- `name` is content-and-social-cadence, Atlas's name for the template's 'content-and-social-cadence'.
- `description` is the template's own description of the skill.
