# First look, live

The user connects a mailbox that already holds a month of mail. First discovery reads it in
batches of four conversations and brings up to three findings to Home's `Updates` (or `Since you were last here` when returning with earlier items and nothing today; formerly `Today`, and `Today's output` until the redesign); the
Rolodex's first fill reads the people on it and gives each a page or a `not kept` heading. This
recipe runs both on the configured model's live judgment over the live-productivity fixture's
synthetic Google (`live-first-look-engine.py`), so report it as **live model; synthetic
providers**.

## Sub-features

- `first-look-findings`: findings land in Home's `Updates`, each publish call answered with a
  card or a refusal that names the batch's conversations and why; a citation near enough (a
  conversation of the month outside the batch, a quote across a hard line break) is put right
  and said back in `put_right`.
- `first-look-time`: minutes from the connection to the first finding (`discovery.status`:
  `first_card_at - started_at`), and that a batch whose run waits on a card holds up no other.
- `first-look-rolodex`: who the first fill is handed and how each is settled: people writing to
  the user, written to by them or in a meeting with them get a page or a heading; an
  invitation's other guests are never handed, nor a sender under Gmail's Updates tab the user
  never wrote to (PayPal), while one the user wrote to is (Arjun, through his CRM).

## The mailbox

Seeded before the connection (`mailbox()` in the engine): Priya Shah's pilot-pricing request
(hard-wrapped, nine days old, in a later batch), a colleague's note in the first batch pointing
at it, the user's own promise to Kestrel, Lumora's chase for trial access, a Brightwater request
later put in the bin, an invitation to six other guests, a PayPal receipt under Updates, Arjun
at Helix asking for the SOC 2 report through his CRM (under Updates; the user wrote to him
first), a newsletter, and twelve weekly check-ins with Priya. The calendar holds one meeting:
the Northwind pilot review with Priya and Rahul Mehta, her COO, who never writes.

## Driving it with atlas-verify

- `$V up --fixture live-first-look` (unset `TYPESAFE_API_KEY` first, as for live productivity),
  then `$V fixture connect`. The connect's wait may report `initial connection assessments not
  ready after 180s`: first discovery and the first fill are still at work, which is expected.
- Wait about five minutes, then read the profile (read-only) for the findings, every
  `PublishFirstDiscovery` call with its answer, the batches with their tasks' status, and
  `rolodex_to_read`'s outcomes and tries. `rpc discovery.status '{}'` gives the finding times;
  `screenshot first-look/home` shows Home's `Updates`.
- To compare with `main`, check out main's `atlas/` in this worktree before `up`, and restore
  it after `down`.
- A held model (`first-look-time`): export a wrong `DEEPSEEK_API_KEY` in the shell before `up`
  (the shell's key wins over the key file; it costs nothing). The first batch's run waits with
  `wait_reason` `model` and `model.health` names the problem; read `discovery_batches` and
  `discovery_accounts.checked` a couple of minutes later: one batch, unsettled, nothing checked.

## Gotchas

- In a cloud container nothing leaves the machine but through its HTTPS proxy: the live fixtures read `HTTPS_PROXY` for the model's calls (`live-productivity-engine.py`, `_to_the_model`), and the model's host must be on the environment's allowed hosts. A reading left `waiting` on `provider` with no model problem shown means the model can't be reached.
- Driven 2026-11-16 on DeepSeek, run `2026-11-16-17-41-17-28582`: Rahul's page is `Rahul Mehta`, `title: COO`, read from the invitation's description (`ListCalendarEvents` hands it over since that day; before, run `2026-11-16-15-24-31-2157`, he was filed under his address).

- Each run costs a few cents of model calls (three discovery batches, two or three first-fill
  readings).
- The live model read every one of Priya's fifteen threads in both runs of 2026-11-11, so a page
  written from part of someone's mail did not happen live; the engine tests cover it
  (`tests/api/test_rolodex_first_fill_settles.py`).
- Each batch is four conversations nobody was given yet: read `discovery_batches.threads_json`
  in order to see it move down the month. A conversation a finding came from comes back once at
  the end, after every other one was given. Before 2026-11-12 a run whose finding cited another
  batch's conversation had its own four handed out again (run `2026-11-11-18-05-36-38886`).
- A connection assessment on the same mail may ask a question card of its own (Brightwater's
  case study); it is not first discovery's.
