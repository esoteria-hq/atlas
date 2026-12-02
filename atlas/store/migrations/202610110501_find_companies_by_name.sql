-- A company is found by its name, case aside, at every row of a CSV upload and every fact naming
-- someone's company, so the lookup can't read every company each time
-- (.scratch/rolodex/issues/16-csv-upload.md): by the name it has now, and by any name it has had
-- (its name facts). Company names are kept on one line, spaces single, so lowercase is enough.

CREATE INDEX companies_by_name ON companies (lower(name));

CREATE INDEX company_names_by_name ON facts (lower(value))
WHERE subject = 'company' AND field = 'name';
