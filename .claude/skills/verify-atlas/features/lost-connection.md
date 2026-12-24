# A lost connection is one thing to do

When Slack stops accepting Atlas's sign-in, a send it turned back waits again instead of failing,
its draft editable again. The connection's own card is the one thing on
Needs you: every card waiting on Slack sits under it, counted and notified once. A yes on such a
card is refused with `Reconnect Slack first.` and sends nothing. After Reconnect the turned-back
card says `This didn't send. Slack is back.` and `Send now` posts it once.
(`docs/adr/2026-11-15-a-send-its-lost-connection-turned-back-waits-again.md`)

## Cases

- `lost-returned` the Globex send Slack refused waits again: `approval.list` shows it `pending`
  with `lifecycle.failed_before.connection_id` the synthetic Slack connection; no card is `failed`;
  `fixture evidence` shows one post attempt and no posts.
- `lost-one-blocker` Needs you shows `Slack stopped letting Atlas in` with both Slack cards (the
  Acme draft never pressed and the Globex returned card) right under it. The rail's and the
  page's counts count the lost Slack once. The connection card's need line says `Reconnect Slack
  so Atlas can carry on with 2 things it holds.`
- `lost-returned-card` the opened Globex card says `This didn't send.`, its draft untouched, and
  its main key is `Reconnect Slack`; no Send key is drawn.
- `lost-yes-refused` `approval.decide` approve on the Acme draft answers `Reconnect Slack first.`;
  the card stays `pending` and the post attempts stay at one.
- `lost-one-notice` the run's only notice is the connection's card's, none for either Slack card.
- `lost-reconnected` after the seed's `--reconnect`, the connection's card leaves Needs you and
  the Globex card says `This didn't send. Slack is back.` with `Send now`; pressing it posts once
  (`fixture evidence` one post, the card `sent` with its Slack link).

- `lost-chat-connect-card` a Slack draft in a chat, sent while Slack refuses: it waits again
  saying only `This didn't send.`, keeps its `Send now` key, and a `Sign in again to Slack` card
  (heading `Slack`, pill `Needs sign-in`, button `Sign in again`) sits under it (`connect_card.list`:
  one card, `slack`, `reconnect: true`, `waiting`, the draft's call); its say line invites no `Send`.
- `lost-chat-spoken-refused` `say "send it"` over the chat answers `refused: Reconnect Slack
  first.`; the card stays `pending` and the post attempts stay at one.
- `lost-chat-reconnected` after `--reconnect` the row reads `Slack connected` with the account and
  workspace, nothing wakes (no new task), and the draft says `This didn't send. Slack is back.`
- `lost-chat-send-now` on a fresh run (fewer than 3 prior spoken `slack.send` approvals),
  `say "send now"` on the aimed chat card asks to confirm (`asked: confirming on the card; the
  capsule closed`, `Send it to #deals?`) without sending; a second spoken yes (`say "yes"` within
  30 s) sends it: the card `sent`, one post in `C0DEALS`.

## Drive


In this checkout's Linux runner, `infra/verify-linux/verify`, on scripted providers: a real
engine and built app, synthetic Slack, no live-model judgment, no real Slack traffic.

1. `up --fixture productivity`, `doctor`, `seed`.
2. `exec --run <run> uv run python .claude/skills/verify-atlas/seed-lost-slack.py --port <engine-port>`.
   It signs the synthetic Northwind Slack in through OAuth, binds the two Slack drafts to it and
   approves Globex through the real send executor; FakeSlack refuses the post with
   `token_revoked` and the connection watcher raises its card. It prints the connection,
   `approval_ids`, `returned_id` and `execution_id`. Then `reload`.
3. Read a `snapshot`; open the rail's `Needs you, …` with `--exact --in navigation:Atlas`. Save a
   screenshot and snapshot of the list, then read `approval.list`, `execution.list` and
   `fixture evidence`.
4. Open the Globex row by its full accessible name (`Post in #deals: Globex renewal note, held
   until Slack is reconnected`) and save it (`lost-returned-card`).
5. `rpc approval.decide` approve on the Acme card with its `content_revision`: the error is the
   case. Then read every notice the run raised:
   `exec sqlite3 -readonly .verify/linux/<run>/home/atlas.db 'select kind,task_id,card_id,heading from task_notifications'`
   (the desktop may already have claimed them, so `notification.claim` can come back empty).
6. `exec ... seed-lost-slack.py --port <engine-port> --reconnect`. Wait two minutes from the
   refused try: a fresh yes on a card tried before looks in Slack for that try first, once it
   could no longer land (`checked_sends.LANDS_WITHIN`). `reload`, open Globex (`… needs your
   yes`), check the line and `Send now`, press it, then read `approval.list` and `fixture evidence`.
7. The chat cases, on a fresh run (after `up` and `doctor`, no `seed`): step 2's `exec` command
   with `--chat "verify chat lost slack"` added signs Slack in, refusing posts, and makes the next
   chat carrying those words draft a post to #deals. Say the words into a new chat, press the
   draft's `Send` (`click button Send --exact --nth 0`: the follow-up box's send key shares the
   name), and say `send it`. Then `--reconnect` as in step 6 and wait two minutes from the refused
   try. If you `reload` after `--reconnect`, click the chat draft card to aim it again (reloading
   clears aim and causes `say "send now"` to refuse with `This one needs a click.`). Then
   `say "send now"` (prints `asked: confirming on the card; the capsule closed` on a fresh run)
   followed within 30 s by `say "yes"` to send it.
8. `down`.

## Gotchas

- The chat's draft is scripted by `lost-slack-chat-draft`, which matches only a run's model call
  (one with tools): the title call and the said-words reader carry the words too.

- The driver prints an engine error as a thrown Node error with a stack; the refusal's words
  are on its `Error: approval.decide: {...}` line.
- The seed refuses `chat.postMessage` for the whole fixture; only `--reconnect` lifts it, through
  the fixture's `lost-slack-restore` control, and signs in again to the same connection id.
- `Send now` pressed within two minutes of the refused try shows the card sending until that
  window passes; that is the look-first check, not a hang.
- The sample world's other Slack rows act through a connection that doesn't exist, so the lost
  Slack holds only the seed's two cards.
- In the chat cases, `reload` clears the card aim, so `say "send now"` refuses with `This one
  needs a click.` until the draft card is clicked again; and on a fresh run (fewer than 3 prior
  spoken `slack.send` approvals), the first `say "send now"` only opens spoken confirmation (`Send
  it to #deals?`) and requires a second spoken yes (`say "yes"` within 30 s) to send.
