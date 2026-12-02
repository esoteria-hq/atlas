-- Where on the cloud computer each published file came from, and the PDF copy of an Office file.
ALTER TABLE published_files ADD COLUMN source_path TEXT;
ALTER TABLE published_files ADD COLUMN copy_of TEXT;
CREATE INDEX published_files_copy_of ON published_files(copy_of);
