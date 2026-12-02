# Browser-context files come from observed links

The link-only source restriction is amended by
`2026-10-26-browser-file-retrieval-includes-the-current-document.md` for the native current
HTTP(S) document. The transfer and authority constraints below remain in force.

Some requested website files need the active browser's cookie session or a document-created blob.
Atlas exposes a typed observed-link reference and optional byte limit, with requested-action
scope. The service resolves native link facts in an isolated world and binds target, main frame,
loader, original node and full resource identity. Query strings stay private to the guarded
driver and browser; cookies stay inside Chrome. Scope evidence shows the resource path, label, destination name and source identity.
The model supplies no URL, headers, script, credentials or request method.

Only same-origin HTTP(S) and same-origin blob links are supported. Fetch uses native same-origin
credentials and mode, no-store and redirect:error: every redirect fails visibly. The browser UID's
existing network firewall still applies. Decoded bytes are capped at 50 MB (the caller may lower
that), chunks at 64 KiB and transfer time at 20 seconds within the original operation deadline.
Task/control and source identity are checked before GET and each retained chunk, with complete
credential audits. Website-held headers and body waits poll ownership; Stop or Take over aborts
the reader promptly. Finalization and reader/object teardown drain through cancellation.

The initiating request owns this bounded transfer. Concurrent retained status reads observe one
receipt without issuing another GET; browser recovery, polling and transport loss never resume
or repeat it. Existing transfer metadata distinguishes progressing, failed, unknown and completed.
Partial bytes never become a completed outcome. Exclusive task destinations preserve duplicate
filenames, and final regular-file bytes must be verified. Completion does not establish correct
contents or business success. Lost replies require reconciliation through the existing task path.
Account-writer serialization, LinkedIn pacing, execution/control guards and explicit Hand back
remain in place. Long ordinary native exports continue through their existing event observer.
