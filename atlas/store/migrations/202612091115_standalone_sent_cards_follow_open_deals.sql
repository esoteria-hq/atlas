-- Standalone sent approval cards with an open Grow/Save benefit stay followed for external
-- source changes on their dependencies so realization evidence (for example, a reply confirming
-- a signed deal or refund) can move their money from in play to realized. Cards owned by an Atlas
-- execution card (`action_reviews`), Answer cards, dismissed cards, and already-closed outcomes
-- are untouched.
DROP TRIGGER financial_source_changed;
CREATE TRIGGER financial_source_changed AFTER UPDATE OF task_id ON proactive_observations
WHEN OLD.task_id IS NULL AND NEW.task_id IS NOT NULL AND NEW.closed_reason IS NULL
AND NEW.source NOT IN ('atlas.check','atlas.round') BEGIN
 UPDATE financial_cards SET revision=revision+1,state='pending',session_id=NULL,attempts=0,retry_at=0
 WHERE card_key IN (SELECT card_key FROM financial_dependencies
   WHERE connection_id=NEW.connection_id AND (resource='*' OR resource=NEW.resource OR resource=json_extract(NEW.context_json,'$.message.thread_id') OR NEW.source='connection.ready') AND observed_at<=NEW.received_at)
 AND (
   card_key IN (SELECT card_key FROM financial_followed)
   OR (
     kind='approval'
     AND state NOT IN ('stopped','ignored','blocked')
     AND EXISTS (SELECT 1 FROM approvals a WHERE a.id=financial_cards.card_id AND a.status='sent')
     AND NOT EXISTS (SELECT 1 FROM action_reviews r WHERE r.card_id=financial_cards.card_id)
     AND EXISTS (
       SELECT 1 FROM financial_outcomes o
       WHERE o.id=financial_cards.outcome_id AND o.closed=0 AND o.book IN ('grow','save')
     )
   )
 );
END;
