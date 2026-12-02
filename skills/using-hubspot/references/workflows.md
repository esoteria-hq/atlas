# HubSpot task procedures

## Find or deduplicate CRM records

Search contacts and companies using stable email, domain or native IDs. Read object properties
and associations before choosing a match; keep contacts separate from their companies and never
merge records by display name.

## Change a deal or record

Read the current object, existing pipeline/stage and owner IDs. Discover the permitted update
operation, put path/query fields in parameters and the payload in body, preserve unrelated
properties, then read back the change and its associations.

## Record sales activity

Resolve the actual contact/company/deal relationship before recording a note, task or meeting.
Check for existing campaign-owned activity so an API call does not duplicate the campaign
dispatcher log. Sequences and sends retain their separate effects and review.
