# Public research live acceptance

Observed 2026-10-11 UTC with disposable ATLAS_HOME Profiles, no real credentials and a scripted model caller through the authenticated API/chat seam. Actual provider HTTP calls were real and read-only. No paid API request or wallet operation occurred. These observations do not substitute for current account-specific contract review.

| Source | Evidence | Status |
|---|---|---|
| Hacker News | Algolia query sales, limit 1 → story 29834753; official Firebase story read with 3 comments, parent IDs and original Unix publication dates. More comments were explicitly truncated. Disabling HN removed its tool from a new chat. | Public live read verified, 2026-10-11T18:13Z |
| Polymarket | Event 16183 included distinct markets and outcome tokens. Market 516950 retained closed=true/resolved; its token book was explicitly unavailable. Market 3886788 was open; its exact Yes token 60254242186181201116068695532944273957016007314867422632945541198596993319740 matched the CLOB condition. Book timestamp 2026-10-11T18:20:55.796Z, stale=false, selected 2 bid/ask levels with truncation. An impossible market ID returned an explicit 422 error. | Public live reads verified |
| RSS 2 | https://news.ycombinator.com/rss returned 30 entries through the independent service's authenticated typed feed route with real DNS/TLS. | Local isolated transport verified |
| Atom | https://xkcd.com/atom.xml returned 4 entries; a second conditional read returned unchanged=true. After Stop, the typed route returned 409. | Local isolated transport/conditional read verified |
| RSS/Atom on admitted EC2 | No configured runtime/private service credentials were used. Broker wake, admission, billing and accepted monitor occurrence on a real EC2 deployment are not established by the local service check. | Pending infrastructure acceptance |
| ScrapeCreators/TikTok/LinkedIn/transcripts, YouTube Data API, X official, Xquik, Tavily news | Fake-provider tests verify contracts, admission/refusals and source evidence. No paid live credential/account test was performed. | Pending ticket 22/24 |
| Reddit | Official-contract fake OAuth/discussion test passes only with pretend agreement configuration. | Commercial approval and paid/live acceptance pending ticket 12/22/24 |
| LinkedIn jobs | Provider selection/API contract unanswered. | Blocked ticket 05/06 |
| Grok / Xquik remote monitors | Published contract review has not established every required hard charge bound. | Unavailable; decision ADRs record evidence |

HN search relevance returned a historical 2022 story; its source date was retained rather than relabelled current. HN topic monitors use search_by_date plus their accepted bounded lookback. Polymarket's active parent event contained closed and open child markets; each child's actual flags were retained. Read results are untrusted source evidence, not verified claims about the topic or market outcome.

Primary contracts checked for these reads: [official Hacker News API](https://github.com/HackerNews/API), [Algolia HN search](https://hn.algolia.com/api), [Polymarket API introduction](https://docs.polymarket.com/quickstart/introduction/main), and the public publisher RSS/Atom endpoints above. API operational limits and agreements must still be rechecked at each account release. Ticket 23 remains partially verified until real admitted cloud-runtime acceptance is available.
