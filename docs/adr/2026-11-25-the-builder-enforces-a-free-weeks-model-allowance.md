# The builder enforces a free week's Model allowance

Status: accepted (2026-11-25).

An invited guest's free week runs on Esoteria's own model key (Linear ESO-408). Before this, no
one user's model spend had a limit: the only guard was a CloudWatch alarm on the whole server at
$20 an hour, which stops nothing. So each guest's Free week now has a Model allowance, $15 unless
the gateway's settings say otherwise (`free_week_model_usd` in `/etc/atlas/gateway.json`, read at
every sweep, so it changes without a release). Free plans Esoteria gives by hand and paid Plans
have none.

The builder enforces it. At each one-minute sweep it reads, as root and read-only, what a running
guest's Atlas has spent on Esoteria's model key since their week started: its model calls (the
profile's `usage` rows) and the pictures it made on Esoteria's OpenAI key (their holds,
`call_allowances` of kind `image`; `store.model_spend`). At or past
the allowance it has the profile's own user write `model_allowance_used_up: true` in its
config.yaml (`atlas model-allowance used-up`), and tells Esoteria's Slack once for that guest's
week and allowance. The engine reads the line before every model call and makes none while it
holds: the run waits on the same hold as a model nobody can call (`model_holds`), under a cause of
its own, so chat, background and proactive work wait with nothing lost, and the user's health line
says the allowance is used up and offers Start a plan. Once the guest pays, or the allowance is
raised past what they spent, the next sweep lifts the line and held work carries on within a
minute, as it does when the model works again; a chat the hold kept from being named is named as
it carries on.

A coding job is refused, not held. Its coding agent calls the model through the model relay, which
answers 402 while the line holds, so the job ends failed; its end says plainly that it stopped
because the free week's AI allowance is used up, and to start a plan and ask Atlas to run it
again. Holding it would mean keeping the coding agent waiting on the cloud computer for as long as
the guest takes to pay.

## Why the builder, not the engine

The number is the gateway's, and so is what lifts it: the Plan changing and the setting being
raised. A profile can't read the gateway's store, and the builder already reads each profile as
root at every sweep (its model problem, docs/adr/2026-11-04-the-builder-tells-slack-when-the-model-cant-be-called.md).
So the builder decides, and the profile carries one fact it can't decide for itself. The engine
gains a read of one config line and no money logic, and Slack hears it where Slack is already
told, once per guest.

## What follows from it

- **Up to a minute's spend past the allowance.** The engine stops only once the line is written,
  so a guest can spend for up to one sweep past it, plus calls already under way. At DeepSeek's
  prices that is cents, not dollars.
- **A guest can pay during their free week.** Starting a plan is the way on, so the Plan's page
  offers it on a guest's Free week and a paid-up subscription takes a Free plan's place rather
  than being cancelled as a second one.
- **A longer week keeps the same allowance.** The Inviter's 3 days a guest's own guests earn them
  lengthen their Free week; it is still that week (the Free plan that started with it), held at
  the same allowance.
- **Forget everything keeps the count.** `usage` is kept under Forget everything, so clearing
  their data doesn't hand a guest a fresh allowance.
- **Every recorded model call and picture counts.** A call on a user's own model key is recorded
  at nothing (docs/adr/2026-11-25-a-user-can-run-atlas-on-their-own-model-key.md), so it adds
  nothing, and the engine reads the line only before a call on Esoteria's key. Paid lookups
  aren't model spend: a research lookup's hold is a `paid_tool`, and the Atlas balance's own
  lookups are its ledger's, which limits them. A picture's hold is kept under Forget everything
  as `usage` is; a hold made before this counted pictures is of kind `model` and isn't counted.

## Considered Options

- **The engine sums its own spend before each call**, the builder writing the allowance and the
  week's start into config.yaml: exact to the call, but the engine would carry money logic for one
  kind of Plan, and the builder would still have to rewrite every guest's line as the setting or
  the Plan changes.
- **The gateway refuses the guest's requests at the limit**, as it does a Locked Account: it sees
  every request from the app, but not a model call, and background and proactive work make theirs
  with nobody asking.
