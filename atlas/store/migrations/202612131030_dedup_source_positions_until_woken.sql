UPDATE source_positions
SET next_at = 253402300799.0
WHERE problem IS NULL
  AND (
    product LIKE '%:item:%'
    OR product LIKE 'graph:handled:%'
    OR product LIKE 'campaign-receipt:%'
    OR product LIKE 'lifecycle:link.purchase:%'
  );
