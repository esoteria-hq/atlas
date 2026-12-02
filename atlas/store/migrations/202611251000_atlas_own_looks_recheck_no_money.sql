-- Atlas's own look at an Open item is not a change in an app: an item's Next check coming due
-- (`atlas.check`) and the Round's Wake-up on an item (`atlas.round`) are admitted on the item's
-- thread (`round_wake_ups.thread_of`), and the trigger counted that as the thread changing. Live
-- 2026-11-25 every hourly "nothing new" check on a PR's item queued the money check of the card
-- from that PR's thread again, stopping the one running. What such a look finds re-checks the
-- card through the Open item's facts or the card's words
-- (docs/adr/2026-11-04-money-checks-rerun-only-on-a-real-change.md).
DROP TRIGGER financial_source_changed;
CREATE TRIGGER financial_source_changed AFTER UPDATE OF task_id ON proactive_observations
WHEN OLD.task_id IS NULL AND NEW.task_id IS NOT NULL AND NEW.closed_reason IS NULL
AND NEW.source NOT IN ('atlas.check','atlas.round') BEGIN
 UPDATE financial_cards SET revision=revision+1,state='pending',session_id=NULL,attempts=0,retry_at=0
 WHERE card_key IN (SELECT card_key FROM financial_dependencies
   WHERE connection_id=NEW.connection_id AND (resource='*' OR resource=NEW.resource OR resource=json_extract(NEW.context_json,'$.message.thread_id') OR NEW.source='connection.ready') AND observed_at<=NEW.received_at)
 AND card_key IN (SELECT card_key FROM financial_followed);
END;
