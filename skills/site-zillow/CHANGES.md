# What changed from the captured text

The text is Grok Bot's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.

## Renamed beyond single names

- "run the page script async (page) =>" became "run the page script with RunBrowserCode: async (page) =>" (2 times). Names the tool a page-script step runs with (mapping table: RunBrowserCode page script → RunBrowserCode).
- "then follow the Realtor.com playbook, which names Redfin" became "then follow the `site-realtor` skill, which names Redfin"; "the Realtor.com playbook does not read it," became "the `site-realtor` skill does not read it,"; "the Realtor.com playbook's single address branch" became "the `site-realtor` skill's single address branch"; and "as that playbook describes." became "as that guide describes.". Grok's site playbooks are Atlas's site guides (GLOSSARY.md, Site guide); the Realtor.com one is `site-realtor`.
- "Zillow's pages were checked only from a test browser outside Grok Bot's production network, where the block followed the second navigation. The box may meet it sooner, so plan the next source before the first dispatch." became "Zillow's pages were checked only from a test browser outside a production network, where the block followed the second navigation. The cloud computer may meet it sooner, so plan the next source before the first dispatch.". Grok's dated live notes describe what its own testing saw; naming no product's network and "a cloud computer" for the box keeps them true facts about the site, which Atlas never checked itself.

## Can't-do lines added

Nothing was added.

## Added

- Atlas frontmatter (`name`, `description`). Grok's catalog line for this guide was not captured, so the description was written from the guide's own jobs in the existing guides' style ("<Site> site guide: <jobs>, not <what it never does>").
- "A snippet's screenshot is Screenshot, which publishes a download for the user: take it only when it goes in your reply, on a MEDIA: line, and read the page with ReadPageElements, never from the picture." — Screenshot publishes a download for the user and is not for reading a page (atlas/tools/screen_outputs.py); a file reaches the reply on a MEDIA: line.
- "A bot wall on this site is rarer when the user's Mac route is on, since the browser then goes out through their own connection; the terminal never does. If a wall stops the work and the Mac route is off, say once that switching on "Browsing through this Mac" on Atlas's Connectors page on their Mac can help." — The Mac route carries the cloud computer's browsing over the user's own connection (docs/adr/2026-10-24-a-mac-may-carry-its-cloud-computers-browsing.md); its switch is the Connectors page's "Browsing through this Mac" on the Mac.
## Browser steps go to a computerUse Subagent

- Since 1 Nov Atlas's main agent never clicks, types or scrolls in the browser: it sends every browser step to a computerUse Subagent with Task and puts a site guide's snippet in its prompt (atlas/harness/delegating_prompt.py, the Screen rule; docs/specs/2026-11-01-subagents.md). So Grok's dispatch wording (the computerUse subagent, the Task text, the parent, MessageSubagent, StopSubagent, Task with resume, and the subagent not reading skills) is true of Atlas and copied as captured, and so is its 19 Nov ground-rules sentence ("the agent that sent you handles those with the user"). The renames that made that wording "your own browser tools", "this job" or "you", and the deletions of its subagent lines, are gone. The added line "In a snippet, "report" means the facts you keep for your reply. …" went with them: a snippet's report goes back to the agent that sent the subagent, as Grok's text says. Grok's "shell" stays too: Atlas's command tool is Shell.

## Page scripts shipped

- When this guide was first imported, Atlas could not run a page script, so an added line said: "Page-script snippets are unavailable in Atlas. Read with ReadPageElements, ReadPageText, FindPageElements or SearchPage instead, and report any data those reads cannot reach." Page scripts run with RunBrowserCode since 2 Nov (atlas/tools/browser_scripts.py, docs/adr/2026-11-02-browser-scripts-run-through-an-allow-list.md), so Grok's page-script lines are true and stay, and that line is gone.
