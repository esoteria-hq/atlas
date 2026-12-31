# Company

A company's page is the People page Atlas keeps on it, laid out like a person's page: the name (with its website inline when set) alongside `Page history`, Atlas's line only when it has something to say, no tabs: `region "Timeline with <company>"`, with `region "Now"` on it when something waits, then what Atlas knows as leaves on a lane (its sections, a leaf a deal, warm paths, `People` and `Also on this page`), and the page's box, where the user asks about the company or tells Atlas what to fix.

## Sub-features

- `company-open` opens from People's `Companies` tab, a person's head company button or body link, or a deal or topic page's head or `Also on this page`; the title is `<company> · People · Atlas`.
- `company-create` People › `Add someone` › dialog `Add to People` › radio `Company` (pre-selected when opened from the `Companies` tab), fields `Name`, `Domain`, `Website`, `Industry`, `Relationship`, `Notes`, and button `Add company` (RPC `rolodex.create`).
- `company-head` heading `<company>`, an inline clickable website button (e.g. `www.acme.com`, stripped of scheme and trailing slash, shown when `website` is set), and header button `Page history` (no `Fix`, `Merge`, relationship line, or `Remind me` key). Atlas's line shows only for a page that couldn't be read.
- `company-page` with no tabs: the timeline, then a lane of leaves, `At a glance` first and the page's other sections, or `Atlas hasn't written this page yet.`
- `company-facts` on that lane: `Warm paths to <company>` when there are any, `People`, and `Also on this page`. The website, and the email domains it doesn't say (`@<domain>`), are in the head.
- `company-deals` a leaf for each open deal: its amount, its name (a button opening its deal page when it has one, [Deals and topics](./deals-and-topics.md)), `<stage> (your CRM: <crm stage>)`, `Closes <day>` when it has one, and `With` its people as buttons. Each amount stays in its own currency; nothing is summed.
- `company-tied` `Also on this page`: the pages tied to it other than its people, warm paths, and its deals' own pages, each a button. Group pages are left out.
- `company-fix` *(model)* textbox `Ask about <company>, or fix this page`; a routine asked for in it is saved with no card.
- `company-merge` UI removed (only backend `rolodex.merge` RPC remains; no `Merge` button renders).
- `company-history` `dialog "Page history"` with `Undo: <why>` on each change.
- `company-missing` a company with no page: `Not in People` with `Back to People` (see [Person](./person.md)).

## How to get to it (user POV)

- People › tab `Companies` › its row (or `Add someone` › `Add to People` › radio `Company` to create one manually); a person's page › the company button in the head or a link in the page body; a deal or topic page › the company.
- ⌘K has no company rows (with `$V seed`, typing `Acme` finds `Priya Shah`, `Sam Cole`, `Acme pilot` under `Deals`, and `SOC 2 reviews` under `Topics`).

## Driving it with atlas-verify

Preconditions:

- `$V seed`, which works again since this pass (Acme has the Acme pilot at $40,000 with Priya and the Acme EU rollout at €8,000 with Sam). *model*: the configured model's key at `up` for Fix.

- **Open.** From [Person](./person.md) on Priya (or People › `Companies` › `$V click button Acme --exact`): `$V title` reads `Acme · People · Atlas`; heading `Acme` with button `Page history`, and no Atlas line under it. Driven 2026-12-24, run `2026-12-24-17-04-23-35` (Linux container, scripted productivity fixture, `$V seed`).
- **Facts.** The head has `@acme.com`; the lane has `People` with buttons `Priya Shah` and `Sam Cole`, each with role and address. For a website, run [seed-company-reach.py](../seed-company-reach.py) after `$V seed` (`verify exec uv run python …`, then `$V reload`): Acme shows a clickable `www.acme.com` in the head.
- **Deals.** A leaf `Acme pilot`: `$40,000`, `Negotiating (your CRM: Proposal)`, `With` button `Priya Shah`; and `Acme EU rollout`: `€8,000`, `Contacted (your CRM: Qualified)`, `With` button `Sam Cole`. `$V click button "Acme pilot" --exact` opens `Acme pilot · People · Atlas`, its deal page.
- **Also on this page.** Holds button `SOC 2 reviews` on Acme. The page's box, reached for, is textbox `Ask about Acme, or fix this page`.
- **Add company.** On People, `$V click button "Add someone" --exact` opens dialog `Add to People`; select `radio "Company"` (pre-selected from `tab "Companies"`), fill `Name` (plus optional `Domain`, `Website`, `Industry`, `Relationship`, `Notes`), and press `button "Add company"` (calls `rolodex.create` and opens the new page).
- **History.** `$V click button "Page history" --exact`: `dialog "Page history"`, list `Changes` with `read seed-contacts.csv Atlas, today <time>` and button `Undo: read seed-contacts.csv`; `$V press Escape` closes it.
- **The engine's read.** `$V rpc rolodex.page '{"path":"companies/acme.md"}'` returns Acme's page with its two deals.
- **Fix** *(model)*. `$V fill textbox "Ask about Acme, or fix this page" "<words>"`, `$V press Enter`: Atlas changes the page or answers on it.
- **Proof.** `$V snapshot company/acme`, `$V screenshot company/acme`, `$V snapshot company/history`.

## Gotchas

- Runs dated before 2026-12-25 drove a page with tabs and a rail beside them. It has neither now.
- Deals live on the company's page, not on a person's: a person's deal is reached through their company.
- A deal shows no Grow or Save mark here; its worth is on the card it backs ([Approvals](./approvals.md)).
- A person whose company has no page opens `Not in People` from its button; the button reads the company's name from its path (`Initech`), as [Person](./person.md)'s Missing step drives.
- A group page tied to the company (`groups/*.md`) never shows in `Also on this page`: the app hides group pages.
- Company pages cannot carry `owes` in their top block, so `Do it` never appears on them.
- `$V seed` writes 11 pages (5 people, 4 companies, 1 deal page, 1 topic page) via `seed-rolodex.py` directly, saves `seed-contacts.csv`, and immediately logs it as read in `log.md`, so no CSV reading runs even when a model key is present.
- Not driven yet: `Add company` in a live verify run; Undo in Page history (it puts back all 11 seeded pages); a close date on a deal (the seed's deals have none); `Try again` on a page that can't be reached.
