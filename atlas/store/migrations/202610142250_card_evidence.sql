-- Keep bounded supporting facts with communication rather than only their decline fingerprint.
ALTER TABLE execution_attention ADD COLUMN evidence_json TEXT NOT NULL DEFAULT '[]';
