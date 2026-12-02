# Public research connections

Atlas offers dedicated REST research tools in chat, Compose and admitted routines. The implementation and production gates are tracked in [.scratch/public-research-connectors](../../.scratch/public-research-connectors/README.md). Provider access, prices and live acceptance are independent of automated code verification.

## Connections and capabilities

| Source | Setup | Tools and limits |
|---|---|---|
| Hacker News | On by default (switch it off on Connectors; docs/adr/2026-11-07-hacker-news-starts-on.md); no key | Top/new, Algolia search, exact story and bounded comments. Defaults 10 results / 30 comments; at most 50 results / 100 comments, depth 5. Index lag and partial/deleted items remain explicit. |
| ScrapeCreators | Paste one private key; select TikTok, LinkedIn and/or YouTube transcript products | Dedicated TikTok profile/video/search/comments/replies/transcript tools; limited public LinkedIn profile/company/posts; YouTube captions. Video, search, comment and company-post pages come back whole (at most 100 items): each is one credit and its cursor moves past all of it. Connecting spends nothing and stays unverified until a requested read succeeds. |
| YouTube Data API | Restricted project key and actual Google console project ID | Public video/channel/playlist search/detail, upload playlists, comments/replies. Separate search and metadata quota counters; no Gmail scopes. Transcripts use ScrapeCreators separately. |
| X official | Developer app bearer, selected recent/archive entitlements | Dedicated search, exact numeric post/user, timeline and partial conversation search; no expansions. Resource ceiling must cover provider minimum page size (recent search 10, timeline 5); a smaller limit returns that whole page rather than skipping its rest. Search windows (start_time inclusive, end_time exclusive) are a day or time in the user's zone, sent as UTC seconds; recent search refuses a start older than 7 days before asking X. |
| Xquik | Separate private key; free account check | Public search, numeric post/user, timeline and partial conversation search. Third-party credits remain distinct from official X. Search windows go as whole UTC days (sinceTime inclusive, untilTime exclusive), widened to cover what the user asked. No remote monitor is activated. |
| Reddit | Approved confidential OAuth application with identity/read scopes | Public search, subreddit listings and exact discussion reads; at most 100 comments/depth 5. A listed post Atlas may not read (a profile post, a private or archived subreddit) is left out and counted (left_out), never failing the page. Omitted expansions and deletion states are explicit. No posting, votes, private messages or scraping fallback. |
| Polymarket | Enable on Connectors; no wallet/key | Current events busiest by 24-hour volume first, exact event/market, verified outcome-token order books with the best bids (highest) and asks (lowest) first. Dates, closed/resolution states and stale/unavailable books are retained. |
| RSS/Atom | Add a named public HTTPS feed (its query string kept; no sign-in, key or token in the address); configure admitted cloud computer | RSS 2 and Atom XML, at most 100 entries/2 MiB decoded, dedicated ReadFeed (formerly feed_read). Anonymous DNS-pinned sockets on the independent cloud service; no article, image or enclosure fetching. |
| News | Existing Tavily server key | Existing web_search/web_extract limits: 5/20 search results, 5 pages, bounded saved text. Source publication and original observation dates, cache reuse and uncertain credits are reported separately. |

Each research tool is gated on its source by its name (`atlas.tools.research_and_lookups.RESEARCH_SOURCES`: SearchX and ReadXPost read x_official, ReadTikTokVideo reads ScrapeCreators' tiktok product), never by a name's prefix; a new research tool joins that table or no gate checks it. A paid request's operation in research_rates keeps its own name (x_official_search), which is not the tool's.

LinkedIn jobs need a selected permitted provider contract. Grok and Xquik remote monitors remain unavailable until provider-enforced bounds cover every billable resource/recurring charge. A local timer or a stored-response deletion endpoint does not establish such a bound. Their disabled entries explain the missing capability on Connectors.

## Private setup and cost admission

Keys are entered through Connectors and stored in the Profile's private credentials files; OAuth app client secrets belong in the key file. Configure REDDIT_CLIENT_ID and REDDIT_CLIENT_SECRET only after the application-specific agreement is recorded. Atlas never collects browser cookies for public API research.

Before new paid reads, an operator configures research_rates in ~/.atlas/config.yaml with an effective dated rate, finite operation ceiling, root-task unit ceiling, Profile daily unit ceiling and exclusive_profile ownership. Missing rates, shared unadmitted accounts or insufficient endpoint bounds refuse dispatch. Prices may vary by operation using prices. Each page, retry and uncertain dispatch reserves independently against the same task-family and Profile provider-unit allocation, with recorded monetary estimates. The Profile daily ceiling counts the reservations made in the last 24 hours, an uncertain one at its bound; an older uncertain one stays recorded but no longer counts. No missing receipt is treated as a confirmed zero or invoice. Provider units/reservations appear in cost.read and desktop costs separately from model tokens.

```yaml
research_rates:
  x_official:
    dated: 2026-10-11
    usd_per_unit: 0.01
    prices: {x_official_search: 0.005, x_official_post: 0.005}
    exclusive_profile: true
    task_units: 50
    profile_day_units: 100
    retention_policy: unreviewed
    retention_review: ''
    operations: {x_official_search: 10, x_official_timeline: 10, x_official_post: 1, x_official_user: 1}
```

This is a disabled example, not verified account configuration. Replace its limits/prices only with the actual account allocation. Set retention_policy to atlas_default and retention_review to the dated agreement/review reference only when that agreement permits Atlas's actual storage: active chat history and tool results, saved results removed with their session or after seven unused days, durable routine memory and feed snapshots. Unsupported additional deletion obligations require code and a contract revision; use unsupported and keep dispatch off. This release gate does not implement content-wide erasure or provider deletion-event processing.

YouTube uses youtube_projects keyed by the actual console project ID. Each entry has exclusive_profile, search_day, other_day, task_requests and the same retention review fields. Search and other counters reset on the Pacific day; failed attempts still count conservatively. A key's fingerprint is bound durably to its first project label, including after connection removal. Operators must verify project ownership and map every key from one project to that same label. Shared projects require central quota admission, which is not supplied here. Additional console quota follows Google's audit route.

Reddit additionally requires reddit_access: agreement reference, matching application_id, reviewed date, descriptive user_agent and identity_free=true only if the negotiated contract establishes that setup identity lookup is free. Its research_rates.reddit operations count bounded requests. The default remains unavailable; fixture references never establish commercial approval. A materially different auth, price or retention agreement requires revising the adapter.

Existing Tavily admission now records credits in the shared ledger using execution.tavily_credit_usd and tavily_credit_date. Its existing prospect-research permission gate remains applicable; code presence does not establish that permission. Unknown receipts retain their credit allocation and unresolved monetary estimate. Monetary estimates do not enforce dollar caps. There is no invented provider-billing reconciliation endpoint.

Main's [cost-tracking decision](../adr/2026-10-11-task-execution-tracks-costs-without-dollar-caps.md) removes monetary task/Profile caps. Research provider-unit quotas remain enforced; accounting records estimates and unknown charges without restoring those dollar limits.

## Research in routines

A routine selects no research tools, connections, feeds or targets
([A routine is four fields](../adr/2026-10-29-a-routine-is-four-fields.md)): its run may use the research tools a chat may, under the same provider gates, rates and task-family admission, rechecked before nested HTTP reads and retries along with authenticated user corrections and Stop. Its public LinkedIn reads are a chat's too: no LinkedIn or provider term asks that they name their targets ([amended](../adr/2026-10-11-public-linkedin-routines-select-exact-api-targets.md)), and the cloud computer never opens LinkedIn outside a chat. Connecting an account does not schedule anything.

A schedule may watch public pages, feeds and Hacker News stories or topics (`ScheduleTrigger.watches`). Such a schedule runs at least 900 seconds apart; a user may explicitly ask for a lower `research_poll_seconds` (minimum 60). HN topic watching selects newest indexed stories within a bounded lookback_seconds (default one day, maximum seven days), not relevance-ranked historical hits. Watched sources compare a fresh stable snapshot before waking the model: initial/unchanged observations stay quiet, changed evidence is investigated, and failed investigation preserves unfinished work. Feed validators are private to their exact URL; redirect targets never inherit validators.


## Verification and release

[Live acceptance](2026-10-11-public-research-live-acceptance.md) distinguishes real public API/transport evidence from fake-provider tests and pending EC2 or paid-source acceptance. No paid API call, commercial approval, provider purchase or deployment is implied by this implementation. Local ticket checkboxes and production gates remain explicit.

Final automated verification on 2026-10-12: scripts/check passed all engine/static/docs checks, 2207 engine tests, 162 independent cloud service tests (real Chrome included), and 2215 desktop tests. Separate Standards and Spec reviews and their fixes are recorded in [review](../../.scratch/public-research-connectors/review.md). Source-specific unchecked acceptance criteria and release gates remain tracked in the tickets.
