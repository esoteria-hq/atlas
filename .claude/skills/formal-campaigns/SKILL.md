---
name: formal-campaigns
description: "Check a change to how a campaign sends, and how the user's Pause, Resume and Stop hold it, against the TLA+ model in formal/campaigns. Use when `scripts/formal.py covers` names campaign code, when changing campaign_operations.py, campaigns.py's control, campaign_cards.check, SendCampaignMessage, LaunchCampaign, a launch card, the approval desk's carrying out or Try again, Reach._patiently, a provider's pacing (keep_within) or errors.still_allowed, or when asked whether an email can go out after a Pause or reach a person twice."
---

# The campaigns model

`formal/campaigns/Campaigns.tla` describes one campaign's outreach and the user's Pause, Resume
and Stop. A campaign takes one of two routes: the mailbox route (SendCampaignMessage: one draft
card per person's email, sent from the user's mailbox) or the provider route (LaunchCampaign: one
launch card a revision, and Instantly sends to everyone). Each send or launch is an operation with
a receipt in `campaign_operations`. TLC checks every order of Atlas's runs, the user's card
decisions and controls, the provider's answers (takes it, refuses it, busy, cut off), Atlas looking
for an unknown email, Try again and a restart, for two people's emails or two launches, three
controls and one restart.

The properties, in the user's words:

- **NothingLeavesAfterPause**: after you pause, stop or change a campaign, nothing Atlas prepared
  before leaves for it: no email and no launch goes out while it is paused or stopped, nor after
  you resume. A request that left before your Pause may still land.
- **SentOnce**: each person gets each campaign email at most once, through retries, Try again,
  Atlas looking for a send it couldn't confirm, and restarts.

**What the model found, now fixed.** The check before a request (`Reach._patiently`'s
`before_request`, which runs `campaign_cards.check`) came before the provider's pacing wait
(`Reach.keep_within` for Gmail, `instantly.keep_within`), an await, and the request then went
without a second check. So an email or launch approved before a Pause or Stop still went out
after it: Atlas begins the email's receipt, proposes its card, the user approves, the desk checks
the campaign and the send waits its turn, the user pauses, the email goes out. Since 1166e12c
both `keep_within`s check the call again once the wait ends (`errors.still_allowed`), and a call
taken back fails `not_allowed` with nothing sent. `tests/connections/test_waiting_its_turn.py`
replays the trace on Gmail and on an Instantly launch; the first break in `breaks.json` is the
old code.

## Does the change touch it

`covers.json` lists the code the model describes. `scripts/formal.py covers` (in `python-static`
and the pre-push check) fails when any of it changed since `covers.json`'s `sync` commit. A
change elsewhere touches it too when it adds a way for a campaign email or launch to leave
Atlas, a new await between a check and a request, a new way to settle or retry a card, or a move
of `campaigns.status` that doesn't advance `revision`: read the actions below and decide.

## Run it

```
uv run python scripts/formal.py check campaigns
```

It installs the pinned Java and TLC the first time, checks the model, then applies each break in
`breaks.json` and expects TLC to report the property it names. Any other result fails. It takes
about 25 seconds: the model has about 84,000 distinct states.

## Read a violation

TLC prints the shortest trace to the bad state. Retell it to the user as steps in the code's
words, one line each, with what changed after each (the campaign's status and revision, the
card, where its request is, how many emails reached the person). Then read it again with
`/statechart` (`formal/campaigns/flow/README.md` has its command for this model); its report
numbers the same path in the user's words. Each action is one of these:

| Action | Code |
|---|---|
| `Begin` | `campaign_operations.begin` from `campaign_execution.run`: `current` fences the campaign, an existing receipt (by its key, and `campaign_messages.receipt` for an email) is reused, the campaign moves to running |
| `Propose`, `Refused` | the run's dispatch: DraftExternalMessage's draft card or LaunchInstantlyCampaign's launch card, then `finish` (waiting); or the run's `guard` refusing on the way (`finish`: failed) |
| `Approve`, `Dismiss` | `ApprovalDesk.decide` (`action_reviews.check`, then `approvals.approve`); the user's no, or `withdraw_task` |
| `Checked` | `ApprovalDesk._execute` → `approvals.execute` → `Reach._patiently`'s `before_request` (`action_reviews.check` → `campaign_cards.check`) |
| `Leaves` | the end of the pacing wait (`Reach.keep_within`, `instantly.keep_within`), the check again (`errors.still_allowed`), and the request going: `gmail.send`, or `launch_cards._launch`'s activate |
| `Takes`, `RefusesIt`, `Busy` | Gmail sends the email or Instantly starts sending; the provider refuses it; a 429, after which `_patiently` waits and checks again |
| `Answer`, `CutOff` | the card ends sent or failed, or unknown when the answer is lost; `action_reviews.settle` → `campaign_operations.settle_card` moves the receipt |
| `Look` | `checked_sends.settle_by_looking` for an email left unknown |
| `TryAgain` | `ApprovalDesk._try_again` on a card `failed_cards.stuck` shows |
| `Pause`, `Resume`, `Stop` | `campaigns.control` (UpdateCampaign), and the same move in `stop_tasks`, `pause_for_safety` and `revise`: the status moves and `revision` advances |
| `PauseInstantly`, `InstantlyPauses`, `PauseFails` | `campaign_controls.pause` after a Pause or Stop, or again from CheckCampaignMailbox; `CAMPAIGN_CONTROLS.move` |
| `InstantlyFinishes`, `Finish` | Instantly's last step; `campaigns.finish_if_done` |
| `Restart` | the engine stops: `approvals.settle_interrupted` ends a sending card unknown; runs and requests in flight are gone |

Then replay the trace against the code, step by step. If a step can't happen in the code, the
model is wrong: fix the model and say what was wrong. If every step can happen, it is a bug:
reproduce it with a test (`tests/connections/test_gmail_quota.py` shows how to drive Gmail's
pacing with a fake clock; `tests/api/test_campaign_workflows.py` and
`tests/api/test_campaign_provider_sending_*.py` drive campaign sends and launches,
`tests/store/test_campaign_operations.py` the receipts), fix the code, and keep the property as
it is.

## Update it

When covered code changed:

1. Read the change against the actions above. Formatting, names and logging change nothing:
   go to step 4.
2. Change the model so each action again matches its code. What the code does without an
   `await` between is one action; don't split it or merge it. A check that moves past an await,
   or a new await between a check and a request, is the change this model exists for.
3. Change a property only when the promise changed on purpose, and say where (the ADR, the
   commit). Add a break for any new check the code makes.
4. `scripts/formal.py check campaigns`, commit the code, then `scripts/formal.py covers
   --update`, which rehashes the covered code and moves `sync` to HEAD, and commit the record on
   its own, so `sync` names a commit on the branch. Move it only after the model describes the
   code at HEAD. The command rewrites every model's record: keep only `formal/campaigns`'s.

For drift across many commits, use `/maintain-formal-verification-skill`.

## What it leaves out

- Whether Instantly stops sending. The model checks Atlas's requests; Instantly acts on an
  activate and a pause in whatever order they reach it, so one sent before a Pause can land
  after it. CheckCampaignMailbox pausing again when Instantly still sends after Atlas paused is
  modeled as a retry of `PauseInstantly`, not checked as a promise.
- Liveness, and a known gap in it. After a Pause and Resume, a card made before the Pause is refused at its yes and can
  only be dismissed, while the person's slot keeps its receipt, so SendCampaignMessage reuses it
  and that email never goes (the flow chart's "Card from before your pause"). No property says
  each person gets their email.
- A send the user's rule lets go without a card: it runs inside the run through the same
  `before_request` and pacing wait, so it behaves as `Checked` then `Leaves`.
- CRM writes (`campaign_crm`, CAMPAIGN_CRM_EVENTS), replies and bounces, the campaign's plan and
  revise beyond advancing the revision, sequence follow-ups and their timing, and making the
  Instantly campaign (`CreateInstantlyCampaign`): the model starts with it made and paused.
- The token refresh await inside `Reach.call` before `_patiently` (a pause there makes the
  check refuse), and the provider pause's own pacing wait (it only pauses, which is safe).
- A launch left unknown stays unknown (Atlas doesn't look for it); the user answers it.
