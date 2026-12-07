-- An Atlas mailbox order begun before orders kept their quote's lines takes them from its quote's
-- card, which every order names (deleting the card deletes its order).
UPDATE atlas_mailbox_orders
SET lines = COALESCE(
    (SELECT json_extract(approvals.payload, '$.lines') FROM approvals
     WHERE approvals.id = atlas_mailbox_orders.quote_id),
    '[]'
)
WHERE lines IS NULL;
