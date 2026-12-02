# Money

The user's finance apps, a card purchase, and financial research on a prepared card. Moved from `atlas/tools/AGENTS.md`.

- `finance.py`: the user's money apps (`.scratch/finance-connections/spec.md`): reads in chat,
  Compose, proactive and child runs; changes, on Finance cards, in chat and routines (proactive).
  No work of the hourly round's reaches them: the round isn't offered these tools, and the action
  decision refuses any tool declaring `Account("finance")`, and `OpenUrl` on a money app's site,
  in the round's work and the work it started that the user hasn't made theirs, the research on
  what its cards are worth included (`unasked_money.py`, `store/round_started.py`,
  `docs/adr/2026-11-18-the-round-never-reads-money-apps.md`). `ListFinanceActions {app?, query?}` lists the catalogue
  actions of each finance app the user connected and didn't switch off (`apps`, each with its
  accounts; `actions`, each with its `arguments` schema; changes only where the run has
  `ProposeFinanceChange`), narrowed by the user's words. `RunFinanceRead {app, account?, action,
  arguments}` refuses an app switched off or not connected, an action off the catalogue, a
  change, and arguments that don't fit the schema, all before a request; then reads every
  account there (or the one named: by address, name, or the organisation or company it is in),
  each under `accounts` with its name (`priya@acme.com (Brex)`; one in an organisation or company,
  QuickBooks' or Xero's, names it too: `maya@acme.com (Xero, Acme Ltd)`, and its Finance card's
  account is `maya@acme.com (Acme Ltd)`, so a user's two organisations are told apart) and its answer through `saved.answered` (30,000 characters shared by the accounts, a
  longer one cut and saved whole). An account that fails is named under `problems` while the
  others answer; every one failing is an error naming each. `ProposeFinanceChange {app, account?,
  action, arguments}` refuses the same, a read, and an app with several accounts none of which is
  named (first of all, any change Atlas never makes: an action off the catalogue that moves money,
  `finance_catalogue.moves_money`, "Atlas never moves money between bank accounts, whatever the
  ask: do it in Mercury."; any change in an app whose catalogue holds none, "Atlas never changes
  anything in Mercury: do it in Mercury."), then proposes a `finance.write` card (`approvals.finance_cards.proposing`: the action's
  guard read now, so the card shows the record as it stands; nothing found, or a read that fails,
  makes no card) and returns at once with `approval_id` and a message that it waits for the user's
  Approve and nothing has changed. Every finance change waits for the user
  (`docs/adr/2026-10-12-every-finance-change-waits-for-a-finance-card.md`):
  a task's or a routine's request never carries it out. A change that moves money or what a
  customer pays (a refund, a subscription cancelled or moved to another price:
  `spend_approval.MOVES_MONEY`) is approved only with the user's press plus their passkey, its
  charge the app, the refund's amount ("Not known" without one) and "Your <app> account". On Approve `finance_cards.execute`
  reads the record again (`Finance.current`): an app switched off since, a read that fails, a
  record gone (an empty answer) or a `holds` field changed since fails the card saying why, with
  nothing changed; otherwise `Finance.change` runs once, never through the model: the app
  refusing fails it in its words, a cut-off or 5xx (`errors.may_have_done`) ends it `unknown`
  ("check it in Brex before asking again"; after a restart, `finance_cards.UNKNOWN_FINANCE`).
  The card's payload is `provider`, `app`, `action`, `arguments`, `summary`, `lines`, `money`,
  `warnings` and `held`; nothing on it is editable.

- `finance_buy.py`: `RequestCardPurchase {item, amount, currency?, merchant, merchant_url,
  merchant_country?, line_items?, pay_with?, pay_button, account?}`, chat only and only with a
  cloud computer, buys with the user's Ramp Agent Card or a card in their Link wallet once the
  model filled a checkout there up to the payment step. Pay with lists every card the user could
  pay with, the Ramp Agent Card first when Ramp is connected (one for each fund it pays from,
  Ramp's `agent_card_funds` read, "Ramp Agent Card (Software)"), then Link's cards (the default
  first, "Visa ending 4242"); `pay_with` names one ("Ramp" or a fund's name; a Link card's last
  four digits, nickname, "Visa 4242", id, or "Link"), else the first pays. It refuses neither app
  switched on and connected, arguments that don't fit, nothing to pay with or no card `pay_with`
  names, and a purchase over the card's limits before anyone is asked: a Ramp fund's per-purchase
  limit or what's left on it (`ramp_purchases.over_limit`, in Ramp's terms), a Link limit (per
  purchase, what's left today or over 30 days, `purchases.over_limit`, in Link's terms); records
  the checkout (the page, the pay button's number and the cloud computer's evidence digest of it,
  read by `action_evidence`, never given by the model; the task whose browser holds it). With
  Link it makes Link's spend request at once (`connections.link_spend.create`: amount in minor
  units, merchant, a context of at least 100 characters, the lines, the Link card,
  `credential_type: card`, `idempotency_key` the new card's id, `test` from config.yaml's
  `finance.link.test`), proposes the purchase card (`finance.buy`, `approvals.purchases`, its id
  made first, `provider` "link") and makes the `link.purchases` job due; it tells the model the
  purchase waits for the user's Allow in Link and the Link card's brand and last four digits only.
  With Ramp, which asks nobody, it proposes the card (`provider` "ramp") waiting for the user's
  Approve. Either way the model hears the other cards it could pay with, and not to press pay
  itself. The Link job (`approvals.link_purchases.follow`, run by the engine every look while a
  Link purchase waits; it never touches a Ramp one) asks Link each card's status: still waiting,
  the card's status line follows; denied, expired (30 minutes; Atlas cancels at Link a minute
  after), cancelled or failed in Link, the card fails saying nothing was charged; allowed, the
  card is claimed (pending to sending) and the one-time card fetched into memory. A Ramp card's
  Approve claims it the same way and Ramp's integration fetches the Agent Card
  (`integrations.ramp.agent_card`, `ramp_get_agent_card_creds` with the fund, amount, merchant,
  its site and country and a rationale; never a finance tool's) into memory
  (`approvals.ramp_purchases.execute`): Ramp refusing (a merchant or limit the fund doesn't
  allow) fails the card in Ramp's words, nothing charged. Then `approvals.checkouts.pay` calls
  `CloudComputer.fill_and_pay` with the recorded pay button and evidence, once: confirmed is sent
  with the site's words, the confirmation page's words, address and picture and the paying card's
  last four digits (its receipt's, `purchases.receipt`); declined fails in the site's
  words; take_over (or a cloud computer refusing before typing) fails asking the user to take over
  (with Link, saying until when Link's one-time card works); unknown, no answer, or a card left
  sending by a restart or a cut-off run ends unknown ("check your Link activity" or "your Ramp
  transactions", "and the site before trying again"), never paid again. Dismissing a Link card
  (its Cancel) cancels the spend request at Link; dismissing a Ramp card buys nothing. No card
  number or security code is in any tool output, card payload or outcome, row, log line or wire
  message.

## Prepared-card financial research

The `financial` toolset offers permitted concrete reads/discovery and checked `SubmitFinancialFindings`
and `SearchFinancialFindings`, and `Read` and `SearchFiles` over its own `saved/` alone: the rest of
a source its first message cut (`store.financial_brief`) or of a long result. Registry dispatch enforces this set after bridge resolution and rejects
mutable capabilities. `research_authority.financial_read_context` fences current card/author
scope and supplies the engine-owned read effect for normal scope checking. Successful reads
retain bounded redacted passages and actual account/resource references, then recheck authority
after awaiting. Public search snippets can ground estimates but do not prove realization.

`SubmitFinancialFindings` accepts the typed domain assessment only for an active financial request. The
store validates retained quotations, numeric drivers, current authored/source/profile/benefit
revisions, identity and finite allocation before one atomic commit; it never executes the card.
`SearchFinancialFindings` returns canonical findings plus immutable financial stages/adjustments and
refreshes the exact benefit versions read. It supplies matching context, not financial proof of
new achievement. The financial LinkedIn target discovery exception is confined to this surface;
ordinary routines/jobs keep their accepted-target restriction (financial prompt ADR).
