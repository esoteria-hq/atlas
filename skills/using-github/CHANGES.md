# What changed from the captured text

`references/reviews.md` is Grok Bot's text (see SOURCE.json). Only the GitHub sentences of the
first bullet under source-control's "## Writes" come in here; the rest of source-control (provider
routing, cloud agents as coding jobs, access cards and the rate-limit note) is its own
`source-control` skill (coding agents ticket 07), which points here for these rules, so they are
kept once. Tool names were renamed by the shared mapping table (`tests/skills/import_rules.json`)
to the operations of GitHub's own MCP server that Atlas reaches with `SearchAppActions app=github`
(`atlas/github_sheet.py`). Everything else that changed is listed here.

## Deleted

- "Comments, reviews, issue edits, and pull request edits are ordinary work: do them when asked, and say what you did." — False for Atlas: comments and reviews are seen by others, so each waits on its exact card (`atlas/github_sheet.py`).
- "(its REST `update_pull_request` has no draft field)" — False for Atlas: GitHub's own MCP server's `update_pull_request` takes `draft`.
- "and `update_pull_request` with `draft` on Origin" — Origin is Cursor's own code host; Atlas has no Origin.

## Renamed beyond single names

- "(`list_check_runs_for_ref` on the head SHA)" became "(`pull_request_read` with method `get_status`)". GitHub's MCP server reads a pull request's check status from its number, not from the head SHA.

## Added

- The heading "# GitHub reviews and merges", and one bullet per kept rule.
- A pointer line in SKILL.md (Atlas's own text) to this reference.
