# Company

A company's page is the Rolodex page Atlas keeps on it, laid out as a person's page is: the name with History, Atlas's line only when it has something to say, the facts folded into one bar above the page (On this page), the page Atlas wrote at the page's whole width (`The company`), its deals with each one's stage, the CRM's word for it, the amount in its own currency and who is on it, the people tied to it, and the foot box where the user asks about the company or tells Atlas what to fix.

## Sub-features

- `company-open` opens from the Rolodex's Companies tab, a person's company button or Tied to; the title is `<company> · Rolodex · Atlas`.
- `company-head` heading `<company>` with `History` (no `Fix` key, no Atlas line while it has nothing to say). When the user owes something the line is `Next: …` with `Do it`, which says `Atlas is on it. A message it drafts waits in Needs you unless one of your rules lets it go.`
- `company-facts` region `On this page`, folded at first to one line (`1 deal · Tied to 1 person`); pressed, region `Contact` (`Website` and `Email at` when the page holds them, `People`: each of the company's people as a button with role and first address, and `Page updated`), its deals and Tied to (the pages tied to it other than its people).
- `company-deals` region `Deals` (`Deal` for one): each deal's name (a button opening its deal page when it has one, [Deals and topics](./deals-and-topics.md)), then `<stage> (your CRM: <crm stage>) · <amount>` (and `closes <day>` when it has one), and `With` its people as buttons. Each amount stays in its own currency; nothing is summed.
- `company-tied` region `Tied to`: the pages tied to it other than its people and its deals' own pages, each a button. Group pages are left out.
- `company-fix` *(model)* textbox `Ask about <company>, or fix this page`; a routine asked for in it is saved with no card.
- `company-history` dialog `History` with `Undo: <why>` on each change.
- `company-missing` a company with no page: `Not in your Rolodex` with `Back to Rolodex` (see [Person](./person.md)).

## How to get to it (user POV)

- Rolodex › tab `Companies` › its row; a person's page › the company button in the head or in `Tied to`.
- ⌘K has no company rows (typing `Acme` finds Priya and Sam).

## Driving it with atlas-verify

Preconditions:

- `$V seed`, which works again since this pass (Acme has the Acme pilot at $40,000 with Priya and the Acme EU rollout at €8,000 with Sam). *model*: the configured model's key at `up` for Fix.

- **Open.** From [Person](./person.md) on Priya: `$V click button Acme --exact` (the head's company button); `$V title` reads `Acme · Rolodex · Atlas`; heading `Acme` and button `History`, with no line under it. Driven 2026-11-13, run `2026-11-13-09-42-05-20` (Linux container, scripted productivity fixture, `$V seed`), as are Facts, Deals, Tied to and History. The engine's read last driven 2026-10-25, run `2026-10-25-14-55-17-53952`.
- **Facts.** Region `The company` reads `Atlas hasn't written this page yet.` without the model (the seed writes only the name; with the model, its prose); button `On this page` pressed, region `Contact` reads `Page updated` `Today`. Driven 2026-11-26 on Contoso, run `2026-11-26-05-45-42-35`: `On this page contoso.com · 1 person at Contoso · 1 deal Show`, opening to Contact (`Email at contoso.com`, `People` button `Elena Ruiz` `· COO · elena@contoso.com`, `Page updated Today`) beside Deal; Elena is Contact's, so no Tied to. Pressing `Elena Ruiz` in Contact opens her page. For a website, run [seed-company-reach.py](../seed-company-reach.py) after `$V seed` (`verify exec uv run python …`, then `$V reload`): Acme's Contact reads `Website www.acme.com`, `Email at acme-eu.com` (acme.com is the website's, so not said again), and Priya and Sam with role and address.
- **Deals.** Region `Deals`: button `Acme pilot` then `Negotiating (your CRM: Proposal) · $40,000 With` button `Priya Shah`, and `Acme EU rollout Contacted (your CRM: Qualified) · €8,000 With` button `Sam Cole`. `$V click button "Acme pilot" --exact --in region:Deals` opens `Acme pilot · Rolodex · Atlas`, its deal page. Driven 2026-11-26, run `2026-11-26-19-42-05-35` (Linux container, scripted productivity fixture): `company/acme-deals`, `deal/opened-from-acme`. Tied to then holds `SOC 2 reviews` alone, the Acme pilot being Deals' own; a first pass named it twice, fixed before this run.
- **Tied to.** Region `Tied to`: buttons `Priya Shah`, `Sam Cole`; each opens that person's page (before ESO-523's seed; since, Acme's people are Contact's and its Tied to is `SOC 2 reviews`). Below, textbox `Ask about Acme, or fix this page` with the hint `Hold ⌥ Space and speak, or type and press Return`.
- **History.** `$V click button History --exact`: dialog `History`, list `Changes` with `read seed-contacts.csv Atlas, today <time>` and button `Undo: read seed-contacts.csv`; `$V click button Close --in dialog:History` closes it.
- **The engine's read.** `$V rpc rolodex.page '{"path":"companies/acme.md"}'` returns Acme's page with its two deals.
- **Fix** *(model)*. `$V fill textbox "Ask about Acme, or fix this page" "<words>"`, `$V press Enter`: Atlas changes the page or answers on it.
- **Proof.** `$V snapshot company/acme`, `$V screenshot company/acme`, `$V snapshot company/history`.

- **On this page.** Northwind's head reads `Prospect`; region `Contact` (inside `On this page`, opened) holds only `Page updated`, no `Who they are`. Driven 2026-11-16, run `2026-11-16-18-47-11-21481`.

## Gotchas

- Deals live on the company's page, not on a person's: a person's deal is reached through their company.
- A deal shows no Grow or Save mark here; its worth is on the card it backs ([Approvals](./approvals.md)).
- A single deal heads its region `Deal` (Globex, Contoso); Fabrikam has none, so no deal region.
- A person whose company has no page opens `Not in your Rolodex` from its button; the button reads the company's name from its path (`Initech`), as [Person](./person.md)'s Missing step drives.
- A group page tied to the company (`groups/*.md`) never shows in Tied to: the app hides group pages.
- With the model key, `$V seed`'s CSV reading rewrites the pages: an Uncertainties line, a `note` link that opens the `Source` drawer, a second History change (`write seed-contacts.csv deals and contacts onto their pages and the index`), and a `Things to say` group above the foot box. The History step's single `Undo` holds only without the key; a plain `up` loads it from `~/.atlas/keys.env`, so move that file aside for a run without it.
- Asked *(model)* on Acme's foot box, run `2026-11-03-07-37-52-81088`: `What's the total value of Acme's open deals?` is answered in about 5 s without adding dollars to euros; `The Acme EU rollout grew to 12,000 EUR after Sam's call today` changes the deal to `€12,000` and marks the words **You said**. Undo in History on such a change puts back every page that one ask changed, as one change (`.scratch/verification-2026-11-03/issues/06-multi-page-change-half-applied.md`, resolved; not driven by this recipe since).
- Not driven yet: `Do it` and its toast (needs something the user owes, from mail); Undo in History (it puts back all nine seeded pages); a close date on a deal (the seed's deals have none); `Try again` on a page that can't be reached (a run's reads don't fail).
