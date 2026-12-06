# Prospect lists

Prospect lists and the research Clay runs on them. Moved from `atlas/tools/AGENTS.md`.

- `prospects.py`: prospect lists (Glossary: Prospect list; `atlas.store.prospects`). A list is
  the unit every later step takes, by its id (`pl_…`) or name, so hundreds of people never pass
  through the model: each tool answers a count, a page of rows (`row` from 1, the person's known
  fields, `kept: false` when dropped) and the list's id and name. `FindApolloProspects` turns the
  model's filters (titles, similar titles, seniorities, people's and companies' places, a
  company size range, its open end sent as 1 or 1,000,000 since Apollo reads a range only
  with both ends, company domains, keywords) into Apollo's people search
  (`connections.apollo_people`: `mixed_people/api_search` through `Reach.apollo()`, free, no
  emails; each person only their first name, their last name hidden but for three letters,
  `Anna We***r`, their title and company's name, Apollo's `has_*` flags never taken for values:
  place, LinkedIn and web address come from getting their emails), asks 100 a page until it has `count` or `prospects.max_per_list` (1,000) people or
  Apollo has no more, and makes a list (a name already taken gets a number); nobody found makes
  none. `ReadProspectList` reads a list `prospects.page` (25) rows a page, kept by default, or
  dropped, or all, with or without an email, only those that fit (`answer_is`, as
  `EditProspectList` matches it); without a list it names the user's lists, newest
  first. `prospects_enrich.py`: `FindApolloEmails` gets work emails from Apollo for a list's kept
  rows no app was asked about yet (`store.prospects.rows_without_email`), the first `count` of
  them: it spends credits, so it proposes a `credits.spend` card (Apollo, "Get work emails", the
  list, how many and the most there are, `credits_each` 1, the estimate, and the lead credits
  left from Apollo's credit usage, null when Apollo won't say), after dropping from the list
  anyone the user left out since it was made (`left_out`, said in its answer), and returns at once. With no
  credits left it answers so in words and proposes nothing. Phones are never asked for: Apollo
  sends them later, to a web address Atlas doesn't have, which the answer says when the user
  asked. `EditProspectList` drops, keeps or keeps only rows chosen by number, name (a hidden one,
  `Anna We***r`, by any name it could be) or rule (words
  in the title, company or place; has an email; `answer_is`, research answers such as yes,
  matching the whole answer or its first word, ignoring case), at once and with no card: it
  changes only Atlas's own record. A row read shows its `research` (question, answer, why,
  source) once it has one. Someone the user left out (`store.left_out`: the same email, or the same
  name, an Apollo-hidden one like `Anna W***r` included, at the same company or their email's
  domain, which people search never gives: someone left out by email alone is caught once
  their email is known) is never put on a list nor kept, and the answer says how many.

- `prospects_research.py`: `RunClayResearch` (chat only) takes a list, the user's `question`,
  optionally `rows` (by number) and `count` (companies), and `account`. It covers the list's kept
  rows without an answer to that question (`store.prospects.rows_to_research`; the same question
  in other case counts as answered), put together by company (`connections.clay_research.companies`:
  by web address, else name; a row naming neither can't be researched and the answer says how
  many), each company once. It proposes a `credits.spend` card (Clay, "Research each company:
  “question”", `unit` companies, `count` of at most `most` companies, `credits_each` from the
  connection's `credits_per_company` setting, the estimate, the balance from Clay's free
  `GET /credits/balance`, and its `actions` left when Clay counts them; a balance Clay refused
  (403) is `balance_problem`, "Clay didn't share your balance.", on the card) on the connection's
  workspace (`account=` its name), with the connection's `function_id` frozen into the payload
  (Approve runs that function even if the setting changes meanwhile) and how many rows of people
  the user left out were dropped from the list first, and returns at once; with no credits left it
  says so and proposes nothing. `cost_cards.warnings` refuses approving an estimate over the balance or
  more companies than actions left. Approve runs `approvals.clay_research` without the model: the
  first `count` companies not yet answered, in runs of up to 100 (`connections.clay_research`:
  `POST /routines/function:t_…/run`, items `{id, inputs: {company_name, company_domain,
  question}}`), recorded in `store.research_runs` before each start (`starting`) and with Clay's
  run id once given (`running`), after dropping anyone left out since (said in the outcome).
  Each run is started once: a start whose answer was lost, or that Clay failed on its side (a
  5xx), or a restart during it, is `unknown`, a start Clay refuses `refused` in its words (a 404 as
  `clay.FUNCTION_NOT_FOUND`), and no later run is started after either (`not_run`). Then every
  Clay's `poll_every` (`Providers.wait`, so the test clock moves and nothing sleeps; longer when
  Clay's Retry-After asks more than Reach waits itself) each running run's results are read
  (`GET /routines/run/{id}/results?limit=100`, every page): `complete` writes each company's
  `answer`, `why` and `source` on all its rows, a `failed` company stays unanswered with Clay's
  message in the outcome; a status Atlas doesn't know, a refusal reading it, or a run past
  Clay's `give_up_after` (from its start, across restarts) is `unknown`. Busy or failing reads are
  tried at the next check. The outcome counts companies answered, failed (Clay's first message),
  not run and not known, with "about" the balance's drop (before the first run, after the last)
  and the balance after; any unknown run ends the card `unknown` ("Check the function's runs in
  Clay before asking again."), a refused one `failed`, else `sent`. A research the engine was
  doing when it stopped stays `sending` at the next start and is carried on
  (`approvals.carried_on`, `approvals.carry_on`): runs it was starting become unknown, runs with
  an id are checked again, none is started again; a card whose Clay connection was removed meanwhile
  ends `unknown`.
