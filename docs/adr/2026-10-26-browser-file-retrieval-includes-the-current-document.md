# Browser file retrieval includes the current document

A raw file page can contain the requested bytes without any download link. Requiring a link
sent Atlas through tool discovery and unrelated website controls instead of finishing that
download. We amend `2026-10-22-browser-context-files-come-from-observed-links.md`: omitting `ref`
from `browser_fetch_file` selects the current non-HTML HTTP(S) document through native Chrome
identity.
No synthetic link, supplied URL, header, JavaScript or credential argument is introduced.

An optional `name` sets a bounded plain filename directly in this task's downloads directory.
It is included in scope evidence and its digest before GET; changing the name requires fresh
scope. Directory components/control characters refuse, and exclusive finalization preserves
existing files with numbered duplicates. This removes unnecessary terminal copy/rename attempts
without broadening terminal access to the browser-owned downloads directory.

The existing resource owner binds the document node, target, main frame, loader and full URL
before scope review, then rechecks them immediately before GET and throughout transfer.
Existing privacy audits, task/control fences, same-origin binding, redirect refusal, limits,
exclusive task destinations and uncertain-outcome reconciliation apply unchanged. A changed
document refuses before fetching. An explicit link continues to use its original source rules.

This is a new guarded GET of the current document, whose response can differ from the original
navigation response. The retained transfer proves the downloaded bytes, which must be verified
before publication. Reconstructing displayed text cannot preserve original file bytes; terminal
HTTP cannot use the browser's private session; a native Save dialog would add a separate control
path. Website-generated exports should still use their actual Download/Export controls first.
HTML browsing pages refuse current-document mode before transfer, so a file viewer cannot be
silently saved as its displayed file. Explicit observed file links retain their existing types.

A sandboxed raw document has an opaque origin: its CSP can prohibit both main-world driver
preflight and native fetch. For this case only, the resource owner reads the checked public URL
through the existing browser proxy, including its selected route and DNS/private-network guards.
This is a credential-free service GET, not a read of Chrome's authenticated response or cookie
session. Its scope explicitly says `credentials: omit`. The client has no cookie jar, auth or
environment-proxy inheritance, follows no redirects and requests identity encoding; compressed,
HTML, unsuccessful, oversized and incomplete responses refuse. Headers/body waits poll task and
human-control ownership; each retained chunk also rechecks native source and credential privacy.
The same 20-second transfer budget and 64 KiB chunks apply. Nonopaque documents and observed
links keep the native browser reader. CSP and JavaScript permissions are never relaxed. A
sandboxed resource that requires credentials fails honestly instead of borrowing them.

Current-document retrieval skips the generic main-world action preflight because it performs
no page input. Its own isolated native source checks, full credential audit, existing endpoint
admission, account lock and task/control fences remain mandatory. This avoids misclassifying a
pre-dispatch script refusal as an unknown website action while preserving uncertain outcomes
after a transfer actually starts.
