---
name: using-google-search-console
description: "When the user wants to inspect Google Search Console sites, organic search performance, queries, pages, sitemaps, or URL indexing status, read this before your first Search Console step."
requires_tools: [SearchAppActions, RunAppAction]
---

# Google Search Console

Use `SearchAppActions` with `app="google_search_console"` for exact action schemas and `RunAppAction` against the user's connected Search Console account. Never ask for an OAuth token or Service Account JSON key in chat.

## Common workflows

1. **Discover properties:** Call `list_sites` and `get_site` to confirm the exact `siteUrl` (`https://example.com/` or `sc-domain:example.com`) and permission level.
2. **Analyze search performance:** Call `query_search_analytics` with explicit `startDate`, `endDate`, and dimensions (`query`, `page`, `country`, `device`, `date`).
3. **Inspect sitemaps and indexing:** Call `list_sitemaps`, `get_sitemap`, and `inspect_url` to check submitted sitemaps and Google index status.

## Boundaries

- Every Google Search Console action is strictly read-only. Never attempt property edits, sitemap submissions, or deletions.
