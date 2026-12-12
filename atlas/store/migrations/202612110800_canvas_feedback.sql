-- User Good/Bad page feedback recorded on a Canvas version.
ALTER TABLE canvases ADD COLUMN feedback TEXT;
ALTER TABLE canvases ADD COLUMN feedback_version INTEGER;
ALTER TABLE canvases ADD COLUMN feedback_at REAL;
