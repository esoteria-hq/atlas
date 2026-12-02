-- What a result card suggests the rep do next, in Atlas's words, kept apart from what happened
-- (`communication`) so every result shows it in the same place; '' when there is nothing. It
-- is part of what Atlas wrote, so money research reads it with the heading and the message.
ALTER TABLE execution_cards ADD COLUMN your_move TEXT NOT NULL DEFAULT '';
DROP TRIGGER financial_execution_authored;
CREATE TRIGGER financial_execution_authored
AFTER UPDATE OF title,communication,category_reason,communication_refs,your_move ON execution_cards
WHEN NEW.communication IS NOT NULL AND length(trim(NEW.communication))>0
AND (NEW.title IS NOT OLD.title OR NEW.communication IS NOT OLD.communication
     OR NEW.category_reason IS NOT OLD.category_reason OR NEW.communication_refs IS NOT OLD.communication_refs
     OR NEW.your_move IS NOT OLD.your_move) BEGIN
    INSERT INTO financial_cards(card_key,kind,card_id,seed,eligible)
    VALUES('execution:'||NEW.task_id,'execution',NEW.task_id,
      json_object('title',NEW.title,'text',NEW.communication,'your_move',NEW.your_move,
                  'reason',NEW.category_reason),
      CASE WHEN NEW.routine_id LIKE 'brief:%' THEN 0 ELSE 1 END)
    ON CONFLICT(card_key) DO UPDATE SET revision=revision+1,seed=excluded.seed,
      eligible=excluded.eligible,state='pending',session_id=NULL,attempts=0,retry_at=0;
END;
