# Card financial research

The prepared-card financial engine: its requests, its runs on the `financial` surface, their first message, figures and money totals. Moved from `atlas/AGENTS.md`. A code path in it that doesn't start at the repo root (`store/vault.py`, `api/rounds.py`) is under `atlas/`.

The canonical prepared-card financial engine supersedes the legacy Worth sections for card
classification, eligible amounts, Home and routine financial totals. Atomic authored-card triggers enqueue `store.financial`
requests; empty shells, attention and financial annotations do not. `api.financial` runs the
ordinary durable Agent on the isolated `financial` surface/toolset. The research is the work of
the card it values: on a card of the hourly round's work it is the round's work too
(`round_started.research_admitted`), so its money reads (`RunFinanceRead`) are refused like the
round's (`docs/adr/2026-11-18-the-round-never-reads-money-apps.md`). Its first message gives the
card and its context (`store.financial_brief`, a capped slice): a context within
40,000 characters whole, as before; a longer one with the sources of the work behind it (the
work's last 12 results, its Open item's last 8 snapshots) sharing what is left, the newest of
each kind the most. A cut source shows its start, the lines of its cut middle that name money (a
figure with a currency sign, code or word), and its end, and is saved in the check's session, with
the sources it came from, for `Read` and `SearchFiles`, its path and the offset that reads on
given; the whole context stays the `context` evidence its quotes are checked against. A request
whose card is still
being prepared holds no research slot and starts on the first look after preparation ends, never
on a clock-timed recheck; an Atlas card counts as prepared only once it shows, so a card the user
never sees is never researched, and a finding never hides a card
(`docs/adr/2026-11-01-the-money-label-runs-only-on-shown-cards.md`). A requested action (a card
nobody decided) is set aside unresearched until Home shows it as a Result: only `trail.shown`
marks it shown (`financial.results_shown`, `requested_actions.shown_at`; reading `trail.list`
with `unseen_results` marks nothing) and the same queue researches it once. `SubmitFinancialFindings` proposes
checked findings; `SearchFinancialFindings` reads existing benefits. Reads retain evidence and source
dependencies. Account/resource/period identity, Decimal calculations, immutable assessments and
append-only realization allocations live under `store/financial*.py`. Operational completion
never supplies a financial realization by itself. A rate needs a supported finite period for
aggregate money. A card's check runs again only on a real change while the card is followed
(`store.financial_refresh`, the `financial_followed` view): its words or a user's direction, its
Open item's facts (`open_items._facts`; a check's own notes and retries are not), or a change in
an app the check read once it is admitted to a run (never one the Decision model or the
Coordinator let go, and never Atlas's own look at an Open item, its Next check or the Round's
Wake-up, which is admitted on the item's thread but changes nothing in the app). A memory change
re-checks no card (the memory revision hashes the files' text alone); a status card
(`execution_cards.status_card`) gets no check; a decided approval card, a dismissed or withdrawn
Atlas card and a blocked card are no longer followed
(`docs/adr/2026-11-04-money-checks-rerun-only-on-a-real-change.md`).
Work toward a possible sale (a reply, discovery questions, a proposal, a follow-up) takes the
category of the deal it moves forward, conditional on that deal: Grow for new business, an
expansion or an upsell, Save for keeping a customer (a renewal or retention; the glossary's Grow /
Save).
Nothing agreed, signed or paid yet leaves its goal active, never Answer (the research prompt's
settled cases, `harness.financial_prompt`; in live checks 1 in 10 read a possible pilot
as Answer, and a first wording that said only Grow read the Acme renewal nudge as Grow).
A work card with no words of its own (a Wake-up whose only card is a draft) gets no check, and its
`category` column holds only its default until Atlas chooses one with a reason
(`execution_cards.Card.chosen_category`): its view reads the tag of the drafts it prepared, the
first with money, else the first (`executions._tag`), and the Cards log gives a line no tag Atlas
didn't choose.
A payment (`store.payment_tags.pays`: a purchase, a credit spend, a Sales quote's Pay and start,
a website's Pay but not its Cancel, an app call read as spending) is never Grow: it is Save only
when paying avoids a loss the evidence states (a late fee, a paid service lapsing, an
early-payment discount), its amount that loss and never what the payment pays, else Answer. The
research prompt says so, `financial.submit` sends any other finding back to the model
(`payment_tags.refusal`), and the card's view holds every source of its tag to it, Atlas's own
category (Save only beside its estimate) and a finding kept before the rule among them
(`card_views._as_payment`); a payment takes no figure of the user's (`card_worth.say`). Its Save
counts in the month like any Save.
A deal counts once: a finding links to a benefit any `SearchFinancialFindings` call in its research
returned (`existing_outcome`, its `match_evidence` quoting that result and the card's own work;
where the resource is written is separate), and a finding with no figure of its own, or from an
ineligible card, keeps the figure another card's research found for that benefit
(`financial._shared_figure`). A card's view reads the benefit's money and its own reasoning, so a
receipt's line and How? explain that card's work, in the user's words: From names each source as
the user knows it (`store.financial_sources`: the card once, as theirs, whom it reaches and what it
is about, "Your email to Marcus Lee about Globex renewal", never its kind or each of its fields;
what Atlas was given with it; a research step by the app account it read, else by the
place its tool reads and the Rolodex page or note it opened, "Acme's page in your Rolodex") and what
it quoted as plain words (`financial_words.in_words`: a JSON member as its words, a page's path as
its name, Markdown as its plain text, and of a quote of several members only those that say
a sentence; no ids, field names, codes, times as records keep them, paths
or escaped quotes); a passage of fields (YAML, a CSV row, a JSON object) is never quoted but names
the thing it is about ("The Acme pilot deal in your Rolodex", `named_in`) or leaves its source's
name alone; an event record Atlas was handed (a meeting's write-up, a promise) names what it is,
with at most one plain sentence from it ("The Globex renewal call's write-up: Globex wants …",
`recorded`), an event of another kind reading "An update Atlas read"; and a source already named
with words is not named again bare. A finding whose How? words name an id, a field, a Rolodex path or
a word only the engine uses ("payload") goes back to the model to rewrite
(`financial_evidence._plain`); the rest of How? is the model's words said to the user ("the user's
business" reads "your business", as a memory is shown) with money as the app shows it ("4,000,000
cents" and "40,000 USD" read "$40,000", `financial_words.said_to_you`), as is every figure How?
prints (`financial_words.money_words`). The user's figure (`approval.value`, kept both in
`card_worth` and as `financial_corrections.say`'s override) wins: on a card research hasn't valued,
or valued as an Answer, it becomes the figure of the deal the card is on when another card of that
Rolodex deal (`card_worth`'s deal) has a researched benefit, the card joining it so the deal counts
once (`_deals_benefit`), else a benefit of the card's own at once; research that finds no money
leaves it, and research that links the card to a deal carries it there (`carry`; never off a
benefit other cards stay on), so every card on that deal shows it; the deal's Rolodex page takes it
as its amount too, as the user's word, its words with it (`card_worth.onto_the_deal`); undoing
that change (History's Undo or a run's) takes the figure back off every card carrying it
(`card_worth.off_the_cards`, through `api.rolodex_undone`, which also
drops the change from those `forget` undoes, `card_worth.undone_in_history`). Clearing it on the card
(`approval.value` with no amount, the user's "forget my figure", `card_worth.forget`, refused on a
card no longer waiting) clears that one card (the developer, 2026-12-08): the deal's page and money
then say the figure of the newest waiting card that still carries one the user gave for that deal
(`card_worth.users_figures`, decided cards never counting; written to the page only while the page
still says the forgotten figure, so the user's own edit stays, and that card's correction applied
again to the money they share), and once none does, every change those figures made on the page
(`card_deal_changes`, kept by deal, a corrected figure and one said again on another day each adding
one) is undone newest first, but one Undo refuses because the page changed after it some other way,
and the money takes the newest figure a decided card on the deal still says, or clears; a card leaving a benefit only the user's figure made, which another card still says,
leaves it to that card (`_clear`). Clearing puts a card the figure
joined to its deal's benefit back on the one its latest research gave it, or on none
(`_back_to_its_research`), so a card that read Answer reads Answer again. Other cards' kept `card_worth`
figures stay as they were proposed: a card whose research reads Answer never shows one. The month's answers (`month_worth.ANSWERED`) are the cards whose tag reads
Answer: a card on a benefit by that benefit's figure, one not yet valued by its kept figure; What
Atlas did's records carry the same flag, so the Answers door's count and list agree. A card that
changed only what the user keeps with Atlas (`card_recipients.keeps_with_atlas`: a Rolodex delete
or forget, a skill saved) answered nobody: it is no answer, its record carries no figure, and it
reads done for the user ("Deleted from your Rolodex: Sam Cole"), never sent. Once it went its
record is `done_for_you` and opens its receipt, headed Done for you, which names the other pages
it rewrote (`changed`: a delete's ties, "Also changed Acme, Priya Shah").
Legacy `worth.tally` and `card_worth` retain compatibility/history; their old business book and
largest-recipient-deal amount do not define canonical financial value.
