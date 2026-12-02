# What changed from the captured text

The text is Muse's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase or link rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

- "A Feed may use a suitable remote image URL." — False about Atlas: Atlas has no Feed.
- "Search-result pre-approval records the returned locator's exact path and query, so a plain GET/HEAD that uses it byte-for-byte is normally allowed without another prompt even when it has a query string." — False about Atlas: Atlas has no search-result pre-approval for the cloud computer's fetches.
- "The service returns only results with `media_url` or `thumbnail_cdn_url`." — Muse's CLI fields; WebSearch gives each picture one url (2026-11-03 verification, issue 72).
- "Ignore any result that lacks both renderable URL fields." — as above (2026-11-03 verification, issue 72).

## Renamed beyond single names

- "[Custom Connectors and MCPs](/opt/muse/skills/custom-connector-setup/SKILL.md)" became "the `custom-connector-setup` skill". A link to another imported skill is rewritten to its Atlas name (spec, "Copying rules").
- "/opt/hatch/bin/image-search" became "image-search" (2 times). Muse's bundled commands live in /opt/hatch/bin, which Atlas has no copy of; the command keeps its name and its steps carry a can't-do line (mapping table: /opt/hatch/ paths).

## Can't-do lines added


## Added

- Atlas frontmatter (`name`, `description`). The description is the captured `description` from the skill's `skill.yaml`; Muse's `title`, `category`, `include_in_prompt` and `availability` are dropped. It was rewritten later; Replaced gives it as it is now.
- "An Atlas web page loads nothing from the internet: download the chosen image and embed it as a data: URI; never leave an external image URL in a page." — PublishFile: a web page opens in a sealed preview that can't load anything from the internet, so pictures go inside the file.

## Replaced

- "If nothing here fits, look on the web for a maintained API or MCP server and set it up with the `custom-connector-setup` skill, or build a custom connector." → "If nothing here fits, search the apps Atlas can connect with `AskToConnect` and offer one; a hosted MCP server the user finds, they add on the Connectors page under Custom MCP connections (the `using-custom-mcp` skill)." — Atlas can't set up or build a connector from the chat (capability "adding a connector from chat"); AskToConnect searches the apps it can connect, and a hosted MCP server is added by the user on the Connectors page (desktop/src/renderer/app/connectors/CustomMcp.tsx; skills/using-custom-mcp).
- "Use `GetDynamicTools` to find other connectors and `Skill` to find related skills." → "Use `SearchAppActions` for other connected apps' operations, `AskToConnect` for apps the user could connect, and `Skill` to find related skills." — GetDynamicTools finds tools in this run, not connected-app operations; SearchAppActions finds those and AskToConnect the apps the user could connect.
- "For an Artifact that needs a durable local copy, pass the chosen locator and source page through the Artifact's supported media-ingestion path; do not treat the CDN thumbnail as permanent storage." → "For a made file, download the image with curl in terminal into work/, then give WriteDocument its bytes as an image block, or embed it in a web page as a data: URI; do not treat a picture's address as permanent storage." — Atlas has no media-ingestion path; a downloaded image goes to WriteDocument as an image block (atlas/document_models.py) or into a page as a data: URI.
- "then copy those bytes into Artifact-owned storage." → "then use those bytes as above." — Atlas has no artifact-owned storage; the bytes go into WriteDocument or the page, as the line above says.
- "AVIF except on a web page, which refuses it at share time with no retry that fixes it." → "AVIF except on a web page." — The share step is the captured product's; Atlas doesn't share pages.
- "it does not download, upload, or turn an image into an Atlas media reference." → "it does not download or upload a picture." — A media reference is the captured product's concept; Atlas has none.
- "Atlas can't do this step yet: image search Use the bundled CLI to find public images by text query:" → "Find public pictures by a text query with `WebSearch` and `images` set:" — Grok Bot has no image search tool: it finds pictures on the web and downloads the file to attach. Atlas's WebSearch brings Tavily's pictures for the query (include_images), and with no cloud computer WebFetch keeps a picture it found as a file the chat shows (atlas/tools/research.py) (2026-11-03 verification, issue 72).
- "The CLI returns structured results and omits unavailable fields. Interpret the URLs as follows: - `media_url` is the public source image locator" → "Each picture comes back with its `url`, a `description` of what it shows and, when it was found on a result's page, that `page`." — Muse's CLI fields (media_url, thumbnail_cdn_url, media_handle, candidate_ref, page_url) are WebSearch's url, description and page; Tavily gives no CDN thumbnail or handle (2026-11-03 verification, issue 72).
- "This skill returns locators only: it does not download or upload an image." → "WebSearch returns addresses only: it does not download or upload a picture." — Muse's CLI fields are WebSearch's picture url (2026-11-03 verification, issue 72).
- "embed it in a web page as a data: URI; do not treat the CDN thumbnail as permanent storage." → "embed it in a web page as a data: URI; do not treat a picture's address as permanent storage." — Muse's CLI fields are WebSearch's picture url (2026-11-03 verification, issue 72).
- "prefer an HTTPS `media_url` with no URL" → "prefer an HTTPS `url` with no URL" — Muse's CLI fields are WebSearch's picture url (2026-11-03 verification, issue 72).
- "3. If no simple `media_url` succeeds, consider a query-bearing `media_url` or `thumbnail_cdn_url`. Use the returned locator" → "3. If no simple `url` succeeds, consider a query-bearing `url`. Use the returned locator" — Muse's CLI fields are WebSearch's picture url (2026-11-03 verification, issue 72).

## Replaced

- "Search the web by text query for image URLs and source pages for feeds, artifacts, and visual references. Does not identify a supplied image or person." → "When the user wants pictures of something found on the web, or you need a real photo for a page, deck or document, read this before you search for or download any image. It finds pictures by words, not who or what is in a photo the user sends; the user's own photos are media-library." — The description now says when to load the skill, in the words a user asks with (skill picking, 2026-11-05).
