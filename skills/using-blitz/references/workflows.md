# Blitz Workflows

## 1. Check account access and remaining records

Call `get_key_info` first when you need to confirm which endpoints the user's Blitz plan allows
(for example, phone lookups require a paid Blitz plan rather than the free trial) or how many
`records_remaining` are available before running a multi-page search.

## 2. Company to decision-maker to work email

1. If you only have a company domain (such as `acme.com`), call `domain_to_linkedin` to get the
   exact `company_linkedin_url`.
2. Call `find_decision_maker` with `company_linkedin_url`, a prioritized `cascade` of title tiers
   (for example tier 1 `["VP Sales", "CRO"]`, tier 2 `["Head of Sales", "Director of Sales"]`),
   and a small `max_results`.
   - Or call `find_employees` when you want to filter by structured `job_level` (`C-Team`, `VP`,
     `Director`, `Manager`) and `job_function` instead of title keywords.
3. For the selected person's `person_linkedin_url`, call `find_work_email` (and `find_phone` only
   when the user asked for a phone number).
4. Save verified targets with `SaveAppProspects` when building a retained prospect list.

## 3. Broad ICP search (people or companies)

1. Use `search_companies` to find companies by `industry`, `employee_range` or `employee_count`,
   `hq`, `keywords`, `revenue`, `total_funding`, `last_funding_type` or `mx.provider`.
2. Use `search_people` to find decision-makers directly across many companies in one call,
   combining `company` filters and `people` filters (title, seniority, location, headline).
3. Pass `cursor` from the previous response only when the user wants the next page.

## 4. Hiring signals and job-based targeting

- Use `find_hiring_companies` to find companies currently posting matching roles (`job` filters
  combined with `company` filters).
- Use `list_company_jobs` with `company_linkedin_url` to inspect open roles at a known target
  account.
- Use `search_jobs` to scan postings across the market by title, location, workplace type or
  recency.

## 5. Reverse lookups and org sizing

- Given an email or phone number without a profile, call `email_to_person` or `phone_to_person`.
- To understand a target account's footprint before outreach, call `enrich_company`,
  `company_employee_countries` or `company_employee_departments`.
