# What changed from the captured text

The text is Grok Bot's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

- "When `FlightSearch` is in your tools, use this only when it finds no fares or the user asks for Google Flights." — Atlas has no FlightSearch: Google Flights is where Atlas reads fares (the `flight-booking` skill).
- "a metro `origin` in `FlightSearch` covers them in one call, and" — Atlas has no FlightSearch, so only the site search's way is left.

## Renamed beyond single names

- "Run the page script async (page) =>" became "Run the page script with RunBrowserCode: async (page) =>". Names the tool a page-script step runs with (atlas/tools/browser_scripts.py: RunBrowserCode).
- "For a group, quote the total only from FlightSearch or the airline's checkout." became "For a group, quote the total only from the airline's checkout.". Atlas has no FlightSearch or other flight tools (it has no flight index of its own: the `flight-booking` skill), so Google Flights is the one other source for a route's fares.

## Can't-do lines added

Nothing was added.

## Added

- Atlas frontmatter (`name`, `description`). The description is the captured catalog line from the skill's `meta.json`, with "site playbook" renamed to "site guide" (GLOSSARY.md, Site guide). Grok's 19 Nov text adds a date-window job, so "or prices across a date window" was added (its 19 Nov catalog line was not captured).
## The chat dispatches again

- When this guide was first imported, Atlas's main agent drove the cloud computer's browser itself, so Grok's dispatch wording (dispatch a computerUse subagent, paste the Dispatch snippet into the Task text, the subagent, the parent, MessageSubagent, StopSubagent, Task with resume) was renamed to "your own browser tools", "this job" and "you", and lines about steering the subagent were deleted. Since 1 Nov Atlas's chat sends every browser step to a computerUse Subagent with Task and puts a site guide's steps in its prompt (atlas/harness/delegating_prompt.py, the Screen rule; .scratch/grokbot-subagents/spec.md), so that wording is true about Atlas and is copied as captured.
- Four lines Atlas added for the old way are gone with it: "In a snippet, "report" means the facts you keep for your reply. …" (a report goes to the parent again), "The ground rules' one tab gives way after ProposeElementClick, …" and "A snippet's screenshot is Screenshot, …" (both spoke to the agent driving the browser, which now reads only the snippet; its own prompt covers clicks that need a card and screenshots). The Mac route line stays, since the parent says it to the user.

## Page scripts shipped

- When this guide was first imported, Atlas could not run a page script, so an added line said: "Page-script snippets are unavailable in Atlas. Read with ReadPageElements, ReadPageText, FindPageElements or SearchPage instead, and report any data those reads cannot reach." Page scripts run with RunBrowserCode since 2 Nov (docs/adr/2026-11-02-browser-scripts-run-through-an-allow-list.md), so Grok's page-script lines are true and stay, and that line is gone.

## The Vault shipped

- When this guide was first imported, Atlas had no Vault or Secure Form, so an added line sent every secret to Take over: "Today that means Take over (RequestTakeOver, purpose sign-in or verification); never type a password, code or card number." The Vault, the Secure Form and password managers have shipped (.scratch/cloud-computer-grok/issues/15-turn-on-imported-sign-in-skills.md), so that line is gone and a secret comes through `RequestUserForm` as Grok's text says.

## Tool names in v2

- Tool names and tool families use the shared v2 mapping in `atlas/tool_names.py`, including SendToUser widgets and the merged Update tools. The capability and privacy corrections recorded above still apply.
