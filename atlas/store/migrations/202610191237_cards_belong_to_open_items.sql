-- An Atlas card from Atlas's own work belongs to the Open item it is about; briefs, write-ups,
-- saved routines' runs and the rep's own work have none. Added last, where `execution_cards.Card`
-- reads it. An Open item check's cards and the card for an item past its deadline take their item.
ALTER TABLE execution_cards ADD COLUMN open_item_id TEXT REFERENCES open_items(id) ON DELETE SET NULL;
UPDATE execution_cards SET open_item_id =
  (SELECT k.item_id FROM open_item_checks k WHERE k.routine_id = execution_cards.routine_id)
WHERE origin_kind = 'check' AND routine_id IS NOT NULL;
UPDATE execution_cards SET open_item_id = substr(origin_id, 11)
WHERE origin_kind = 'follow' AND origin_id LIKE 'open-item:%'
  AND substr(origin_id, 11) IN (SELECT id FROM open_items);
CREATE INDEX execution_cards_by_open_item ON execution_cards(open_item_id)
WHERE open_item_id IS NOT NULL;
