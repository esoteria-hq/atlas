# Web search comes from Perplexity; pages and pictures from Tavily

Status: accepted (2026-11-25). Amends
[Web search and page reads go through Tavily](2026-10-10-web-search-through-tavily-not-openai.md).

With `PERPLEXITY_API_KEY` on the server, WebSearch's results come from Perplexity's Search API,
fast type (`search_type: "fast"`). Page reads (WebFetch, a routine's page watch) and pictures
(WebSearch with `images`) stay on Tavily, and so does WebSearch when the server has no Perplexity
key. Web search is still offered only when the server has Tavily's key, as WebFetch needs it.
A search Perplexity refuses or can't take (out of credits, busy, down) is answered by Tavily, so
web search never rests on one provider.

## Why

A blind comparison on 52 sales-style searches (news and funding, people and roles, launches,
pricing, competitors, niche B2B, outside the US, evergreen) picked Perplexity over Tavily 46 to 5,
with one tie. Its top results answered the need 83% of the time against Tavily's 56%; on
searches with a time range the judge found 89% of its results inside the range, against 70%; and
95% of its results carried a date, against 58%. It
answers in 0.37 seconds at the median against 1.3, and costs $1 per 1,000 searches against $8.

Perplexity's passages run longer (per result a median of 1,400 characters and 3,600 at the 90th
percentile, against Tavily's 1,215 and 1,440), so each is cut to 1,500 characters at a word: the
model reads no more per search than before.

Perplexity has no news topic, so `news` sends nothing extra; `time_range` maps straight onto its
`search_recency_filter`. Each search is charged as one Perplexity `web_search` at $0.001, and a
refused one, a 429 among them, at nothing, as Perplexity bills it.

## Considered options

- **Perplexity's standard type** (`search_type: "web"`, $5 per 1,000). It returned the same
  results as fast on 46 of 52 searches, so fast's lower price and latency win.
- **Perplexity's Context API for page reads**, at $1 per 1,000 pages. Rejected for now: it refused
  LinkedIn and AP News pages, drops the link addresses on a page, and allows one request a second.
- **Everything on Tavily**, as before. It stays as the fallback without a Perplexity key, and for
  pictures, which Perplexity's search doesn't return, and pages.

## Consequences

- `PERPLEXITY_API_KEY`, which a routine's web watch already needs, now powers web search too.
- The search's evidence names its provider (`Perplexity` or `Tavily`).
- Perplexity's results are reused for 20 minutes, under the same cache as Tavily's.
