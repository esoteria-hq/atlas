-- A hold keeps its Sales quote's exact maximum (atlas/store/atlas_balance.py): the hold sets the
-- maximum aside rounded up to the cent, but the quote's charges may come to no more than the
-- maximum itself. NULL for every other kind, and for a hold made before this, whose charges may
-- come to its whole amount.
ALTER TABLE atlas_balance_entries ADD COLUMN maximum_micro_usd INTEGER
    CHECK (maximum_micro_usd IS NULL OR (kind = 'hold' AND maximum_micro_usd >= 0));
