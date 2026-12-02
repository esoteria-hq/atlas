# What changed from the captured text

The text is Grok Bot's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

- "Use the page-script click." — Breaks an Atlas rule: a page script only reads (docs/adr/2026-10-29-page-scripts-run-with-the-pages-sends-refused.md); the add is the ClickElement step in the snippet.

## Renamed beyond single names

- "The snippet's links page script reads" became "The snippet's links page script (RunBrowserCode) reads". Names the tool a page-script step runs with (mapping table: RunBrowserCode page script → RunBrowserCode).
- "Later adds: run the page script async (page) => page.locator('button[aria-label="Add 1 ct <name>"]').first().dispatchEvent('click'), wait 2 s, confirm the same change." became "Later adds: ClickElement the "Add 1 ct <name>" button, wait 2 s, confirm the same change.". RunBrowserCode's page only reads (docs/adr/2026-10-29-page-scripts-run-with-the-pages-sends-refused.md), so a click the script dispatched becomes a ClickElement step.
- "Open the cart with the page script async (page) => page.locator('header button').filter({ hasText: /delivery fee|View Cart/i }).first().dispatchEvent('click')." became "Open the cart: ClickElement the header button whose text matches /delivery fee|View Cart/i.". RunBrowserCode's page only reads (docs/adr/2026-10-29-page-scripts-run-with-the-pages-sends-refused.md), so a click the script dispatched becomes a ClickElement step.
- "Extract with the page script below." became "Extract with the page script below (RunBrowserCode).". Names the tool a page-script step runs with (mapping table: RunBrowserCode page script → RunBrowserCode).
- "the add does not land even after the page-script click," became "the add does not land even after a ClickElement,". RunBrowserCode's page only reads (docs/adr/2026-10-29-page-scripts-run-with-the-pages-sends-refused.md), so a click the script dispatched becomes a ClickElement step.
- "Run the page script async (page) =>" became "Run the page script with RunBrowserCode: async (page) =>". Names the tool a page-script step runs with (mapping table: RunBrowserCode page script → RunBrowserCode).

## Can't-do lines added

Nothing was added.

## Added

- Atlas frontmatter (`name`, `description`). The description is the captured catalog line from the skill's `meta.json`, with "site playbook" renamed to "site guide" (GLOSSARY.md, Site guide).
- "A snippet's screenshot is Screenshot, which publishes a download for the user: take it only when it goes in your reply, on a MEDIA: line, and read the page with ReadPageElements, never from the picture." — Screenshot publishes a download for the user and is not for reading a page (atlas/tools/screen_outputs.py); a file reaches the reply on a MEDIA: line.
- "A bot wall on this site is rarer when the user's Mac route is on, since the browser then goes out through their own connection; the terminal never does. If a wall stops the work and the Mac route is off, say once that switching on "Browsing through this Mac" on Atlas's Connectors page on their Mac can help." — The Mac route carries the cloud computer's browsing over the user's own connection (docs/adr/2026-10-24-a-mac-may-carry-its-cloud-computers-browsing.md); its switch is the Connectors page's "Browsing through this Mac" on the Mac.
## Page scripts shipped

- When this guide was first imported, Atlas could not run a page script, so an added line said: "Page-script snippets are unavailable in Atlas. Read with ReadPageElements, ReadPageText, FindPageElements or SearchPage instead, and report any data those reads cannot reach." RunBrowserCode has shipped since (atlas/tools/browser_scripts.py, docs/adr/2026-11-02-browser-scripts-run-through-an-allow-list.md), and the ground rules of a snippet with a page script say to run it with RunBrowserCode, so that line is gone.

## The Vault shipped

- When this guide was first imported, Atlas had no Vault or Secure Form, so an added line sent every secret to Take over: "Today that means Take over (RequestTakeOver, purpose sign-in or verification); never type a password, code or card number." The Vault, the Secure Form and password managers have shipped (.scratch/cloud-computer-grok/issues/15-turn-on-imported-sign-in-skills.md), so that line is gone and a secret comes through the `sign-in` skill's order.

## Tool names in v2

- Tool names and tool families use the shared v2 mapping in `atlas/tool_names.py`, including SendToUser widgets and the merged Update tools. The capability and privacy corrections recorded above still apply.
