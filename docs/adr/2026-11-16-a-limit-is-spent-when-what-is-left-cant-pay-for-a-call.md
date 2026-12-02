# A Rolodex limit is spent when what is left can't pay for a call

Status: accepted (2026-11-16).

A Rolodex reading's limit (`first_fill_usd` in all, `daily_usd` a day) counts as spent once what is
left of it can't pay for one model call, and no reading starts on it then
(`rolodex_readings.pays`). The cap check itself says what a call needs: it reserves the call's
estimated input and its whole answer and reasoning headroom (`OpenAITransport.estimated_cost`), and
refuses a call that would take the reading past its cap (`allowances.reserve`). Before a reading
starts its first request isn't built yet, so the scheduler asks two things of that one number:

- what is left must be more than a call reserves with no input at all
  (`openai_transport.least_reserved`); below that no request could be paid;
- and more than the cap of the latest reading on that limit that stopped at its limit before its
  first call: the cap check found that remainder too little for a real first request, and only a
  higher limit changes it.

So at most one reading starts on a remainder between the two, and it costs nothing. A reading that
ended before its first model call read no one, so it is no one's try (`rolodex_to_read.settle`,
`tried`). Once the first fill's own limit is spent this way the hourly reading carries the fill on
within the day's limit, as `docs/guides/api/rolodex.md` always said. What each reading spent
stays on its row once its task goes with Atlas's finished work (`finished_work.outlive`), so the
first fill's limit never starts again after 30 days.

Why: runs `2026-11-16-15-11-27-1328` and `2026-11-16-15-15-25-7912` with a small `first_fill_usd`:
each hour a first-fill reading started, ended at its limit before one model call, and gave
every person it was handed a try; after three all were given up on and the first fill read done
with no page.

## Considered options

- **Build the first request before starting the reading and price it.** Rejected: the run adds
  its Task note when it begins, so the scheduler's price would still be short of the cap check's,
  and the run's request building would be done twice.
- **Keep a margin of our own (a cent, a share of the limit).** Rejected: a second number beside the
  cap check's, wrong for every price list but the one it was tuned on.

Amended 2026-11-17, merging main: main made every reading that didn't complete no one's try
(`rolodex_batches.settle_ended` passes `tried` as whether it completed, and keeps only the people
whose page a change of its own wrote), which covers a reading that ended before its first call.
That rule is kept and `rolodex_readings.before_a_call` is gone. A reading that failed after its
first call, as the loop guard's stop does, now gives its people back with no try either; an hour
it left someone waiting in is due again (`rolodex_to_read.left_waiting`), within the day's limit.
