# What changed from the captured text

The text is the 'market-scan' skill of Grok Bot's marketplace template distro-bot, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

- "A competitor-intel teammate's news first." — Grok's bot took this from a teammate bot; Atlas has none.

## Replaced

- "## Topics (Trend scan, or when asked)" → "## Topics (a trend-scan routine the user set up, or when asked)" — Grok's template turned on its own routines; in Atlas a routine runs only when the user set one up.
- "Keywords and competitors from distro.py status." → "Keywords and competitors from `market-scan/state.md` in the Project selected for this work (project_list), or from the user when it isn't there yet; write what they tell you there. With no Project selected, keep it in this task's folder and tell the user it won't carry into another chat until they select a Project for it." — Grok's bot kept its setup state through its distro.py helper in its own folder; the helper isn't imported, and state that lasts lives in a Project.
- "X: news, trends, and posts with the X connector (post search can fail with an access error, then skip it), logging keepers with distro.py topic add. Then distro.py scan hn and scan news per keyword, and WebSearch with site:reddit.com" → "X: news, trends, and posts (posts with SearchX and ReadXPost; a search that fails with an access error is skipped), logging each keeper as a row of `market-scan/topics.md` beside the state (title, link, source, when, status new) unless its link is already there. Then per keyword, SearchHackerNews for stories of the last two days, ReadFeed on each news feed the user added on Connectors (a Google News RSS search for the keyword is one; with none added, WebSearch for the keyword's news), and SearchReddit and ListSubredditPosts" — The distro.py helper's hn and news scans become Atlas's Hacker News tool and the feeds the user added (audit.json); its topic log becomes a file in the Project. Reddit is read with Atlas's Reddit tools, whose posts show as cards in a chat.
- "and the communities the user named." → "for the communities the user named (WebSearch with site:reddit.com while Reddit isn't connected)." — Atlas's Reddit tools need the user's Reddit connection; without one the template's web search stays.
- "then distro.py topic mark <id> drafted." → "then mark its row drafted." — The topic log is a file in the Project.
- "A product QA teammate's note on what shipped becomes a launch post draft, only for what is live." → "What the user says shipped becomes a launch post draft, only for what is live." — Grok's bot took this from a teammate bot; Atlas has none, so it comes from the user.
- "On the user's yes for that exact text, post it in my browser (signed in per ad-accounts), send the link, and mark it posted." → "Posting it goes on Atlas's card for that post (the `social-publishing` skill); once it is posted, send the link and mark it posted." — Atlas sends on the user's request through the card for that send (docs/adr/2026-10-15-requests-authorize-ordinary-work.md), not on the template's own rule. The template's ad-accounts skill is merged into advertising-campaigns.
- "## Competitors (Weekly distro review, or when asked)" → "## Competitors (a weekly review routine the user set up, or when asked)" — Grok's template turned on its own routines; in Atlas a routine runs only when the user set one up.
- "distro.py site <url> --save <name> for landing page, offer, and price changes," → "WebFetch on each page, compared with its last snapshot in `market-scan/sites/<name>.md` (save the new one there), for landing page, offer, and price changes," — The distro.py helper's page snapshot becomes a page read and a file in the Project.
- "LinkedIn Ad Library in my browser," → "LinkedIn Ad Library in the cloud computer's browser," — Atlas reads public pages in the cloud computer's browser.
- "distro.py topics --days 30 for what keeps coming back, and what the winners in distro.py winners share. Questions people search go to the SEO and AEO teammate if one is saved." → "The last 30 days of `market-scan/topics.md` for what keeps coming back, and what the user's winning ads share (the `advertising-campaigns` skill). Questions people search feed the `keyword-and-question-research` skill." — The distro.py helper isn't imported, and Atlas has no teammate bots.
- "From scans, the playbook, and what wins in ads:" → "From scans and what wins in ads:" — The playbook was Grok's bot's own file, which isn't imported.
- "Suggest edits to <home>/positioning.md with the evidence, saved only on the user's yes." → "Suggest edits to `market-scan/positioning.md` in the Project with the evidence, saved once the user agrees." — The positioning file lives in the Project with the scan's other files.

## Can't-do lines added

- Atlas can't do this step yet: X beyond public posts

## Frontmatter

- `name` is market-scan, Atlas's name for the template's 'market-scan'.
- `description` was rewritten: The template's description with the sources it reads, so a search for a market or competitor scan finds it.
