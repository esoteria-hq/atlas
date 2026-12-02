---
name: formal-money
description: "Check a change to how Atlas pays for a purchase against the TLA+ model in formal/money. Use when `scripts/formal.py covers` names purchase or payment code, when changing ramp_purchases.py, link_purchases.py, checkouts.py, store/purchases.py, passkeys.take, spend_approval.check, failed_cards, or how the approval desk approves, dismisses, retries or carries out a card, or what start-up does with a card left sending, or when asked whether a purchase can be paid twice, without the user's yes, or again after an unknown outcome."
---

# The money model

`formal/money/Money.tla` describes one purchase card (`finance.buy`) from the moment Atlas
proposes it until it ends, and every payment at its checkout. A Ramp purchase waits for the
user's Approve with their passkey (`ApprovalDesk.decide`, `spend_approval.check`,
`passkeys.take`) and the desk pays it in the background (`ApprovalDesk._execute`,
`ramp_purchases.execute`). A Link purchase waits for the user's Allow in Link, and the
`link.purchases` job claims and pays it (`link_purchases.follow`). Both pay through
`checkouts.pay`, one fill-and-pay request to the cloud computer, which goes on even when the
engine gives up waiting or restarts. TLC checks every order of those steps with the user's
Approve, Deny, Bring back, Try again and their word on an unknown outcome, Link's Allow, Deny
and expiry, the site's answers, the Link job being cut off, two restarts and Forget everything.

The properties, in the user's words:

- **PaidOnlyOnYourYes**: Atlas pays at a checkout only on a yes of yours that no other payment
  used (Approve or Try again with your passkey for Ramp, Allow in Link for Link), and never once
  your last word on the purchase was no. Harm prevented: a purchase you declined, or one you
  approved once, charged again or charged at all.
- **NeverPaidAgainBlind**: once a payment may have gone through (no answer, a restart mid-pay,
  the site unsure), Atlas never pays that purchase again unless the site said it declined or you
  said it didn't go. Harm prevented: the same thing bought twice.

## Does the change touch it

`formal/money/covers.json` lists the code the model describes, with a hash of each and the
commit (`sync`) the model was last confirmed against. `scripts/formal.py covers` (in
`python-static` and the pre-push check) fails when any of it changed since. A change elsewhere
that moves a purchase card to `sending`, ends one, offers Try again on one, or sends a
fill-and-pay through a new path touches it too: read the actions below and decide.

## Run it

```
uv run python scripts/formal.py check money
```

It installs the pinned Java and TLC the first time, checks the model (about 2,200 distinct
states, a few seconds), then applies each break in `breaks.json` and expects TLC to report the
property it names. Any other result fails.

## Read a violation

TLC prints the shortest trace to the bad state. Read it with `/statechart` to see the path in
the user's words, and retell it as steps in the code's words, one line each, with the state
after each: the card's status, whether a payment was asked for (`asks`), what the site charged
(`charges`), and the user's last word. Each action is one of these:

| Action | Code |
|---|---|
| `YouSign` | the window asks `spend_approval.challenge` and the passkey signs it |
| `YouApprove` | `ApprovalDesk.decide` -> `approvals.approve`: `check_approval` (`spend_approval.check`, `passkeys.take`), `start_sending`, `call_soon(_execute)` |
| `YouTryAgain` | `ApprovalDesk._try_again`: `failed_cards.stuck`, `check_approval`, `failed_cards.try_again` |
| `YouDecline` | `ApprovalDesk.dismiss` -> `approvals.dismiss` (a Deny, a chat card expiring, Stop's `withdraw_task`) |
| `YouBringBack` | `approvals.bring_back`; a Link card's is refused (`let_go`) |
| `YouSayItWent`, `YouSayItDidnt` | `task.resolve` -> `action_reviews.resolve` on an unknown card |
| `LinkAllows`, `LinkDenies`, `LinkExpires` | the user in Link; Link's 30 minutes, or Atlas's own clock past them |
| `RampStarts` | `_execute` -> `_carry_out` -> `approvals.execute` -> carrying's `_through_connection` -> `ramp_purchases.execute` up to `await ramp.agent_card`; failing first ends it failed |
| `RampHandsCard` | `ramp.agent_card` answers: failed with nothing charged, or `checkouts.pay` sends the fill-and-pay (`Ask`) |
| `JobRuns` | `link_purchases.follow`: a card left `sending` ends unknown; a pending one is asked of Link |
| `JobHearsLink` | `_follow`: allowed, `start_sending` claims it; denied or expired, `purchases.settle_waiting` |
| `JobGetsCard` | `_pay`: `link_spend.one_time_card` answers: failed with nothing charged, or `checkouts.pay` (`Ask`) |
| `JobCutOff` | `Worker._run_held` cancels a run past thirty minutes |
| `SiteClicks` | the cloud computer's `fill_and_pay` and `checkout.pay`: confirmed (charged), declined or take over (nothing charged), unknown (either) |
| `EngineHears` | `checkouts._settled`, then `carrying.finish` or `link_purchases._finished` |
| `EngineGivesUp` | `checkouts.pay`'s `except NoAnswer`: unknown |
| `AnswerLost` | an answer to a request nobody waits for any more |
| `Restart` | the engine stops (every run in memory goes); at start `approvals.settle_interrupted` and `purchases.settle_left_paying` end a card left `sending` unknown |
| `ForgetEverything` | the card goes with its chat; a run already carrying it goes on |

Then replay the trace against the code, step by step. If a step can't happen in the code, the
model is wrong: fix the model and say what was wrong. If every step can happen, it is a bug:
reproduce it with a test against the engine (`tests/api/test_ws_ramp_purchases.py`,
`tests/api/test_ws_link_purchases.py`, `tests/approvals/test_spend_approval.py`), fix it
there, and keep the property as it is.

## Update it

When covered code changed:

1. Read the change against the actions above. Formatting, names and logging change nothing:
   go to step 4.
2. Change the model so each action again matches its code. What the code does without an
   `await` between is one action; don't split it or merge it. The definitions `Finish`, `Take`,
   `Shown`, `Dismissable`, `StartSendingFrom` and `LeftPaying` are the store's fences: keep them
   in step with their code.
3. Change a property only when the promise changed on purpose, and say where (the ADR, the
   commit). Add a break for any new check the code makes.
4. `uv run python scripts/formal.py check money`, commit the code, then
   `uv run python scripts/formal.py covers --update`, which rehashes the covered code and moves
   `sync` to HEAD, and commit the record on its own, so `sync` names a commit on the branch.
   Move it only after the model describes the code at HEAD.

The user-flow chart in `formal/money/flow/` is drawn from the same model; its `README.md` says
how to draw it again after a change.

For drift across many commits, use `/maintain-formal-verification-skill`.

## What it leaves out

- The user's word on an unknown purchase is taken as given. If you say it didn't go and it did
  (or a click still going on the cloud computer lands after you looked), Try again pays twice;
  the card asks you to check your Ramp or Link activity first. Finishing a checkout yourself
  after a take over, then pressing Try again, is the same.
- The site's own repeat guard: the cloud computer refuses a fill-and-pay whose pay button no
  longer matches its recorded evidence, which usually stops a second click after a paid order.
  The model doesn't count on it.
- Which yes is needed for which card (the floor): `formal/action_floor` proves no setting lets a
  card that spends go without the passkey. A purchase card's content can't change while it
  waits (no edit, no rewrite in words), so the model has no revisions; `spend_approval.check`
  binding the signature to the card, revision and charge isn't exercised.
- Several cards at once: they share no run and no payment, and the Link job pays them one after
  another.
- Spending holds (`call_allowances`, `allowances.reserve`, `settle`, `settle_interrupted`): the
  cap check and the hold are one `BEGIN IMMEDIATE` transaction with no await, and start-up turns
  each `reserved` hold `uncertain` in one statement, still counted at its amount
  (`ALLOWANCES.group("unsettled")`), so there is no interleaving to check; tests cover them
  (`tests/harness/test_held_spend_settles.py`, `tests/api/test_what_a_crash_leaves.py`).
- A card's money check (`FINANCIAL_CARDS`), which researches what a card is worth and pays
  nothing, and Atlas mailbox orders paid from the Atlas balance by a Sales quote's Pay and start
  (`mailbox_orders`, `ATLAS_MAILBOX_ORDERS`), which take another path.
- Cancelling a declined Link purchase at Link (`link_purchases.cancel`): the model lets Link
  still allow it, and the Link job then follows only cards that wait.
