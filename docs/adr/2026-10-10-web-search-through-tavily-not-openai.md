# Web search and page reads go through Tavily, not OpenAI's built-in search

Amended by [Web search comes from Perplexity; pages and pictures from Tavily](2026-11-25-web-search-comes-from-perplexity-pages-and-pictures-from-tavily.md):
with a Perplexity key, `web_search`'s results come from Perplexity's search; pages and pictures
stay on Tavily.

Atlas searches the web and reads pages through two tools of its own, `web_search` and
`web_extract`, both served by Tavily. Tavily reads a page on its own machines, so the server,
which holds every rep's tokens and Atlas's keys, never opens a stranger's page. A page Tavily
can't read (a sign-in, a JavaScript-only page, a block) is opened in the cloud computer's browser
instead. Going through our own tools lets us decide how much of a page reaches the session, keep
the rest for Atlas to read on, mark it as web text rather than instructions, and reuse a recent
answer; counting searches per rep can come the same way.

## Considered options

- **OpenAI's built-in search** (the Responses API's `web_search`). Rejected: about the same price
  per search, plus the page text it reads billed as tokens, and we can't cap what it brings into
  the session, label it, reuse it or count it. Old Atlas refused vendor-side search for the same
  reason (its ADR-025).
- **Fetching pages on the server,** as Old Atlas's `fetch_web` did. Rejected: it puts strangers'
  pages on the machine with every rep's keys. Its home-made extractor also got empty JavaScript
  shells, and its address check missed names that point inside our network.
- **Free fallbacks** (scraping DuckDuckGo's or Brave's result pages). Rejected: Old Atlas found
  them walled after about ten searches, and its vendor review found no right to scrape them.
- **A chain of providers,** as Hermes allows. Not now: one keyed provider is what worked live in
  Old Atlas. A second can sit behind the same two tools later.

## Consequences

- `TAVILY_API_KEY` lives in the server's key file. Without it, the two tools aren't offered.
- A basic search is one Tavily credit, and so is reading five pages (about $0.008 each, paid as
  you go).
- Tavily's use policy bars using its results "to facilitate unsolicited marketing". Old Atlas's
  vendor review asked for Tavily's written OK for prospect research.
