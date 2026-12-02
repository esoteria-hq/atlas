# Evidence-backed saving while Atlas works

**Retired 2026-10-23.** The Rolodex became markdown pages the model writes
(`docs/adr/2026-10-23-the-rolodex-is-an-llm-wiki-of-markdown-pages.md`): the nightly reading
files what Atlas learns, and a run writes a page during the day only for the user's word.
`knowledge_save`, its queue, its job and read-time evidence handles are gone. What follows is
the record of what was built.

The approved behavior and acceptance criteria are in
[the feature specification](../../.scratch/evidence-backed-saving/spec.md) and
[implementation tickets](../../.scratch/evidence-backed-saving/README.md).
The [source-boundary decision](../adr/2026-10-19-atlas-may-save-useful-evidence-while-working.md)
amends the historical document-only Wiki boundary.

Atlas may choose useful internal updates during email checks, routines, campaigns, meetings
and research. There is no mandatory save after an interaction. Existing ordinary runs select
changes without a separate extraction call. Rolodex owns structured person/company facts,
relationships, deals and commitments; linked Wiki pages hold additional context and connections.
Connected external CRM and sending rules are unchanged.

## Evidence and identity

Authenticated email reads, confirmed campaign evidence, retained meeting/brief transcript reads,
web search/extract and native public-research results can issue `knowledge_sources` handles.
A handle binds original provider/account/resource, source date when known, observed time,
author and content revision. Possible source references, generated summaries and model-supplied
URLs/dates do not establish evidence. Public research API snapshots are labelled as API results,
not invented web pages. No new provider fetch or paid research call is required.

The model calls `knowledge_save` with a handle, subject, kind, typed change and exact supporting
quote. Subjects use exact email, existing person/company id or verified company domain; names
alone cannot merge records. Adding a new person requires quoted work relevance, such as buying
interest or an active opportunity. Explicit exclusions remain authoritative. Retained meeting
speakers must resolve uniquely for personal structured claims; an invitation is not a held meeting.

## Durable effects and outcomes

Admission copies only selected evidence and returns a save id with actual status. The API drains
up to 50 due units per pass alongside ingestion, checking once per second. The existing worker
also processes `knowledge.save`; it rests while empty. Each application and completion is atomic.
Temporary storage failures retain work and back off from five seconds to at most one hour.
Statuses are queued, applied, no_change, deferred and rejected; `knowledge_save_status` reads them.
A rejected claim is not retried automatically; Atlas offering the same save again (say once the
company it needed is linked) queues it anew, while any other identical save returns its existing
receipt. A save that fails unexpectedly is rejected alone, so it never holds back the saves queued
behind it. Accepted evidence survives chat deletion, temporary
receipt expiry and process restart. Successful changes use existing quiet record notifications.

Temporary read evidence is bounded to 32 pieces/200,000 characters per tool call, with overlapping
20,000-character windows for long text. Per-profile storage retains at most 256 source versions
and five million characters; unaccepted receipts expire after one day. If the supporting passage
is unavailable, Atlas must obtain supported evidence rather than fabricate an admission.

## Corrections, revisions and routing

Source identity, observed content editions and selected change protect replay. A source that
returns to earlier content after an intervening revision is a new edition, rather than an old
completed receipt. Existing ranked Rolodex writers
preserve user corrections and dismissed values; Wiki corrections/forgetting also prevent the same
claim returning through a different source or store. A displaced Rolodex value keeps out a Wiki
"who" line restating it, and any line naming a distinctive value (title, LinkedIn, phone, website);
a sentence that merely uses a company, department or industry word still stands. A read whose
authority lapses before its receipts are attached returns without them. Updating a selected Wiki topic retires only
that source's old contribution; independent corroborating sources remain. Records link by verified
identity and read current Rolodex facts without copying all fields into Wiki.

Business writers preserve currency/amount semantics and reject tentative won deals, invented
relationship proof, unverified promise parties and company financial figures offered as deal value.
Retained transcript attribution is checked against the current artifact revision before application.
Correcting a recording withdraws its superseded Wiki and structured fact contributions atomically;
independent support and user corrections remain eligible. Brief transcripts retain recording
lineage; their old handles become invalid after a recording correction. Unread intermediate
recording corrections still advance the edition so restored content can be selected again.

## Existing reading

Recent-first mail/file ingestion and daily document checks retain their existing limits and
continuation. Later evidence can promote an early automatically classified pitch to a full read;
user exclusions are preserved. A targeted additive migration reopens legacy version-one CSV/XLSX
outcomes without row-continuation checkpoints so unchanged lists can recover missing rows.
No folder mirror, new watcher, separate history pipeline or extra blanket extraction is introduced.

## Verification

See [the verification record](../../.scratch/evidence-backed-saving/verification.md) for focused
checks, review and PR CI. Scripted providers/models and the authenticated fake Mac prove the
selected source-to-record behavior, not live model judgment, production latency or real Mac TCC.
