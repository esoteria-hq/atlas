-- A card's money check runs again only on a real change to what it is about, and only while the
-- card is still followed (docs/adr/2026-11-04-money-checks-rerun-only-on-a-real-change.md).
--
-- Status cards: a card that only says how Atlas's own work went (a routine's missed run, work
-- that ended before it finished, the Open-items move, a login card) has no money to check, so
-- its words never queue one, however often they're rewritten (`execution_cards.STATUS_CARD`).
-- A table of its own, not a column on execution_cards: the release before reads that table's
-- rows by position.
CREATE TABLE status_cards (task_id TEXT PRIMARY KEY);
INSERT OR IGNORE INTO status_cards(task_id)
SELECT task_id FROM execution_cards
WHERE (origin_kind='routine' AND origin_id LIKE 'missed:%')
   OR (origin_kind='event' AND origin_id='open_items_cleanup')
   OR task_id IN (SELECT task_id FROM login_cards)
   OR communication LIKE 'This work ended before it finished.%';
UPDATE financial_cards SET state='ignored',session_id=NULL
WHERE kind='execution' AND state IN ('pending','retry','researching')
  AND card_id IN (SELECT task_id FROM status_cards);

-- The cards a change may queue a money check for again: not one stopped, ignored or blocked
-- (after six failures), not a status card, not an approval card once decided, sent, dismissed,
-- withdrawn or expired (only a pending one may still change), and not an Atlas card the user
-- dismissed or Atlas withdrew. A card's first check runs whatever happens to it.
CREATE VIEW financial_followed AS
SELECT f.card_key FROM financial_cards f
WHERE f.state NOT IN ('stopped','ignored','blocked')
AND CASE f.kind
  WHEN 'approval' THEN EXISTS (SELECT 1 FROM approvals a WHERE a.id=f.card_id AND a.status='pending')
  ELSE NOT EXISTS (SELECT 1 FROM status_cards s WHERE s.task_id=f.card_id)
   AND NOT EXISTS (SELECT 1 FROM execution_attention x WHERE x.task_id=f.card_id AND x.declined=1)
END;

DROP TRIGGER financial_approval_update;
CREATE TRIGGER financial_approval_update AFTER UPDATE OF payload,summary ON approvals
WHEN NEW.summary IS NOT OLD.summary OR
 EXISTS (SELECT fullkey,atom,type FROM json_tree(NEW.payload)
         EXCEPT SELECT fullkey,atom,type FROM json_tree(OLD.payload)) OR
 EXISTS (SELECT fullkey,atom,type FROM json_tree(OLD.payload)
         EXCEPT SELECT fullkey,atom,type FROM json_tree(NEW.payload)) BEGIN
    INSERT INTO financial_cards(card_key,kind,card_id,seed)
    VALUES('approval:'||NEW.id,'approval',NEW.id,
      json_object('summary',NEW.summary,'kind',NEW.kind,'payload',json(NEW.payload)))
    ON CONFLICT(card_key) DO UPDATE SET revision=revision+1,seed=excluded.seed,
      state='pending',session_id=NULL,attempts=0,retry_at=0
    WHERE financial_cards.card_key IN (SELECT card_key FROM financial_followed);
END;

DROP TRIGGER financial_execution_insert;
CREATE TRIGGER financial_execution_insert AFTER INSERT ON execution_cards
WHEN NEW.communication IS NOT NULL AND length(trim(NEW.communication))>0
AND NOT EXISTS (SELECT 1 FROM status_cards WHERE task_id=NEW.task_id) BEGIN
 INSERT INTO financial_cards(card_key,kind,card_id,seed,eligible)
 VALUES('execution:'||NEW.task_id,'execution',NEW.task_id,
 json_object('title',NEW.title,'text',NEW.communication,'reason',NEW.category_reason),
 CASE WHEN NEW.routine_id LIKE 'brief:%' THEN 0 ELSE 1 END);
END;

DROP TRIGGER financial_execution_authored;
CREATE TRIGGER financial_execution_authored
AFTER UPDATE OF title,communication,category_reason,communication_refs,your_move ON execution_cards
WHEN NEW.communication IS NOT NULL AND length(trim(NEW.communication))>0
AND (NEW.title IS NOT OLD.title OR NEW.communication IS NOT OLD.communication
     OR NEW.category_reason IS NOT OLD.category_reason OR NEW.communication_refs IS NOT OLD.communication_refs
     OR NEW.your_move IS NOT OLD.your_move)
AND NOT EXISTS (SELECT 1 FROM status_cards WHERE task_id=NEW.task_id) BEGIN
    INSERT INTO financial_cards(card_key,kind,card_id,seed,eligible)
    VALUES('execution:'||NEW.task_id,'execution',NEW.task_id,
      json_object('title',NEW.title,'text',NEW.communication,'your_move',NEW.your_move,
                  'reason',NEW.category_reason),
      CASE WHEN NEW.routine_id LIKE 'brief:%' THEN 0 ELSE 1 END)
    ON CONFLICT(card_key) DO UPDATE SET revision=revision+1,seed=excluded.seed,
      eligible=excluded.eligible,state='pending',session_id=NULL,attempts=0,retry_at=0
    WHERE financial_cards.card_key IN (SELECT card_key FROM financial_followed);
END;

-- A change in an app the card's check read re-checks it once the change goes ahead: admitted to
-- a run (past the Decision model and the Coordinator), never one they let go or cancel.
DROP TRIGGER financial_source_changed;
CREATE TRIGGER financial_source_changed AFTER UPDATE OF task_id ON proactive_observations
WHEN OLD.task_id IS NULL AND NEW.task_id IS NOT NULL AND NEW.closed_reason IS NULL BEGIN
 UPDATE financial_cards SET revision=revision+1,state='pending',session_id=NULL,attempts=0,retry_at=0
 WHERE card_key IN (SELECT card_key FROM financial_dependencies
   WHERE connection_id=NEW.connection_id AND (resource='*' OR resource=NEW.resource OR resource=json_extract(NEW.context_json,'$.message.thread_id') OR NEW.source='connection.ready') AND observed_at<=NEW.received_at)
 AND card_key IN (SELECT card_key FROM financial_followed);
END;

DROP TRIGGER financial_source_direction;
CREATE TRIGGER financial_source_direction AFTER INSERT ON task_authority BEGIN
 UPDATE financial_cards SET revision=revision+1,state='pending',session_id=NULL,attempts=0,retry_at=0
 WHERE ((kind='execution' AND card_id=NEW.task_id) OR
 (kind='approval' AND card_id IN (SELECT a.id FROM approvals a JOIN tasks t ON t.session_id=a.session_id WHERE t.id=NEW.task_id)))
 AND card_key IN (SELECT card_key FROM financial_followed);
END;

DROP TRIGGER financial_user_legacy_figure;
CREATE TRIGGER financial_user_legacy_figure AFTER INSERT ON card_worth
WHEN NEW.said_by='rep' BEGIN
 UPDATE financial_cards SET revision=revision+1,state='pending',session_id=NULL,attempts=0,retry_at=0
 WHERE kind='approval' AND card_id=NEW.card_id
 AND card_key IN (SELECT card_key FROM financial_followed);
END;

-- A status card's row goes with its card.
CREATE TRIGGER status_card_deleted AFTER DELETE ON execution_cards BEGIN
 DELETE FROM status_cards WHERE task_id=OLD.task_id;
END;
