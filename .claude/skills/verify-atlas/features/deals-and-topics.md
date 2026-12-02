# Deals and topics

A deal with a story has a page of its own (`deals/<slug>.md`), and so does work several people share, such as a fundraise, a hiring round or a security review (`topics/<slug>.md`; `docs/adr/2026-11-26-deals-and-topics-get-rolodex-pages.md`). The Rolodex lists each kind under its own tab, beside Companies, and each opens as a page laid out as a person's is. A deal's stage, amount and close stay on its company page's entry, and the deal's page reads them from there.

## Sub-features

- `deals-list` tab `Deals <n>` in tablist `Companies, deals and topics`: each row a button named by the deal's name, its company, its stage and its amount (`Acme pilot Acme · Negotiating · $40,000`). Deals are on no other tab.
- `topics-list` tab `Topics <n>`: each row a button named by the topic's name and who is in it (`SOC 2 reviews Sam Cole and Marcus Lee`; past three, two names and `and N more`).
- `deal-page` heading `<deal>`, under it the company as a button, then `Deal`; region `On this page` folded to `<stage> · <amount> · closes <day> · N people · Tied to N pages`, opening to region `Deal`: `Company` (a button), `Stage` (with the CRM's word when it differs), `Amount`, `Closes`, `People` (each a button with role and first address), `Page updated`; region `Tied to` leaves out its company and people. The sections are region `The deal`, starting `About the deal`.
- `topic-page` heading `<topic>`, then `Topic`; region `On this page` folded to `N people · N companies · Tied to N pages`, opening to region `Topic`: `People`, `Companies` (buttons), `Page updated`. The sections are region `The topic`, starting `About the topic`.
- `deal-topic-links` a `[[deals/…]]` or `[[topics/…]]` link on a page, a link to `deals/….md` or `topics/….md` in a chat's answer, a deal's name in a company's Deals, and Tied to open that page in place.
- `deal-topic-search` ⌘K finds them by name, each row saying `Deal` or `Topic`.

## How to get to it (user POV)

- Rolodex › `Deals` or `Topics` › a row; a company's page › On this page › Deals › the deal's name; a link on another page; ⌘K with its name.

## Driving it with atlas-verify

Preconditions:

- `$V seed` (it prints `rolodex: 5 people, 4 companies, 1 deal page, 1 topic page`): the Acme pilot's deal page (`deals/acme-pilot.md`, Priya on it, its story linking `[[topics/soc-2-reviews]]`; Acme's entry has `page: deals/acme-pilot`) and the SOC 2 reviews topic page (`topics/soc-2-reviews.md`, Sam Cole and Marcus Lee, Acme and Globex, its story linking `[[deals/acme-pilot]]`), written through the engine's page writer.

- **Lists.** [Rolodex](./rolodex.md) › `$V click tab "Deals 1"`: button `Acme pilot Acme · Negotiating · $40,000`; `$V click tab "Topics 1"`: button `SOC 2 reviews Sam Cole and Marcus Lee`. `$V rpc rolodex.pages '{"tab":"deals"}'` lists only `Acme pilot` (`shown_on` `["deals"]`, `people` Priya Shah); `'{"tab":"topics"}'` only `SOC 2 reviews`.
- **A deal's page from its row.** `$V click tab "Deals 1"`, `$V click button "Acme pilot"`: title `Acme pilot · Rolodex · Atlas`, button `Acme` and `Deal` under the heading; `$V click button "On this page"`: region `Deal` reads `Company Acme`, `Stage Negotiating (your CRM: Proposal)`, `Amount $40,000`, `People Priya Shah · VP Operations · priya@acme.com`, `Page updated Today`; Tied to holds `SOC 2 reviews`. The seed's deal has no close date, so no `Closes`. `$V rpc rolodex.page '{"path":"deals/acme-pilot.md"}'` has `entry.deal.stage` `negotiating`, amount `40000`, and sections `About the deal`, `Uncertainties`.
- **From Acme's Deals.** `$V click button Acme --exact --nth 0` (the head's), `$V click button "On this page"`, `$V click button "Acme pilot" --exact --in region:Deals`: the deal's page ([Company](./company.md)).
- **A topic's page from a link.** On the deal's page, `$V click link "SOC 2 reviews" --exact`: title `SOC 2 reviews · Rolodex · Atlas`, `Topic` under the heading; On this page reads `2 people · 2 companies · Tied to 1 page`, opening to region `Topic`: People `Marcus Lee · Head of Procurement · marcus@globex.com` and `Sam Cole · IT lead · sam@acme.com`, Companies `Acme, Globex`.
- **A `[[deals/…]]` link.** On the topic's page, `$V click link "Acme pilot" --exact` (its `[[deals/acme-pilot]]`): `Acme pilot · Rolodex · Atlas`.
- **⌘K.** `$V press Meta+k`, `$V fill combobox Search "SOC 2"`: option `SOC 2 reviews Topic`.
- **Proof.** `$V screenshot rolodex/deals`, `rolodex/topics`, `deal/page`, `topic/page`, `company/acme-deals`.

Driven 2026-11-26, run `2026-11-26-19-42-05-35` (Linux container, scripted productivity fixture, `$V seed`): every step above; evidence `rolodex/tabs`, `rolodex/deals`, `rolodex/topics`, `deal/page`, `deal/opened-from-acme`, `topic/page`, `deal/from-topic-link`, `company/acme-deals`, `palette/topic`. Before pictures on main: run `2026-11-26-18-55-07-35` (`rolodex/tabs`, `company/acme-deals`).

## Gotchas

- A deal's page never holds its stage or amount in its top block: the writer refuses them there. Change them on the company's entry (`update_deal`), and the deal's page and row follow.
- A topic page whose people have no pages yet lists them by their path's words in the row and Tied to, and leaves them out of `People`.
- A deal page whose entry is gone from its company page shows no stage, amount or close; its row then says only its company.
- A chat's answer linking `deals/….md` needs the live model (the scripted fixture's chats link no deal). Driven 2026-11-26, run `2026-11-26-23-18-58-1978196`, on a kept profile (`up --keep`) whose `rolodex/` is a copy of the Rolodex score's arjun-studio after a live first fill: asked where the Kestrel deal stands, then "Where can I see all of that?"; the answer links `Kestrel brand refresh`, which opens its deal page.
- Not driven: a close date (the seed's deals have none); Fix on a deal's or topic's page (*model*).
