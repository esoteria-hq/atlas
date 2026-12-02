-- When the rep added someone: by hand, or by a row of a CSV the rep handed in, whether or not the
-- Rolodex remembered them already. Someone the rep added shows (with their relationship's tab,
-- whatever proves it), where proof alone shows no one the rep was never in touch with
-- (.scratch/rolodex/spec.md, Who shows). NULL: the rep never added them.

ALTER TABLE people ADD COLUMN added_at REAL;

UPDATE people SET added_at = created_at WHERE came_in IN ('rep', 'csv');

UPDATE people SET added_at = (
    SELECT min(f.recorded_at) FROM facts f
    WHERE f.subject = 'person' AND f.subject_id = people.id AND f.seen_where LIKE 'your CSV %'
)
WHERE added_at IS NULL AND EXISTS (
    SELECT 1 FROM facts f
    WHERE f.subject = 'person' AND f.subject_id = people.id AND f.seen_where LIKE 'your CSV %'
);
