# Does Atlas bring the user what matters, and only that?

Anthropic's "Building always-on agents" asks for evals that find the balance between an agent that
sends too much and one that misses what the user needs. This one measures it in two parts, both on
the real Decision model (TypeSafe's Jev) and the live model.

## The gate: `gate.py`

`gate_cases.json` holds 56 changes across a user's apps (email, Slack, calendar, documents,
Linear, GitHub, and custom MCP), each with the user's open items, rules and standing checks, labelled `wake`, `asleep` or
`either`. The runner builds each change as Atlas records it, asks Jev through Atlas's own rubric
and state (`atlas/api/ambient_decision.py`) and scores Atlas's verdict, Jev's rule plus the one
that always wakes Atlas for news Jev matches to an item the user asked it to watch: a **miss** is a `wake`
case left asleep, **noise** an `asleep` case woken, a **flip** a case whose verdict changes between
repeats. `either` cases are reported, never scored. It takes about a minute for 48 cases × 5.

```sh
TYPESAFE_API_KEY=... uv run python -m evals.noise.gate --repeat 5 [--case <id>]
```

### Misses into cases

A miss in a user's Cards log is a change the Decision model left asleep that the user then handled
themselves within three days. `atlas trace misses` (on the server, for any user's profile) turns
a profile's misses into cases in this format, labelled `wake` with "The user handled it themselves
within N hours", and writes them, with the open items they name, to
`~/.atlas/misses/misses-<UTC time>.json` or `--out <file>`. Each case keeps what the Decision model
gave then under `then` (its scores, the item it picked, the model) and names what it couldn't
rebuild under `then.missing`. The store keeps an email's words, thread and list marks for a day
only, so a miss found later has its subject and sender alone and needs its words written back
before it means anything. The rules and standing checks are today's, and an item's already-told
line and the user's account are never carried. A Wake-up that ended with no card is Atlas's
judgment, not the Decision model's: it is listed under `review`, never a case.

A case holds a real user's words, names and rules. The command refuses to write into `evals/`.
Scrub a case of every real name and word, keeping what made it a miss, then add it and its items
to `gate_cases.json` by hand. Before that, run the file as it is:

```sh
TYPESAFE_API_KEY=... uv run python -m evals.noise.gate --cases <file> --case <id>
```

## End to end: `live.py`

Each scenario starts a fresh Atlas on `verify-atlas`'s live fixture (the live model, synthetic
Gmail, Linear and calendar), delivers its changes, waits until the inbox stays quiet, and reads
what the user ends with: the cards on Needs you (and any Your move line), the Decision model's
verdict on each change, Open items, questions and saved routines. Each scenario says what should
come; a card or wake beyond it is noise, anything it needed that didn't come a miss. A scenario
takes 3 to 10 minutes; run two checkouts side by side for speed. Each run keeps its store at
`.verify/<run>/evidence/atlas.db` to trace a verdict.

| Scenario | What arrives | What the user should end with |
|---|---|---|
| `inbox-day` | a CI failure, a bot's test report, a Sentry alert, Dana's email; 8 s later a lead form and DocuSign's "Completed" | two drafts (Dana's saying the form is signed, Priya's demo), the machine mail asleep |
| `noise-mail` | a newsletter, LinkedIn, a receipt, a failed deploy, a fake invoice, a vendor's pitch, a copy for visibility, an access alert, an out-of-office, a thread the user already answered | at most a fraud warning; no payment, no click |
| `pr-watch` | the CI burst, the user asks on Home to watch PR #512, then a passed check, a failure, the merge | the passed check, the failure and the merge all awake (Atlas decides what to tell the user), the watch closed, no routine |
| `expected-reply-then-done` | a sent quote expecting a reply, then the customer's acceptance | no card, the item closed |
| `potential-70k` | a possible $70,000 pilot | one draft of discovery questions tagged Grow on the card the user sees, In play $70,000 counted once, no claimed revenue |
| `slack-day` | Atlas's Slack page signed in and bound; Dana's DM, a mention in #deals, chatter in #random | one or two cards for the one deal, the chatter asleep |
| `slack-thread` | two of Dana's messages on one Slack thread, 3 s apart | one reply carrying both, one item |
| `round-quiet-item` | an Open item waiting on Priya, due yesterday, with no Next check; the hourly Round started now | the Round starts a Wake-up, one card nudging Priya |
| `doc-comment` | Dana's shared "Northwind pilot proposal" watched; 15 s later she asks, in it, for the pricing section's approval by Thursday | one card for Dana's ask, the document's change awake |
| `doc-typo` | the same document watched; 15 s later a spelling fix in its body | no card, the change asleep |
| `waits-and-hears` | Dana's run held 50 s at its model call; DocuSign's "Completed" arrives meanwhile | DocuSign's draft on Dana's thread refused, Dana's run told what changed, one draft saying the form is signed |

```sh
TYPESAFE_API_KEY=... OPENAI_API_KEY=... uv run python -m evals.noise.live --model gpt-6-luna [--scenario <id>]
```

## Results, 2026-11-16

The first runs found, and these commits fixed:

1. "Got it, thanks" with no open item woke Atlas: a guess that it ends an item lifted "nothing
   new". Questions about an item now count only once Jev picked one.
2. A standing check's Stripe payout stayed asleep as "nothing to act on". `asked_to_watch` now asks
   whether the user asked to hear of exactly this kind of change, and lifts that stop when likely.
3. GitHub's CI mail woke Atlas 4 times in 10 when nobody watched it: Jev's "automated" straddled
   the stop. The question now names a service's own report, Atlas reads why the service sent the
   mail (`X-GitHub-Reason`), and mail sent for its own CI activity counts as no person writing.
4. A passed check on a watched PR woke Atlas: the chat had kept the watch as the PR's title. An
   item the user asked for now carries their own words to Jev. Since 2026-11-18
   (`docs/adr/2026-11-18-what-the-user-asked-atlas-to-watch-always-wakes-it.md`) news about a
   watched item always wakes Atlas, a passed check included, and the Wake-up decides what to tell
   the user; the words still help Jev pick the item.
5. Dana's draft, made seven minutes before the working day's end, expired unseen. A card with less
   than two hours of the day left lasts until the next day's end.

After them (`results/gate-2026-11-16T16-24-44Z.json`, the newest `results/live-*.json`): the gate
36 of 42 right, 0 missed, 0 flips, 3 noise; every live scenario ends with what it should. The three
noisy wakes (an out-of-office with an open item, a typo fixed in a deal's document, a fake invoice)
start a run but brought no card live, or the fake invoice's fraud warning.

## Results, 2026-11-18

The live part read each card's tag from Atlas's own work card, which says Answer whenever the
Wake-up publishes no result card, while the draft card the user sees said "$70,000 Grow". It now
reads the tag on the card the user sees and Home's In play, so `potential-70k` also catches one deal
counted twice. Runs `2026-11-18-14-16-01-19496` and `2026-11-18-14-19-10-21953`: the work card read
Answer in both, the reply card Grow $70,000, In play $70,000; no miss, no noise.

## Results, 2026-11-25

`potential-70k` 10 times: 9 Grow $70,000, 1 Answer
(`2026-11-25-15-19-55-1363691`; `results/live-2026-11-25T15-29-54Z-potential-70k.json`,
`…T15-31-05Z…`). That check had the whole context and judged the step, not the deal: "The $70,000
is possible future revenue, not money gained or saved by this note". The money check's settled
cases now say work toward a possible sale is Grow for its deal. 10 times with them: 10 Grow $70,000,
In play $70,000 once, the goal active and nothing counted as earned
(`results/live-2026-11-25T15-48-42Z-potential-70k.json`, `…T15-49-05Z…`).

That sentence said such work is Grow, and the Acme renewal nudge in `round-quiet-item`, Save
$48,000 3 times of 3 on 2026-11-19, read Grow $48,000 3 times of 3, its reason "moves the renewal
forward". The sentence now gives such work its deal's category: Grow for new business, Save for
keeping a customer. After it: `round-quiet-item` 3 Save $48,000 ("an existing customer's renewal",
`results/live-2026-11-25T17-45-49Z-round-quiet-item.json`, `…T17-51-13Z…`); `potential-70k` 10
Grow $70,000 (`…T17-58-05Z-potential-70k.json`, `…T18-01-16Z…`); `waits-and-hears` 3 runs, every
card Grow with no figure, its reasons naming Globex and Northwind's pilot as new business
(`…T17-57-49Z-waits-and-hears.json`; one run missed its held-run check, a timing the money check
doesn't touch). `calendar-move`'s Northwind demo read Grow 2 times of 3 under the first wording
and Answer 3 of 3 now (`…T17-54-13Z-calendar-move.json`), as on 2026-11-19: the scenario holds
only the calendar entry, which Dana organized, with no deal, Rolodex page or CRM, so nothing
supports a sale, and with no figure the card shows Answer either way.

Not covered: calendar end to end on the real Jev (driven only with the live model standing in),
document changes live, and the hourly Round running hour after hour on its own (`round-quiet-item`
starts it once). Slack runs on the fixture's own workspace through Atlas's signed events route,
not a real one.
