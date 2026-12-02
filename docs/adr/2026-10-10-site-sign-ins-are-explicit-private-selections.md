# Site sign-ins are explicit private selections

**Status:** superseded by `docs/adr/2026-10-29-sign-ins-are-saved-once-for-every-task.md`.

A rep deliberately selects a named portal sign-in for another task, rather than letting all browsers share a mutable Chrome profile. The cloud service clones only that origin's cookies and local storage into the destination's private browser and persists the selection in service-only files on the encrypted data disk; the engine and models receive only a selection ID, origin and label. Existing selections cannot be silently replaced. Writes against a selected account are serialized, human takeover holds exclude sibling writers, and task deletion removes unreferenced selections. Cookies can become stale and sites can rotate sessions; sharing is a local snapshot, not a claim that the site supports simultaneous sessions.

Cookies identify saved sessions, not authenticated account identity. All selected accounts on
the same origin therefore share one mutation lock and protected human hold. This conservatively
serializes different accounts at that site too; distinct origins remain independent.
