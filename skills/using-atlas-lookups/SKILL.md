---
name: using-atlas-lookups
description: "When the user wants Atlas itself to find companies, people, work emails, US phones, job postings or profiles, or who an email or phone belongs to, and names no tool of their own ('find VPs of Sales at these 40 companies'), read this before your first lookup or its quote. Who to target is prospecting."
requires_tools: [FindProspectCompanies, FindProspects, FindProspectEmails, FindProspectPhones, ReadPartnerResult]
---

# Using Atlas's lookups

Use Atlas's data service only where it is offered for this user. Honor a user's named tool for
that step. Discover operations with GetDynamicTools, inspect their exact inputs with GetDynamicTools,
then execute with CallDynamicTool. Search by the business action or exact names below. Schemas are
pinned to the supported API; do not invent fields, URLs, credentials or operations.

## Choose the operation

The four convenient list tools remain useful: FindProspectCompanies searches company criteria
or hiring signals; FindProspects searches roles at a saved Company list or matching
companies; FindProspectEmails fills a saved prospect list's missing work emails from LinkedIn
profiles; FindProspectPhones fills US phones only when requested. These tools handle their own
bounded pagination and list updates.

For the full filter set, richer results or another capability, use a concrete data operation:

| Tool | Choose it when | Quote step |
|---|---|---|
| FindPartnerPeople | Search people across companies with company and person filters | people |
| FindPartnerEmployees | Map one company's employees by level, department or location | people |
| FindPartnerDecisionMaker | Prefer one buyer role, falling back to other roles in priority order | people |
| FindPartnerCompanies | Find companies using the full firmographic filters | companies |
| FindPartnerHiringCompanies | Find distinct companies hiring for matching jobs | companies |
| FindPartnerCompaniesByPeople | Find distinct companies employing a buyer persona | companies |
| FindPartnerJobs | Find individual job postings across companies | jobs |
| ListPartnerCompanyJobs | Find job postings at one known company | jobs |
| ReadPartnerPerson | Enrich a known LinkedIn person with career, education and skills | enrichment |
| FindPartnerPersonByEmail | Identify a person from a known work email | enrichment |
| FindPartnerPersonByPhone | Identify a person from a known US phone | enrichment |
| ReadPartnerCompany | Enrich a LinkedIn company with its full company profile | enrichment |
| GetPartnerCompanyLinkedIn | Resolve a website domain to a LinkedIn company page | enrichment |
| GetPartnerCompanyDomain | Resolve a LinkedIn company page to its email domain | enrichment |
| GetPartnerEmployeeCountries | Analyze one company's employee distribution by country | enrichment |
| GetPartnerEmployeeDepartments | Analyze one company's employee distribution by department | enrichment |
| GetPartnerWorkEmail | Find one LinkedIn person's work email, retaining the complete answer | work_emails |
| GetPartnerPhone | Find one LinkedIn person's US phone, retaining the complete answer | phones |
| GetPartnerStatus | Check service validity and this user's available data share | Free |
| atlas_data_time | Get the current time for a timezone (`region`) | Free |
| atlas_data_updates | Read recent supplier API changes (`days`, `limit`) | Free |

For example, “VP Sales, otherwise Head of Sales” calls for waterfall's ordered `cascade`;
“identify this inbound email” calls for person_by_email; a file of website domains can use
company_linkedin before company enrichment or waterfall. Ask for genuinely missing targeting
decisions; retrieve available context first. Load cold-outreach for writing requested cold
messages and campaign for coordinating execution; data lookup results alone never send mail.

## Pay and bound the work

Before any paid operation, propose ProposeSalesQuote with the table's step and the required maximum.
The engine prices it; never estimate or invent a price. Wait for the user's Pay and start click.
Every tool checks the accepted quote for this task family. A quote for finding people does not
cover profile enrichment or jobs. The enrichment line counts lookup attempts, including free
misses; search lines count found results. Quote each required step once, allowing for the work
needed, rather than assuming one lookup also pays for another.

For a send campaign include the free research_and_writing line with its intended recipient
count. Job and general enrichment quantities count records, never additional recipients.

Only confirmed supplier records are charged; misses are free. An uncertain answer is not a
customer charge, but can reserve supplier allowance. Respect the actual tool outcome. Paid
room, exclusions, Stop and the Profile's monthly/rate share are enforced in code. Free status,
time and updates require no paid quote. Status describes this user's share, not the shared
supplier account or another user's balance.

## Pages, evidence and reuse

Each data partner supplier operation reads **one page or one lookup**. Supply max_results
within its described range; the engine may reduce it to paid room. Follow returned cursor
values until null only when more results are needed and still covered. An empty or partial
page with a cursor is not the end. Employee finder uses page/total_pages; waterfall has no
pagination, so do not repeat the same cascade to manufacture another page.

Each answer returns result_id. Small answers appear in data; larger ones provide a preview.
Read the complete retained JSON using ReadPartnerResult with result_id, start and limit,
following next_start until null. These reads cost nothing and make no supplier call. Reuse
results already obtained for this task before requesting enrichment again. Raw people and
company answers also return native prospect_list_id/company_list_id when usable records exist;
campaign tools can use those lists. Use FindProspectEmails to fill the retained people's emails:
GetPartnerWorkEmail retains an individual answer but does not update an existing prospect row.

Keep found contact data distinct from deliverability verification and sending authority.
Exclusions remain authoritative even when an older retained answer contains that person.
Asked which companies supply this data, Atlas says it uses data partners listed on Esoteria's
website. Keep implementation details out of ordinary service quotes and results.
