# Web research and others' words

WebSearch and WebFetch, the dedicated public research tools, and the label on every result holding words others wrote. Moved from `atlas/tools/AGENTS.md`.

- `research.py`: `WebSearch` (titles, addresses and the passages that matched, 5 by default, 20
  at most; `time_range` and `news`; from Perplexity's Search API, fast type, when the key file
  holds `PERPLEXITY_API_KEY` (`atlas.integrations.perplexity_search`: each passage cut to 1,500
  characters at a word, `time_range` as its `search_recency_filter`, `news` adding nothing, each
  search charged as one Perplexity `web_search`), else from Tavily; a search with `images` always
  goes to Tavily, and the result's `provider` names which answered; see
  `docs/adr/2026-11-25-web-search-comes-from-perplexity-pages-and-pictures-from-tavily.md`) and
  `WebFetch` (up to 5 pages' text as
  markdown, read on Tavily's machines; each page over `max_chars`, 15,000 by default, 4,000 to
  32,000, comes back as its start and end, saved whole; the pages of one call share 32,000
  characters at most, so the call reaches the model whole, within `task_sources.SOURCE_BYTES`).
  Offered only when the key file holds
  `TAVILY_API_KEY`, or with none on a self-hosted Atlas that browses in Atlas's Chrome (a cloud
  computer's profile is offered them with the key alone): then both go through it
  (`web_in_the_browser.py`, through
  `ask_cloud_computer`), WebSearch opening DuckDuckGo's HTML results and reading them with the
  browser's find (`.result__a, .result__snippet` with `class` and `href`; each address is the
  `uddg` of DuckDuckGo's redirect, an ad's `duckduckgo.com/y.js` left out), WebFetch opening the
  page and reading it as Markdown (`/browser/read`), cut and saved as Tavily's pages are; a check
  in the way says so, and each search logs that it went through Atlas's Chrome. The browser reads
  only the page in its tab in front, so a search or read holds that tab of the task's browser from
  opening its page until it has read it (`_FRONT_TABS`): a step's reads, run at the same time, take
  turns there and each gets its own page. An address that isn't http(s), or that
  carries something shaped like a key or token, is refused before Tavily hears of it. Searches,
  Perplexity's among them, and Tavily's pages are reused for 20 minutes
  (`atlas.integrations.tavily`), and refusals come back in words as "Atlas's web search": its
  key refused, too many searches, the plan's limit. See
  `docs/adr/2026-10-10-web-search-through-tavily-not-openai.md`. WebSearch's `images` adds
  Tavily's pictures (`images`: each one's `url`, `description` and `page`); with no cloud computer,
  WebFetch on a picture a search found keeps it as the task's published file, fetched by the engine
  from public https hosts only (`integrations.web_pictures`, a PNG, JPEG, GIF or WebP by its first
  bytes, 25 MB at most), which the chat shows
  (`docs/adr/2026-11-04-a-web-picture-is-kept-without-a-cloud-computer.md`).

- `web_addresses.py`: which lookups meet Auto Review before they run
  (`AsItRuns.could_carry_out`;
  `docs/adr/2026-12-04-web-lookups-that-could-carry-data-out-are-reviewed.md`). A WebFetch whose
  every address is, exactly, one a WebSearch returned (a result's or a picture's own address,
  never the words searched, which a result echoes) or one the user wrote in this chat (never
  compression's summary; a Subagent also counts the chat whose work assigned it) goes
  unreviewed; any other (a query string, a fragment, a page or host the run put together, a
  backslash or a user name, which Chrome reads otherwise than Python) goes to the reviewer
  first, which blocks one carrying what the user didn't ask to send. A WebSearch is reviewed
  only when its words hold such an address. Both read the session's stored history
  (`store.session_reads`) on every call. Allow once on a fetch's card covers that site for the
  turn, as for `OpenUrl`.

- `untrusted.py`: what Atlas holds against words others wrote. The evidence wrapper labels every
  result of a tool whose results hold others' words (`FROM_OTHERS` in `atlas_source`,
  `registry.from_others`); the web tools and the browser also label a page's text, a picture's
  answer or tab titles (`FROM_THE_WEB`), and `Read`, `SearchFiles` and `EditFile` a file's words
  (`FROM_OTHERS`) in the result itself; an address shaped like it carries a key or token (`carries_a_secret`,
  Hermes's shapes from `agent/redact.py`, each standing alone, an OpenAI key mixing case and
  digits and a Slack token holding digits, so neither a word holding "sk-" nor a slug like
  `sk-hynix-earnings` is one) is refused before Tavily or the browser hears of it.

## Public research

Dedicated HN, TikTok, LinkedIn, YouTube, official X, Xquik, Reddit, Polymarket and feed tools retain source identity, untrusted labels and explicit partial/charge evidence. research_authority rechecks provider gates at nested dispatch, LinkedIn's included (no exact-target rule: docs/adr/2026-10-11-public-linkedin-routines-select-exact-api-targets.md); research_result keeps metadata visible beside saved previews. Tavily preserves observation/cache/credit evidence. See docs/specs/2026-10-11-public-research-connections.md.
