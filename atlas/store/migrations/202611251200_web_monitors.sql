-- Which of Perplexity's monitors each web watch of a routine drives (`store.web_monitors`): the
-- routine, its watch's key (a hash of the watch, never its words) and the monitor's id, so each run
-- reuses its monitor rather than making another.
CREATE TABLE web_monitors (
    routine_id TEXT NOT NULL REFERENCES routines(id) ON DELETE CASCADE,
    watch TEXT NOT NULL,
    monitor_id TEXT NOT NULL,
    PRIMARY KEY (routine_id, watch)
);
