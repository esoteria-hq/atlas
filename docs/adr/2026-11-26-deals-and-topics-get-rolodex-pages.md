# Deals and topics get Rolodex pages

Status: accepted (2026-11-26).

A deal in the Rolodex was a one-line entry in its company page's `deals`. Who asked for what,
what was offered on what terms, why it slipped and who signs off ended up spread over the
people's pages, or nowhere. Work that spans several people (a fundraise, a hiring round, a
launch) had no page at all. Two new kinds of page now hold them, in two new folders of every
user's Rolodex:

- A **Deal page** (`deals/<slug>.md`, `kind: deal`) for a deal with a story: more than its stage
  and amount, such as an offer and its terms, a change, or who decides. A small deal stays a line
  on its company page. Its top block names its company (`company`) and the name of its entry
  there (`deal`), and its people (`people`). The entry links back with `page: deals/<slug>`.
- A **Topic page** (`topics/<slug>.md`, `kind: topic`) for work that involves two or more people
  with pages and shows up in more than one email or meeting. Its top block lists its `people` and
  `companies`. A chat makes one whenever the user asks, whatever that rule says. A deal is never
  a topic: a live reading wrote Fernleaf's website rebuild as both, line for line, so the rules
  keep a deal's story on its deal page and a topic for work beyond any one deal.

The hard-to-reverse part is where a deal's figures live. The company page's entry stays the one
home of its stage, amount, currency, close date and next step: CRM sync reads and writes it
(`docs/adr/2026-11-09-a-write-up-updates-the-deal-in-the-crm.md`), Worth reads it, and so does
every card's worth on its deal. A deal page states them only in words taken from the entry, never
as fields. The writer refuses `stage`, `amount`, `close` and the entry's other fields in a deal
page's top block, so the two can't disagree. The API reads the figures from the entry when it
serves a deal page. A new deal page, or one that names another entry than it did, is refused
unless its company page, as the same change leaves it, holds a deal of that name whose `page`
links it.

## Considered options

- **Move the deal to its page** (stage and amount on the deal page, the company keeping a link).
  That means rewriting CRM sync, Worth, card worth and every reader of `rolodex_people.deals`,
  and moving every existing entry. Rejected: the entry works, and only the story was missing.
- **Copy the figures onto the deal page.** The two would disagree after the first CRM change.
  Rejected.
- **Use group pages for topics.** A group is people who act together (a team, a buying
  committee); a topic is a piece of work, with what was decided and what is open. Kept apart.

## Consequences

- Existing folders get no new folders or index.md headings ahead of time: the writer makes
  `deals/` and `topics/` on their first page, and RULES.md says to add `## Deals` and `## Topics`
  to index.md when it has none.
- `topic` was already a kind of forgotten mark: the "don't relearn" marker. A forgotten topic
  page leaves a `topic_page` mark, and a forgotten deal page a `deal` mark, each keeping its page
  from coming back by name the way a group's mark does
  (`atlas/store/rolodex_forgotten.py`; migration
  `202611261900_forgotten_marks_take_deal_and_topic_pages.sql`). The stored `topic` keeps its
  meaning.
- A forget that takes a deal page's company, or its entry's name, takes the deal page whole, as
  it takes a group left with no member.
- The app shows both kinds (`SHOWN_KINDS`); groups stay hidden.
