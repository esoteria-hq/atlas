# A model nobody can call holds the work

When Atlas's AI model can't be called for anyone (its key is missing, the API refuses the server's
key, or the account is out of credit), a run that meets it doesn't fail. Its task waits on the
model (wait `model`, held), with no stuck card or notice of its own, and the problem is kept once
for the desktop's health line (`model.health`). Once a minute the held task that has waited
longest tries the model again, and the first model call that works lets every held task go on by
itself. The deploy's smoke check refuses a release whose configured model has no key on the
server (`atlas model-ready`), so that release is rolled back.

On 2026-10-25 a deploy switched every profile to DeepSeek without `DEEPSEEK_API_KEY`. Each run
failed in seconds and made a stuck card with Try again. One profile collected about 1,450 of
them, and pressing Try again could never have helped. The reason was the server's, not any run's,
so it is said once, where the health line says what most needs fixing, and the work it stopped is
kept rather than lost.

## Considered options

- Fail the run and make its stuck card, as before: every trigger during the outage becomes a card
  that no click can fix.
- Fail the run quietly: no flood, but every email and meeting change in the outage is lost.
- Hold it (chosen): nothing is lost and nothing piles up; a held task waits as long as the problem
  lasts.

## Consequences

A busy or failing model API (429, 5xx) is still one run's problem: it retries with back-off and
then pauses as `provider-exhausted` with its stuck card, because that may come from the request
itself. Only the three setup problems hold work. Held tasks don't count against the queue
(`tasks.queued_count`), so a long outage never fills it and turns new work away. When the model
works again they all become ready together, and the worker takes them a few at a time
(`execution.active_tasks`).

## Amended 2026-11-15: a Compose press never waits

A Compose press, and any helper it started, is not held. Its pill shows no answer that comes
later, so holding it kept work nobody would see. It ends at once with the reason
`model_off`, and the pill says "Atlas's model is off." with Open Atlas. The problem is still
noted for the health line and kept for a minute though nothing is held, so the window it opens
says it too. A retryable error (busy, too slow) ends a press at once with its reason instead of
trying later behind the pill, as Grok Bot's failed turn ends and says why
(`~/code/atlas-studies/grokbot/changelog/trace-B.md:330-336`). Chat and background work keep
holding and retrying.

## Amended 2026-11-17: the user's health line waits

The user's health line waits. A problem a background run found is shown only once a model call
has failed a minute or more after it was first met; a run the user started shows it at once. The
work is held, and Esoteria's Slack is told, from the first sighting as before.

Opening Home's Results started money research for each Result shown, and on a profile whose model
couldn't be called that one background call put "Atlas can't reach its AI model." on every page
within a second, so reading results looked like it broke Atlas. One failed background call is no
outage; a minute of failing is. A run the user started (their chat, a Compose press, a page ask,
their discussion of a card: `run_kind.Run.users_words`) raises the problem for the line at once;
any other run (a job, a Wake-up, a Round, Atlas's own work in a chat) leaves it unraised until a
model call fails `TRY_EVERY` seconds or more after the first sighting, in practice the held task's
retry. Once raised it stays raised until the model works and the problem is cleared; a cleared
problem starts again unraised. `model.health` reports only a raised problem
(`model_holds.raised`), and the builder's read for Slack (`model_holds.problem`) doesn't look at
it.
