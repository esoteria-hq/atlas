# Google Search Console task procedures

## Search performance, sitemaps, and indexing inspection

1. Call `SearchAppActions` with `app="google_search_console"` to confirm exact action schemas.
2. Call `list_sites` and `get_site` to verify accessible properties and exact `siteUrl` formatting (`sc-domain:` or URL prefix).
3. Call `query_search_analytics` with explicit date ranges and dimensions for organic clicks, impressions, CTR, and position, and use `list_sitemaps`, `get_sitemap`, and `inspect_url` for crawl and indexing diagnostics.
