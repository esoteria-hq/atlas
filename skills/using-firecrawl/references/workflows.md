# Research workflows

- Find evidence: search with a narrow query and low result limit, then scrape the selected URLs.
  Cite original pages rather than treating search snippets as confirmed facts.
- Audit a site: map first, bound crawl paths/page count, start one crawl, inspect its ID's status,
  pages and errors. Read all required result pages; state any gaps.
- Structured extraction: specify a small JSON schema and concrete URLs. Validate returned values
  against source pages. Missing values are unknown, not proof of absence.
- Agent research: constrain the prompt and budget using offered options. Poll the returned ID
  with reasonable spacing; stop on terminal failure and explain the failure.
- Recovery: expired/refused keys require reconnection; 403 may mean plan or scope restrictions.
  Respect retry-after for rate limits. A job accepted by Firecrawl can still fail later.

Adapted as original Atlas instructions from the workflow families recovered in
`.scratch/api-connector-catalog/connectors/firecrawl.md`; no upstream CLI or script is executed.
