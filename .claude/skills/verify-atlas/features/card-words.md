# Clear words on Needs you

Needs you uses the engine's short row title. Opening the card keeps its full heading. A lost
connection says Reconnect and what it holds up; a known failed action says what Atlas cannot
do. An uncertain outcome never claims nothing was sent.

## Cases

- `cards-reconnect-need` the connection card says `Reconnect Slack so Atlas can carry on with 2
  things it holds.`: the Acme draft and the Globex card its send turned back, both waiting on the
  lost Slack, and no held run ([A lost connection](./lost-connection.md) drives the rest).
- `cards-row-title` a row has at most 14 words and 90 characters (`atlas/api/row_titles.py`); its open card keeps the full heading.
- `cards-row-twins` the Slack rows identify Acme and Globex; indistinguishable shortened titles
  have a visible detail beneath them. Long identical details must differ on screen at the normal
  1280-pixel window width; a differing suffix hidden by clipping does not pass.
- `cards-failed-need` a failed card through a lost connection says `Atlas can't post in #deals
  until Slack is back.` (`seed-boundary-words.py` stores one; a live send through a lost Slack
  now waits again instead). A pending Slack card has no stopped_on.
- `cards-word-events` deciding or editing a twin updates the remaining row without reloading.
- `cards-unknown-need` an uncertain receipt says Atlas cannot tell whether it went and never
  claims that nothing was sent or changed.

## Drive

Use this checkout's Linux runner, `infra/verify-linux/verify`, for these scripted cases. The
real engine and built app use synthetic Slack and scripted model replies. This proves the
engine-authored words and provider wiring, with no live-model judgment or real Slack traffic.

1. `up --fixture productivity`, then `doctor` and `seed`.
2. `exec --run <run> uv run python .claude/skills/verify-atlas/seed-lost-slack.py --port <engine-port>`.
   Use the engine port printed by up. The seed signs the synthetic account in through OAuth,
   prepares the two existing Slack drafts and approves Globex through the real send executor.
   FakeSlack refuses the post, the card waits again, and the connection watcher raises its own
   card. The seed prints the connection, approval, `returned_id` and execution ids. It fails if a
   lost-access run is held.
3. `exec --run <run> uv run python .claude/skills/verify-atlas/seed-lost-slack.py --long-twins`.
   This adds two unsent invitation drafts in separate job sessions. Repeating it returns the
   same ids and never approves either invitation. Then `reload` for the local seed.
4. Read a `snapshot` and click the rail's actual `Needs you, …` name with `--exact --in
   navigation:Atlas`. If its card is open, Escape closes it before clicking its row.
5. Open `Slack stopped letting Atlas in, needs you to unblock`. Check the Reconnect sentence.
   Save its screenshot and read `execution.list` independently.
6. Check `Post in #deals: Acme pilot update` and `Post in #deals: Globex renewal note` on the
   page and in `approval.list`. Both are pending under the connection's card, the second with
   `failed_before`.
7. Both invitation rows read `Invite Priya Shah and 2 others…`, with distinct visible detail.
   Save both rows, open one and Discard it. Before any reload or RPC read, observe the remaining
   row's detail disappear. Then read approval.list to confirm one card dismissed and the
   remaining card's row_detail null. A typed edit in an open draft is local until its decision;
   it does not establish a persisted-title update before Send. Public API regressions cover
   server-side revisions separately.
8. `fixture evidence <path>` shows one Slack post_attempt and no successful posts. Save
   screenshots, snapshots and API reads before `down` removes the profile and container.

## Boundary words and a busy list

The seeds this section names (`seed-held-runs.py`, `seed-large-cohort.py` and
`seed-boundary-words.py`) are not committed: write the one a case needs before driving it.

Use `seed-held-runs.py --connection-id <synthetic-Slack-id> --count 1`, then 2, then 0 through
`exec` to prepare genuine waiting runs and complete them. The existing open connection card must
show the singleton-other, multiple and zero-held sentences without reloading. Save execution.list
and task.list after each visible result. These are synthetic task-state preconditions; they do not
establish a provider's own reconnection behavior.

`seed-large-cohort.py` adds 260 safe unsent invitation drafts. After the one setup reload,
Discard the first Item row and observe changed visible peers before any manual read or reload.
Then read approval.list for every surviving card. The list is virtualized, so report separately
the rows captured on screen and the full canonical cohort.

`seed-boundary-words.py --connection-id <synthetic-Slack-id>` prepares ordinary failed kinds,
lost-connection heading fallbacks, the pinned Text and CRM titles, long identical details, a
never-connected Connect card and visible/chat/hidden/set-aside twins. It also creates the
`V2 unknown` chat whose receipt has an uncertain outcome. Reload once for this setup, open each
card and save its exact explanation plus the independent API read. For scope, observe the lone
visible row without a qualifier, bring the set-aside twin back, then choose Not now again;
each peer change must appear before a manual read or reload.

These boundary fixtures create stored view states through the engine's store/lifecycle APIs
without executing provider actions. They prove deterministic view words in the real app.
The lost-Slack case above separately proves an actual refused send through the executor.
Drive the sequence with `infra/verify-linux/verify` and `.claude/skills/verify-atlas/seed-lost-slack.py`
(plus any uncommitted boundary seed written for the case), and inspect the saved screenshots,
snapshots, and RPC reads before `down`. A fresh engine is required after Python changes.

## Gotchas

- `lost_slack.py`'s `--long-twins` seed (`Invite Priya Shah and 2 others: Acme pilot kickoff` / `Globex renewal review`) is 10 to 11 words / 52 to 55 chars, which fits uncut under the raised 14-word / 90-character row-title cap in `atlas/api/row_titles.py`; step 7's truncation and `row_detail` disappearance check needs a longer >14-word or >90-char twin seed to trigger truncation.
- Read the full `Needs you, …` rail name from `snapshot` and pass `--exact --in navigation:Atlas`.
  `Connectors` is no longer a top-level rail button: healthy access lives under `Plugins` › `Connectors`, while the closed-by-default account menu (`button "account and settings" --in navigation:Atlas`) shows `Connectors need a look` (`aria-label="Connectors, <N> needs you"`) only while `lost > 0`. Work areas with `N need you` likewise live inside the closed-by-default `Work` menu (`menu "Work"`).
- A card already open has a heading and keys, not its own row button. Close it before selecting
  its row, or use its current open-card controls.
- Ordinary sample-world Slack rows use a nonexistent shared connection. The lost-Slack seed
  rebinds only its two targets to the uniquely identified synthetic Northwind connection.
- Historical Needs you recipes name full headings. On V2, read the actual row_title from the
  snapshot or API; the full heading remains the open region's name.
- The seed's sign-in and rejection are synthetic. Never run these actions against a kept real
  account. This fixture has no real Slack delivery capability.
- A large Needs you list is virtualized. A snapshot proves its rendered rows only; independently
  read approval.list for the whole cohort. Use the normal scroll keys to inspect further rows.
- Home may change which card is already open. Check the actual region before clicking its row;
  PageDown can bring an unrendered peer into view. A missing virtualized row is not evidence
  that the engine failed to publish it.
- A never-connected Connect fallback needs a refused authored reason. A valid single sentence
  naming the app stays as written; the boundary helper uses the existing refused-reason pin.
- A never-connected ask is a work card, created through `stuck_cards.raise_card`, with no
  GitHub account. A connection-origin watcher represents a previously connected account and
  makes the desktop choose Reconnect; it is the wrong precondition for this control.
