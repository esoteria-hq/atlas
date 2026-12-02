-- The rep's Atlas balance: the prepaid dollars for Atlas-supplied sales work, as dated entries
-- (docs/adr/2026-10-15-stackless-work-is-paid-from-an-atlas-balance-at-supplier-cost.md), read and
-- written by atlas/store/atlas_balance.py. Amounts are exact integer millionths of a dollar, never
-- negative: the kind says which way an entry moves the balance. Times are Unix seconds (REAL).
-- Atlas's own cost records (call_allowances, research_charges) are separate and never move it.

CREATE TABLE atlas_balance_entries (
    id TEXT PRIMARY KEY,
    -- grant: adds to the balance. hold: sets a Sales quote's maximum aside. charge: what one
    -- provider call cost, inside its quote's hold. release: what the settled quote gives back.
    kind TEXT NOT NULL CHECK (kind IN ('grant', 'hold', 'charge', 'release')),
    -- Only a charge may be a fraction of a cent (a data lookup costs a tenth of one), so the
    -- balance only ever moves in whole cents.
    amount_micro_usd INTEGER NOT NULL
        CHECK (amount_micro_usd >= 0 AND (kind = 'charge' OR amount_micro_usd % 10000 = 0)),
    at REAL NOT NULL,
    -- The Sales quote the entry belongs to; NULL only for a grant.
    quote_id TEXT CHECK ((kind = 'grant') = (quote_id IS NULL)),
    -- A charge's provider and the provider's own reference (a Blitz request id, an Instantly
    -- order id), for reconciling with the suppliers' bills; NULL for every other kind.
    provider TEXT CHECK ((kind = 'charge') = (provider IS NOT NULL)),
    provider_reference TEXT CHECK (kind = 'charge' OR provider_reference IS NULL)
);

-- A quote is paid once: one hold each.
CREATE UNIQUE INDEX atlas_balance_one_hold_per_quote
    ON atlas_balance_entries (quote_id) WHERE kind = 'hold';
CREATE INDEX atlas_balance_by_quote ON atlas_balance_entries (quote_id, kind);

-- Every Profile, existing and new, starts with a $1,000.00 testing grant, once.
INSERT INTO atlas_balance_entries (id, kind, amount_micro_usd, at)
VALUES ('testing-grant', 'grant', 1000000000, CAST(strftime('%s', 'now') AS REAL));
