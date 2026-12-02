# Notion and Obsidian connections

The user connects either under Connectors. Atlas searches and reads original notes when asked,
and creates, appends or makes targeted edits within the requested work. Neither connection starts
background reading, indexing, mirroring or webhook subscriptions. No deletion or renaming is offered.
Long results may be retained temporarily by the existing session saved-results mechanism.

## Notion setup

Create a **public connection** in the [Notion developer portal](https://www.notion.com/profile/integrations),
following [public OAuth setup](https://developers.notion.com/guides/get-started/public-connections).
Enable Read content, Insert content and Update content capabilities, and user information access
including email. Register the exact engine return URL, `<engine-origin>/oauth/callback`: the origin
must match the address desktop uses, including scheme and host. In development that is typically
`http://127.0.0.1:8700/oauth/callback`; behind the gateway use its HTTPS origin. The existing gateway
forwards callbacks by profile state. Add each origin used to the connection's allowed return URLs.

Put `NOTION_OAUTH_CLIENT_ID` and `NOTION_OAUTH_CLIENT_SECRET` in the profile key file and restart
its engine. Atlas offers Connect Notion only when both are configured. The user signs in and
selects pages on Notion's consent page; unshared content returns an access error. Tokens stay in
server-side credential files, never desktop, database or wire. Removal attempts to revoke the
authorization before forgetting the connection locally; a provider outage does not block removal.

The direct REST API is pinned to `2026-03-11`. Tools:

- `SearchNotion`: title search and pagination across authorized pages and data sources.
- `ReadNotionPage`: Markdown content, retaining truncated or unsupported-block warnings.
- `ListNotionBlocks`: immediate children; follow pagination and child ids for richer content.
- `FindNotionRows`: rows of a data source, with filters, sorts and cursor; preserve incomplete status.
- `CreateNotionPage`, `AppendNotionPage`, `EditNotionPage`: Markdown creation under a selected page, append,
  or an exact, unambiguous replacement. They preserve unrelated page content.

Multiple workspace/person connections keep separate identities. Reconnecting that same pair updates
its connection; token refresh rotates the pair, including after a 401. Failed writes with an
uncertain outcome tell Atlas to inspect Notion before retrying. Search does not index page body text.

API references: [Markdown creation](https://developers.notion.com/reference/post-page),
[Markdown reads](https://developers.notion.com/reference/retrieve-page-markdown),
[Markdown edits](https://developers.notion.com/reference/update-page-markdown),
[revocation](https://developers.notion.com/reference/revoke-token).

## Obsidian setup

Click Connect Obsidian and select the vault folder in the native folder picker on Mac or Windows.
The choice is remembered per device. Change vault selects another folder; cancelling keeps the
current connection. Disconnect disables access while retaining the folder path so the generic
Mac Files reader continues to exclude it. A missing or inaccessible folder shows a connection
problem; select it again or restore folder access. No Obsidian API token, plugin or MCP is required.

Keep **Atlas desktop** running on the computer holding the vault. Obsidian itself may be closed.
The engine sends typed `obsidian.search`, `obsidian.read` and `obsidian.write` requests over the
existing authenticated device line. Search covers Markdown names and contents on demand, returning
paths, snippets and cursors. Follow cursors with the same device and vault ids. Reads return the
note and its fingerprint. Creates never replace an existing note; appends and exact, single-passage
edits refuse a fingerprint that changed since the read. They preserve frontmatter, wikilinks and
unrelated text, and serialize vault asks. Updates capture and check the actual original before publishing with
no-clobber links, keeping a newer public save untouched. Publication needs filesystem hard-link
support (normal APFS/NTFS vaults); an unsupported filesystem refuses before moving the original.
Interrupted publications are recovered on the next requested read/search. If a newer public note
prevents restoration during a live edit, Atlas retains a recovery copy and reports its path.
After a restart, on-demand recovery retains conflicting copies beside the note for manual recovery.

Only vault-relative UTF-8 `.md` notes at most 1 MiB are read or written. Hidden files/folders (including Windows Hidden attributes),
parent traversal, absolute paths, symlinks and dependency folders are excluded. Git-backed vaults
work, with `.git` excluded. Non-Markdown attachments and Obsidian settings are outside this version.
A write that loses its device reply is unconfirmed: read the note on that device before retrying.

## Verification

Automated tests cover OAuth, selected-page operations, token rotation/removal, incomplete results,
unconfirmed writes, native vault selection and restart, cancellation, pagination, confinement,
stale edits, Mac Files exclusion and Connect controls on Mac and Windows. Run `scripts/check`.
Live OAuth requires configured client keys and a user sign-in. Windows platform paths are covered
by tests; an installed Windows desktop and a real Notion workspace remain release smoke checks.
