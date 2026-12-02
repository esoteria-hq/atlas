-- Projection-only changes advance card state without changing the reviewed content.

CREATE TRIGGER approval_attention_card_version_insert AFTER INSERT ON approval_attention
BEGIN
    UPDATE approvals SET state_revision=state_revision+1 WHERE id=NEW.card_id;
END;

CREATE TRIGGER approval_attention_card_version_update AFTER UPDATE ON approval_attention
BEGIN
    UPDATE approvals SET state_revision=state_revision+1 WHERE id=NEW.card_id;
END;

CREATE TRIGGER approval_attention_card_version_delete AFTER DELETE ON approval_attention
BEGIN
    UPDATE approvals SET state_revision=state_revision+1 WHERE id=OLD.card_id;
END;

CREATE TRIGGER failed_card_dismissals_card_version_insert AFTER INSERT ON failed_card_dismissals
BEGIN
    UPDATE approvals SET state_revision=state_revision+1 WHERE id=NEW.card_id;
END;

CREATE TRIGGER failed_card_dismissals_card_version_update AFTER UPDATE ON failed_card_dismissals
BEGIN
    UPDATE approvals SET state_revision=state_revision+1 WHERE id=NEW.card_id;
END;

CREATE TRIGGER failed_card_dismissals_card_version_delete AFTER DELETE ON failed_card_dismissals
BEGIN
    UPDATE approvals SET state_revision=state_revision+1 WHERE id=OLD.card_id;
END;

CREATE TRIGGER checked_tries_card_version_insert AFTER INSERT ON checked_tries
BEGIN
    UPDATE approvals SET state_revision=state_revision+1 WHERE id=NEW.card_id;
END;

CREATE TRIGGER checked_tries_card_version_update AFTER UPDATE ON checked_tries
BEGIN
    UPDATE approvals SET state_revision=state_revision+1 WHERE id=NEW.card_id;
END;

CREATE TRIGGER checked_tries_card_version_delete AFTER DELETE ON checked_tries
BEGIN
    UPDATE approvals SET state_revision=state_revision+1 WHERE id=OLD.card_id;
END;
