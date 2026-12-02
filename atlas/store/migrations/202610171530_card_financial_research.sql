-- Authored cards and their durable valuation outbox share the author's transaction.
CREATE TABLE financial_cards (
    card_key TEXT PRIMARY KEY,
    kind TEXT NOT NULL CHECK(kind IN ('approval','execution')),
    card_id TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 1,
    seed TEXT NOT NULL,
    eligible INTEGER NOT NULL DEFAULT 1,
    state TEXT NOT NULL DEFAULT 'pending',
    session_id TEXT,
    attempts INTEGER NOT NULL DEFAULT 0,
    retry_at REAL NOT NULL DEFAULT 0,
    error TEXT,
    assessment TEXT,
    assessed_revision INTEGER,
    outcome_id TEXT,
    updated_at REAL NOT NULL DEFAULT 0
);
CREATE TABLE financial_outcomes (
    id TEXT PRIMARY KEY,
    identity TEXT NOT NULL,
    assessment TEXT NOT NULL,
    amount_cents INTEGER,
    aggregate_cents INTEGER,
    currency TEXT,
    book TEXT NOT NULL CHECK(book IN ('grow','save','answer')),
    revision INTEGER NOT NULL DEFAULT 1,
    updated_at REAL NOT NULL
);
CREATE TABLE financial_ledger (
    outcome_id TEXT NOT NULL REFERENCES financial_outcomes(id),
    event_id TEXT NOT NULL,
    amount_cents INTEGER NOT NULL,
    effective_at REAL,
    observed_at REAL NOT NULL,
    stage TEXT NOT NULL,
    book TEXT NOT NULL,
    currency TEXT NOT NULL,
    evidence TEXT NOT NULL,
    PRIMARY KEY(outcome_id,event_id)
);
CREATE TRIGGER financial_approval_insert AFTER INSERT ON approvals BEGIN
    INSERT INTO financial_cards(card_key,kind,card_id,seed)
    VALUES('approval:'||NEW.id,'approval',NEW.id,
      json_object('summary',NEW.summary,'kind',NEW.kind,'payload',json(NEW.payload)));
END;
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
      state='pending',session_id=NULL,attempts=0,retry_at=0;
END;
CREATE TRIGGER financial_execution_authored AFTER UPDATE OF title,communication,category_reason,communication_refs ON execution_cards
WHEN NEW.communication IS NOT NULL AND length(trim(NEW.communication))>0
AND (NEW.title IS NOT OLD.title OR NEW.communication IS NOT OLD.communication
     OR NEW.category_reason IS NOT OLD.category_reason OR NEW.communication_refs IS NOT OLD.communication_refs) BEGIN
    INSERT INTO financial_cards(card_key,kind,card_id,seed,eligible)
    VALUES('execution:'||NEW.task_id,'execution',NEW.task_id,
      json_object('title',NEW.title,'text',NEW.communication,'reason',NEW.category_reason),
      CASE WHEN NEW.routine_id LIKE 'brief:%' THEN 0 ELSE 1 END)
    ON CONFLICT(card_key) DO UPDATE SET revision=revision+1,seed=excluded.seed,
      eligible=excluded.eligible,state='pending',session_id=NULL,attempts=0,retry_at=0;
END;
-- Legacy figures are evidence for research, never realized entries.
INSERT INTO financial_cards(card_key,kind,card_id,seed)
SELECT 'approval:'||id,'approval',id,
 json_object('summary',summary,'kind',kind,'payload',json(payload),'legacy',1) FROM approvals;
INSERT INTO financial_cards(card_key,kind,card_id,seed,eligible)
SELECT 'execution:'||task_id,'execution',task_id,
 json_object('title',title,'text',communication,'reason',category_reason,'legacy',1),
 CASE WHEN routine_id LIKE 'brief:%' THEN 0 ELSE 1 END
FROM execution_cards WHERE communication IS NOT NULL AND length(trim(communication))>0;
CREATE TABLE financial_evidence (
 session_id TEXT NOT NULL, call_id TEXT NOT NULL, content TEXT NOT NULL, observed_at REAL NOT NULL,
 PRIMARY KEY(session_id,call_id)
);
ALTER TABLE financial_ledger ADD COLUMN allocation TEXT NOT NULL DEFAULT '';
ALTER TABLE financial_ledger ADD COLUMN finding TEXT NOT NULL DEFAULT '{}';
ALTER TABLE financial_evidence ADD COLUMN refs TEXT NOT NULL DEFAULT '[]';
CREATE TABLE financial_assessments (
 card_key TEXT NOT NULL, revision INTEGER NOT NULL, assessment TEXT NOT NULL, created_at REAL NOT NULL,
 PRIMARY KEY(card_key,revision)
);
CREATE TABLE financial_dependencies (
 card_key TEXT NOT NULL, connection_id TEXT NOT NULL, resource TEXT NOT NULL,
 observed_at REAL NOT NULL,
 PRIMARY KEY(card_key,connection_id,resource)
);
ALTER TABLE financial_cards ADD COLUMN suppressed INTEGER NOT NULL DEFAULT 0;
CREATE TABLE financial_changes (id INTEGER PRIMARY KEY AUTOINCREMENT, card_key TEXT NOT NULL);
CREATE TRIGGER financial_changed AFTER UPDATE OF state ON financial_cards BEGIN
 INSERT INTO financial_changes(card_key) VALUES(NEW.card_key);
END;
CREATE TRIGGER financial_source_changed AFTER INSERT ON proactive_observations BEGIN
 UPDATE financial_cards SET revision=revision+1,state='pending',session_id=NULL,attempts=0,retry_at=0
 WHERE card_key IN (SELECT card_key FROM financial_dependencies
   WHERE connection_id=NEW.connection_id AND (resource='*' OR resource=NEW.resource OR resource=json_extract(NEW.context_json,'$.message.thread_id') OR NEW.source='connection.ready') AND observed_at<=NEW.received_at);
END;
CREATE TRIGGER financial_source_direction AFTER INSERT ON task_authority BEGIN
 UPDATE financial_cards SET revision=revision+1,state='pending',session_id=NULL,attempts=0,retry_at=0
 WHERE (kind='execution' AND card_id=NEW.task_id) OR
 (kind='approval' AND card_id IN (SELECT a.id FROM approvals a JOIN tasks t ON t.session_id=a.session_id WHERE t.id=NEW.task_id));
END;
CREATE TRIGGER financial_approval_deleted AFTER DELETE ON approvals BEGIN
 DELETE FROM financial_cards WHERE kind='approval' AND card_id=OLD.id;
END;
CREATE TRIGGER financial_execution_deleted AFTER DELETE ON execution_cards BEGIN
 DELETE FROM financial_cards WHERE kind='execution' AND card_id=OLD.task_id;
END;
CREATE TABLE financial_overrides (
 outcome_id TEXT PRIMARY KEY REFERENCES financial_outcomes(id), original TEXT NOT NULL, created_at REAL NOT NULL
);

CREATE TRIGGER financial_execution_insert AFTER INSERT ON execution_cards
WHEN NEW.communication IS NOT NULL AND length(trim(NEW.communication))>0 BEGIN
 INSERT INTO financial_cards(card_key,kind,card_id,seed,eligible)
 VALUES('execution:'||NEW.task_id,'execution',NEW.task_id,
 json_object('title',NEW.title,'text',NEW.communication,'reason',NEW.category_reason),
 CASE WHEN NEW.routine_id LIKE 'brief:%' THEN 0 ELSE 1 END);
END;
CREATE TRIGGER financial_user_legacy_figure AFTER INSERT ON card_worth
WHEN NEW.said_by='rep' BEGIN
 UPDATE financial_cards SET revision=revision+1,state='pending',session_id=NULL,attempts=0,retry_at=0
 WHERE kind='approval' AND card_id=NEW.card_id;
END;
ALTER TABLE financial_cards ADD COLUMN observation_cursor INTEGER NOT NULL DEFAULT 0;
ALTER TABLE financial_cards ADD COLUMN basis_versions TEXT NOT NULL DEFAULT '{}';
ALTER TABLE financial_outcomes ADD COLUMN closed INTEGER NOT NULL DEFAULT 0;
ALTER TABLE financial_ledger ADD COLUMN proof_key TEXT;
CREATE UNIQUE INDEX financial_ledger_proof ON financial_ledger(outcome_id,proof_key);
ALTER TABLE financial_assessments ADD COLUMN session_id TEXT;
ALTER TABLE financial_assessments ADD COLUMN outcome_id TEXT;
ALTER TABLE financial_outcomes ADD COLUMN source_session TEXT;
ALTER TABLE financial_ledger ADD COLUMN session_id TEXT;

ALTER TABLE financial_overrides ADD COLUMN amount_json TEXT;
CREATE TABLE financial_timing (
 outcome_id TEXT NOT NULL, event_id TEXT NOT NULL, effective_at REAL,
 PRIMARY KEY(outcome_id,event_id),
 FOREIGN KEY(outcome_id,event_id) REFERENCES financial_ledger(outcome_id,event_id)
);
ALTER TABLE financial_cards ADD COLUMN profile_fingerprint TEXT;
