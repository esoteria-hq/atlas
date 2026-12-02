-- When Atlas last found a Drive file removed from the rep's drive (trashed, in the recycle bin, or
-- gone), so its file card says so instead of opening it; cleared when Atlas finds it there again.
ALTER TABLE drive_files ADD COLUMN removed_at REAL;
