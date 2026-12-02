ALTER TABLE proactive_observations ADD COLUMN sequence INTEGER NOT NULL DEFAULT 0;
UPDATE proactive_observations SET sequence=rowid;
CREATE INDEX proactive_observations_source_sequence
 ON proactive_observations(source,connection_id,resource,sequence);
CREATE TABLE source_observation_clock (
 id INTEGER PRIMARY KEY CHECK(id=1),
 sequence INTEGER NOT NULL
);
INSERT INTO source_observation_clock VALUES
 (1,(SELECT COALESCE(MAX(sequence),0) FROM proactive_observations));
CREATE TABLE source_observation_watermarks (
 source TEXT NOT NULL,
 connection_id TEXT NOT NULL,
 resource TEXT NOT NULL,
 sequence INTEGER NOT NULL,
 PRIMARY KEY(source,connection_id,resource)
);
INSERT INTO source_observation_watermarks
 SELECT source,connection_id,resource,MAX(sequence) FROM proactive_observations
 GROUP BY source,connection_id,resource;

CREATE TABLE task_source_origins (
 task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
 source TEXT NOT NULL,
 connection_id TEXT NOT NULL,
 resource TEXT NOT NULL,
 sequence INTEGER NOT NULL,
 PRIMARY KEY(task_id,source,connection_id,resource)
);
INSERT INTO task_source_origins
 SELECT task_id,source,connection_id,resource,MAX(sequence) FROM proactive_observations
 WHERE task_id IS NOT NULL GROUP BY task_id,source,connection_id,resource;

CREATE TRIGGER proactive_observations_source_owner AFTER UPDATE OF task_id
 ON proactive_observations WHEN NEW.task_id IS NOT NULL BEGIN
 INSERT INTO task_source_origins VALUES
 (NEW.task_id,NEW.source,NEW.connection_id,NEW.resource,NEW.sequence)
 ON CONFLICT(task_id,source,connection_id,resource)
 DO UPDATE SET sequence=MAX(sequence,excluded.sequence);
END;

CREATE TRIGGER proactive_observations_sequence AFTER INSERT ON proactive_observations BEGIN
 UPDATE source_observation_clock SET sequence=sequence+1 WHERE id=1;
 UPDATE proactive_observations
 SET sequence=(SELECT sequence FROM source_observation_clock WHERE id=1) WHERE id=NEW.id;
 INSERT INTO source_observation_watermarks VALUES
 (NEW.source,NEW.connection_id,NEW.resource,(SELECT sequence FROM source_observation_clock))
 ON CONFLICT(source,connection_id,resource) DO UPDATE SET sequence=excluded.sequence;
 INSERT INTO task_source_origins
 SELECT task_id,source,connection_id,resource,sequence FROM proactive_observations
 WHERE id=NEW.id AND task_id IS NOT NULL
 ON CONFLICT(task_id,source,connection_id,resource)
 DO UPDATE SET sequence=MAX(sequence,excluded.sequence);
END;

CREATE TABLE task_source_snapshots (
 task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
 sequence INTEGER
);
-- Legacy work has no proved read checkpoint; compare each retained originating observation.
INSERT INTO task_source_snapshots SELECT id,NULL FROM tasks;

CREATE TABLE review_source_guards (
 card_id TEXT NOT NULL REFERENCES approvals(id) ON DELETE CASCADE,
 source TEXT NOT NULL,
 connection_id TEXT NOT NULL,
 resource TEXT NOT NULL,
 invalidated INTEGER NOT NULL DEFAULT 0 CHECK(invalidated IN (0,1)),
 PRIMARY KEY(card_id,source,connection_id,resource)
);
CREATE INDEX review_source_guards_resource
 ON review_source_guards(source,connection_id,resource);

WITH RECURSIVE family(card_id,task_id) AS (
 SELECT r.card_id,t.id FROM action_reviews r JOIN tasks t ON t.id=r.task_id
 JOIN approvals a ON a.id=r.card_id WHERE a.status IN ('pending','sending')
 UNION
 SELECT f.card_id,t.parent_id FROM family f JOIN tasks t ON t.id=f.task_id
 WHERE t.parent_id IS NOT NULL
 UNION
 SELECT f.card_id,t.id FROM family f JOIN tasks t ON t.parent_id=f.task_id
 UNION
 SELECT f.card_id,e.execution_id FROM family f JOIN execution_followups e ON e.task_id=f.task_id
 UNION
 SELECT f.card_id,e.task_id FROM family f JOIN execution_followups e ON e.execution_id=f.task_id
), origins AS (
 SELECT f.card_id,o.source,o.connection_id,o.resource,MAX(o.sequence) sequence
 FROM family f JOIN task_source_origins o ON o.task_id=f.task_id
 GROUP BY f.card_id,o.source,o.connection_id,o.resource
)
INSERT INTO review_source_guards(card_id,source,connection_id,resource,invalidated)
 SELECT o.card_id,o.source,o.connection_id,o.resource,
 (SELECT n.sequence FROM source_observation_watermarks n WHERE n.source=o.source
 AND n.connection_id=o.connection_id AND n.resource=o.resource)>o.sequence FROM origins o;
