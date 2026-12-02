# What changed from the captured text

The text is Grok Bot's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "The place section places, and only after the question widget's yes." became "The place section places, and only after `SendToUser` (type widget)'s yes.". Grok's question widget is Atlas's SendToUser (type widget) (mapping table: SendToUser question widget → SendToUser (type widget)).
- "or, on a store page, with a page script." became "or, on a store page, with a page script (RunBrowserCode).". Names the tool a page-script step runs with (mapping table: RunBrowserCode page script → RunBrowserCode).
- "the widget's yes" became "`SendToUser` (type widget)'s yes" (2 times). Grok's question widget is Atlas's SendToUser (type widget) (mapping table: SendToUser question widget → SendToUser (type widget)).
- "<lines the widget read back>" became "<lines the `SendToUser` (type widget) question read back>". Grok's question widget is Atlas's SendToUser (type widget) (mapping table: SendToUser question widget → SendToUser (type widget)).
- "The question widget for this exact cart came back yes" became "The SendToUser (type widget) question for this exact cart came back yes". Grok's question widget is Atlas's SendToUser (type widget) (mapping table: SendToUser question widget → SendToUser (type widget)).
- "Give it the lines the widget read back" became "Give it the lines the SendToUser (type widget) question read back". Grok's question widget is Atlas's SendToUser (type widget) (mapping table: SendToUser question widget → SendToUser (type widget)).
- "On a cloud computer on 2026-09-12 the same curl" became "On a test computer on 2026-09-12 the same curl". Grok's dated live notes describe what its own test computer saw; after the box became "the cloud computer" they read as Atlas's own observations, which Atlas never made (its cloud computers went live 2026-10-24). Naming the observer "a test computer" keeps them true facts about the site.

## Can't-do lines added

Nothing was added.

## Added

- Atlas frontmatter (`name`, `description`). The description is the captured catalog line from the skill's `meta.json`, with "site playbook" renamed to "site guide" (GLOSSARY.md, Site guide).
- "A snippet's screenshot is Screenshot, which publishes a download for the user: take it only when it goes in your reply, on a MEDIA: line, and read the page with ReadPageElements, never from the picture." — Screenshot publishes a download for the user and is not for reading a page (atlas/tools/screen_outputs.py); a file reaches the reply on a MEDIA: line.
- "A bot wall on this site is rarer when the user's Mac route is on, since the browser then goes out through their own connection; the terminal never does. If a wall stops the work and the Mac route is off, say once that switching on "Browsing through this Mac" on Atlas's Connectors page on their Mac can help." — The Mac route carries the cloud computer's browsing over the user's own connection (docs/adr/2026-10-24-a-mac-may-carry-its-cloud-computers-browsing.md); its switch is the Connectors page's "Browsing through this Mac" on the Mac.
- "The pay or place-order click raises a Pay card the user approves (propose that button with ProposeElementClick); that card is the floor for money." — The money floor (docs/adr/2026-10-29-approvals-follow-grok-bot-above-a-code-floor.md): the website send gate parks a pay or place-order button for the user's Pay card (cloud_computer/cloud_computer/parking.py), whatever chat yes came before it.
## Page scripts shipped

- When this guide was first imported, Atlas could not run a page script, so an added line said: "Page-script snippets are unavailable in Atlas. Read with ReadPageElements, ReadPageText, FindPageElements or SearchPage instead, and report any data those reads cannot reach." RunBrowserCode has shipped since (atlas/tools/browser_scripts.py, docs/adr/2026-11-02-browser-scripts-run-through-an-allow-list.md), and the ground rules of a snippet with a page script say to run it with RunBrowserCode, so that line is gone.

## The Vault shipped

- When this guide was first imported, Atlas had no Vault or Secure Form, so an added line sent every secret to Take over: "Today that means Take over (RequestTakeOver, purpose sign-in or verification); never type a password, code or card number." The Vault, the Secure Form and password managers have shipped (.scratch/cloud-computer-grok/issues/15-turn-on-imported-sign-in-skills.md), so that line is gone and a secret comes through the `sign-in` skill's order.

## Tool names in v2

- Tool names and tool families use the shared v2 mapping in `atlas/tool_names.py`, including SendToUser widgets and the merged Update tools. The capability and privacy corrections recorded above still apply.
