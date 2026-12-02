-- A verified source notice that arrives during a source read must survive the saved next-check time.
CREATE TABLE source_wakes (
 connection_id TEXT NOT NULL REFERENCES connections(id) ON DELETE CASCADE,
 product TEXT NOT NULL,
 generation INTEGER NOT NULL,
 acknowledged INTEGER NOT NULL DEFAULT 0,
 PRIMARY KEY(connection_id,product)
);
