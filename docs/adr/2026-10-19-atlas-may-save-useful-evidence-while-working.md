# Atlas may save useful evidence in its internal records while working

Status: superseded 2026-10-23 by `docs/adr/2026-10-23-the-rolodex-is-an-llm-wiki-of-markdown-pages.md`.
The nightly reading files what Atlas learns into Rolodex pages; during the day a run writes a page
only for what changes what Atlas may do or what the user asks to change. `knowledge_save` is gone.

Atlas may save meaningful, source-backed additions and changes to its internal Rolodex and LLM wiki when ordinary work uncovers them, without a separate approval for each internal update. Saving is discretionary: an interaction need not produce an update, and source claims retain their origin and date rather than becoming the rep's word. Duplicate evidence must not create duplicate records, and the rep's corrections remain protected. This grants no new authority to change a connected external CRM.

Atlas may add a newly discovered person to Rolodex before direct contact when source evidence establishes clear relevance to the rep's work, such as expressed buying interest, a role in an active opportunity, or importance to a requested task. Merely appearing in research or on a prospect list is insufficient, and a person explicitly excluded by the rep stays excluded. This amends the prior direct-contact or external-CRM requirement for researched prospects.

The LLM wiki may retain useful evidence about people and companies from email, meetings, and research as well as Mac documents, with the original source and date attached. This amends the document-only source boundary in `2026-10-10-the-llm-wiki-is-people-and-companies-beside-the-rolodex.md` and `2026-10-10-the-llm-wiki-reads-documents-where-they-sit.md`. It does not authorize blind copying between Wiki and Rolodex, presenting outside evidence as the rep's word, or treating a proposal as a confirmed deal. Existing Mac document reading remains in place; broadening the accepted sources does not require mirroring the source documents.

Newly learned information is routed by meaning rather than copied wholesale into both stores. Rolodex owns structured person/company details, the rep's relationships, deals, and commitments; the LLM wiki keeps additional sourced context about people and companies, such as buying priorities and connections. Records and supporting evidence are linked so Atlas can read them together without independently maintained copies of the same fact drifting apart. This amends the prior document-only separation while preserving the prohibition on automatic bidirectional copying; the original source remains the evidence, not the other store's generated prose.

Email checks, routines, campaigns, meetings, and research may all initiate this saving. Once Atlas chooses a meaningful update, it is queued durably so interruption or failure does not lose the chosen work, and eligible attempts are retried. Updates are processed promptly as work arrives rather than reserved for an end-of-day batch. A considered interaction may produce no useful change; that is a valid outcome, not a requirement to invent an update. The user confirmed this complete behavior on 2026-10-19.

The ordinary model run selects the supported change; processing does not add a second model
extraction call. Authenticated adapters issue opaque evidence handles, distinct from possible
source references or generated summaries. Temporary excerpts expire after one day and are bounded
to 256 source versions and five million characters per profile; accepted work copies only selected
quotes and immutable provenance. The API drains accepted work independently of long ingestion
jobs, with the existing worker as recovery. Applying an update and recording its outcome share
one transaction. This trades unrestricted capture for bounded, verifiable evidence and preserves
existing provider/model budgets. See `docs/specs/2026-10-19-evidence-backed-saving.md`.

Content hashes identify evidence but cannot alone identify the current edition: A→B→A must
restore A after B rather than return a stale completed receipt. Source heads therefore track
observed editions. Structured facts retain independently ranked source contributions, so a
corrected retained recording can withdraw its old authority without dismissing a value the rep
may still accept from another source.
