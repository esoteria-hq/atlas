-- A routine's timing (`UpdateRoutine`'s timing, earlyMinutes and lateMinutes): exact starts a run
-- at its time, flexible anywhere from early_minutes before to late_minutes after it. NULL is a
-- routine saved before timing, which runs exact as it always did.
ALTER TABLE routines ADD COLUMN timing TEXT CHECK (timing IN ('exact', 'flexible'));
ALTER TABLE routines ADD COLUMN early_minutes INTEGER CHECK (early_minutes >= 0);
ALTER TABLE routines ADD COLUMN late_minutes INTEGER CHECK (late_minutes >= 0);
