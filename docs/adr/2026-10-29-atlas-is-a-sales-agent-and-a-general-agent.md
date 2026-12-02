# Atlas is a sales agent and also a general agent

Atlas was scoped as a sales agent, and the 2026-10-28 skills comparison skipped the errands a user
has outside selling: groceries, food delivery, rides, second-hand marketplaces, home and job search,
returns and subscriptions. On 2026-10-29 the developer reversed that: Atlas is the user's general
agent as well as their sales agent, so its built-in skills include those errands and the website
guides they need (Target, Instacart, Airbnb and the rest), taken from Grok Bot and Muse. What the
errands spend still follows `docs/adr/2026-10-15-requests-authorize-ordinary-work.md`: purchases,
payments and subscriptions keep their review card, so the wider scope adds no new authority.
