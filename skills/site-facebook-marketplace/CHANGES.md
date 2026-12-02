# What changed from the captured text

The text is Grok Bot's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "Run the page script async (page) =>" became "Run the page script with RunBrowserCode: async (page) =>". Names the tool a page-script step runs with (mapping table: RunBrowserCode page script → RunBrowserCode).
- "The cloud computer hits the same wall without a Facebook session" became "A test computer hits the same wall without a Facebook session". Grok's dated live notes describe what its own test computer saw; after the box became "the cloud computer" they read as Atlas's own observations, which Atlas never made (its cloud computers went live 2026-10-24). Naming the observer "a test computer" keeps them true facts about the site.
- "off the cloud computer" became "off a test computer" (3 times, in dated notes). Grok's dated live notes describe what its own test computer saw; after the box became "the cloud computer" they read as Atlas's own observations, which Atlas never made (its cloud computers went live 2026-10-24). Naming the observer "a test computer" keeps them true facts about the site.

## Can't-do lines added

Nothing was added.

## Added

- Atlas frontmatter (`name`, `description`). The description is the captured catalog line from the skill's `meta.json`, with "site playbook" renamed to "site guide" (GLOSSARY.md, Site guide).
- "A snippet's screenshot is Screenshot, which publishes a download for the user: take it only when it goes in your reply, on a MEDIA: line, and read the page with ReadPageElements, never from the picture." — Screenshot publishes a download for the user and is not for reading a page (atlas/tools/screen_outputs.py); a file reaches the reply on a MEDIA: line.
## Replaced

- "- The user's own Chrome profile may already be signed in to Facebook" → "- The cloud computer's browser may already be signed in to Facebook from an earlier Take over" — Atlas browses in the cloud computer's Chrome, not the user's own.

## Page scripts shipped

- When this guide was first imported, Atlas could not run a page script, so an added line said: "Page-script snippets are unavailable in Atlas. Read with ReadPageElements, ReadPageText, FindPageElements or SearchPage instead, and report any data those reads cannot reach." RunBrowserCode has shipped since (atlas/tools/browser_scripts.py, docs/adr/2026-11-02-browser-scripts-run-through-an-allow-list.md), and the ground rules of a snippet with a page script say to run it with RunBrowserCode, so that line is gone.

## The Vault shipped

- When this guide was first imported, Atlas had no Vault or Secure Form, so an added line sent every secret to Take over: "Today that means Take over (RequestTakeOver, purpose sign-in or verification); never type a password, code or card number." The Vault, the Secure Form and password managers have shipped (.scratch/cloud-computer-grok/issues/15-turn-on-imported-sign-in-skills.md), so that line is gone and a secret comes through the `sign-in` skill's order.

## Tool names in v2

- Tool names and tool families use the shared v2 mapping in `atlas/tool_names.py`, including SendToUser widgets and the merged Update tools. The capability and privacy corrections recorded above still apply.
