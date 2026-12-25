# Cloud computer

Atlas opens a task-owned browser or native app when requested work needs it. The user opens its
Screen. For a private sign-in Atlas asks for a password or code in a Secure Form first, and offers
Take over only where a form can't do it; after Take over the user hands back before Atlas continues.

## Sub-features

- `cloud-needed`: chat work uses the real cloud service only when needed.
- `cloud-screen`: the chat card passively opens the task's current Screen without waking it.
- `cloud-teaching`: Teach a task beside Take over records the cloud computer; Stop recording has Atlas learn the task in the chat.
- `cloud-private-login`: a password or code goes to the Secure Form first (what the user types goes
  straight into the page). Take over comes last: single sign-on, a passkey, an approval on another
  device, a QR code, a bank or card check, a captcha Atlas tried and couldn't pass, a page that
  refused the Secure Form, or a user who prefers it. Take over blocks automation and capture until
  the user hands back, with one of four endings: done (`I'm done` or `Hand back`), skipped
  (`Skip`), closed (closing the Screen while holding it) or expired (24 hours passing without
  handing back).
- `cloud-apps`: the default dock opens Chrome, Terminal, Files and Editor. Native office apps remain available on explicit request; document conversion stays installed.
- `cloud-wake`: a sleeping machine wakes through the broker and reconciles current task authority.
- `cloud-sleep-seen`: a sleep the broker decides itself (root's sleep now, or its idle sleep)
  reaches every window told of the computer as it happens, with no reload.
- `cloud-presence`: typing in a chat that used the computer wakes it early (Starting…, then
  ready); clearing the message box, opening the chat or opening the Screen doesn't.
- `cloud-task-control`: Take over holds one task's browser; another chat's Screen stays Atlas's.
- `cloud-route`: the Screen says which way its browser reaches sites while the machine is awake: `Browsing from your Mac's connection` or `Browsing from the cloud`, following the switch at once.
- `cloud-route-fallback`: with the switch on and no Mac carrying the route, a page step adds `The user's Mac isn't connected, so browsing from the cloud.`
- `cloud-off-deletes`: deleting a chat, or Forget everything, while the cloud computer is switched
  off: how long each waits on the machine, and how often Atlas tries it.

## How to get to it (user POV)

Ask from Home or a chat to open a website or produce a file. Open the Screen via the top-bar `Toggle chat panel` button (`tab "Browser"` in direct and teammate chats; legacy non-direct, non-teammate chats render the `Cloud computer` button beside the title). For a sign-in, fill the Secure Form, or use Take over and hand back. Native apps open from
the task's dock.
Browsing through this Mac is switched on and off on Connectors (the `Browsing through this Mac`
tile on the Research shelf, [Connectors](./connectors.md) `connectors-mac-route`).

- In direct chats (started from Home or `New chat`) and teammate chats, the top bar renders `button "Toggle chat panel"` (showing a pulsing dot while Atlas is actively browsing, without lifecycle text when closed), opening a tabbed `SidePane` (`tablist "Chat panel"` / `"Teammate panel"` with `tab "Files"` and `tab "Browser"`). Only legacy non-direct, non-teammate chats render `button "Cloud computer"` beside the title with its stage (`Sleeping`, `Waking up…`, `Awake`, `Can't be used` with tooltip, `aria-expanded` true while open). While Atlas or a helper is on the computer, and 2.5 s after, the indicator is lit (on Atlas's Chrome it is
  [Atlas's browser](./atlas-chrome.md); with no browser there is no entry). Opening the panel watches only: it never wakes the machine. Replies carry no compact computer card. While Atlas or a
  helper it handed browsing to is on the computer, the Status line falls back to `On its cloud
  computer` (without a trailing `…`, followed by animated working dots; `aria-label` `Atlas is on
  its cloud computer`) only when no side-model authored status line is already published; if an
  authored line exists, it keeps that text while setting `on_cloud_computer: true`. When Atlas asks
  the user for a step there, the newest reply carries an ask card: a region named by its
  title (`Atlas needs you to sign in`, `Atlas needs you to verify it's you`, `Atlas needs you for a
  step only you can do`), Atlas's instruction under it, optional handoff offers (`Connect <connector>`, WebAuthn picker, or QR sign-in card) above a live preview (button `Take over the cloud
  computer`) and the keys `Skip`, `I'm done` and `Take over` from the start. Handed back, it settles
  to `Cloud computer · Done · <instruction>` (`Skipped`, `Closed` when the Screen was closed while
  held, or `Expired` when 24 hours pass without handing back) with `Open computer`. A helper's own
  sign-in card is the same card, taking its title from `human_control.purpose` (defaulting to
  `sign-in` when absent) and its line from `human_control.reason` (the `RequestTakeOver`
  instruction, empty when absent — no fallback to the helper's job description; from source, not
  driven since).
- A Secure Form sits under the reply that asked for it (a background run's is a card on
  Needs you, with `Not now`, `Stop` when tied to a task, and `Open`/`Cancel`). One with a secret field is a row, `Opens a secure form` with `Open`,
  whose `Open` shows the form in a panel with `Cancel` and `Submit`, and for a login the Vault can
  keep the checkbox `Save to the Vault`, ticked; one with no secret field shows its fields and
  `Submit` in place. No Screen key. The panel's `Cancel` declines: in a chat the settled line's
  pill reads `Cancelled`, the chat shows the answer `Not now.` and Atlas carries on (`fixture_vault.py`'s
  `FORM`: `see "I didn't sign in to Acme widgets"`); on Needs you the row goes and its work carries
  on; `secure_forms` holds the form `declined`. Escape (or a click outside) only closes the panel
  while idle (neither `Submit` nor `Cancel` in flight), and the form still waits; while `Submit` or
  `Cancel` is in flight, closing is blocked until the request settles. Driven 2026-12-01, run `2026-12-01-00-39-26-35` (scripted, both places); before, run
  `2026-12-01-00-38-18-35` on main, where Cancel left the row `Open` and the form `waiting`. Logins the Vault holds are managed in Settings › Vault
  ([Settings](./settings.md) `settings-vault`).
- A routine stuck on a sign-in offers `Take over` on its own Routines card, which opens
  `complementary "Screen"` reading `The cloud computer`; each Hand back tries the routine again. A routine's, Atlas's own or an
  event's run whose saved sign-in ran out leaves one login card for that site on Needs you instead
  of waiting.
- The Screen opens beside the chat (`complementary "Cloud computer"`, named for where Atlas
  browses: `Atlas's browser` on a self-hosted Atlas, [Atlas's Chrome](./atlas-chrome.md)). In direct and teammate chats, the outer header shows `tablist "Chat panel"` / `"Teammate panel"` (`tab "Files"` and `tab "Browser"`) while `Take over`/`Hand back` and `Teach a task` sit in a framed inner toolbar; legacy non-direct, non-teammate chats show `Showing Cloud computer`, `Take over` (or `Hand back`), the teaching button, `Expand` (`Show the chat` when expanded), and `Close`. While the user holds it,
  its foot reads `You're in control. Atlas waits until you hand back.`
- A meeting page or a paused card's page shows `Show the Screen` while it is put away; a paused
  card whose fix is a sign-in offers `Take over`.
- With developer mode on (not `up --as-rep`), Task details offers `Sign in for task` (or `Sign in
  for subagent`, `Inspect for task` for manual control, or `Verify for task` for verification) on a task waiting on human control.
- Teaching: the teaching button reads `Teach a task`; while recording the header shows
  `Recording · m:ss` (appending ` · Less than a minute left` under 60 s) with buttons whose accessible names are `Stop recording` (visible text `Stop`) and `Discard recording` (visible text `Discard`). After Stop recording it reads
  `Recording ended · Atlas learns from it once it's free`, then the chat shows the user's message
  `The recording is finished. Learn the task from it.` and Atlas's reply with the steps it learned;
  there is no review window, Finish, Save or Test skill.

## Driving it with atlas-verify

### Self-hosted, in Docker (no AWS, no broker)

A Self-hosted Atlas's cloud computer runs in Docker on the same computer as the engine
(`uv run atlas cloud-computer docker`, `infra/cloud-computer/README.md`). Its firewall lets in only
connections that arrive through Docker's bridge gateway, which a published port's do but another
container's don't, so drive it with a run on the host itself, not in `infra/verify-linux/`'s
container. On a Linux host: start a virtual screen (`Xvfb :187 -screen 0 1440x900x24`), then
`DISPLAY=:187 $V up` (the live model, from `~/.atlas/keys.env`), then
`ATLAS_HOME=$PWD/.verify/<run>/home uv run atlas cloud-computer docker` (five minutes the first time, a
few seconds after) and `$V restart engine`. No binding, broker socket or `cloud_capabilities` is
needed: the machine's 10 GiB project disk is the engine's default. Driven 2026-11-28, run
`2026-11-28-07-50-19-3935410` (live model):
- Without it, "Open example.com…" got "This Atlas has no computer of its own, so there's no
  browser" (`docker-cc/before-browse`).
- With it, the same ask opened the page in the cloud computer's Chrome ("Browsing from the
  cloud"), and the Screen showed its desktop and dock (`docker-cc/after-reply`).
- A terminal ask printed `Linux x86_64` and saved a file under `/data/home/chats/<chat>/`, found
  there with `docker exec` (`docker-cc/after-terminal`).
- After `docker stop`, the command started the container again in 4 s, and the file read back the
  same (`docker-cc/after-restart`).
- `whoami` fails in the terminal ("cannot find name for user ID 995"): the command box shows no
  user list. That is the terminal's sandbox, the same on EC2, not Docker's doing.

### A designated EC2 cloud computer

Preconditions:

- A designated disposable cloud computer, a private reachable service tunnel and a private test
  broker socket backed by the real EC2 fleet. No production Profile may be bound to a test run.
- A mode-0600 JSON binding outside the repo containing `address`, `key` and `broker_socket`.
  The configured model's key (`DEEPSEEK_API_KEY` for the default `deepseek-flash`), exported or
  in `~/.atlas/keys.env` (which `up` reads when the shell has none), for live-model judgment. The driver never prints the binding.
- `$V up --cloud-binding <private-json>`, then `$V doctor`. This uses the real model, engine,
  built app and cloud service. The local broker transport is a verification adapter; Linux
  peer-credential isolation remains separately covered by installed server conformance.
- What runs without a binding: `up --fixture productivity` has a fake cloud computer in-process,
  where a routine stuck on a sign-in offers `Take over` on its Routines card, opening
  `complementary "Screen"`, `The cloud computer`, with `Hand back` (no picture); Hand back reruns it
  and the card reads `Last run <when> · no new partner registrations`. Driven 2026-11-07, run
  `2026-11-06-20-04-58-19473` (scripted: real engine and UI, no live-model judgment; [Cards](./cards.md)).
  Since 2026-11-11 its cloud computer sleeps and wakes behind the real machine broker on a Unix
  socket, keeps one holder per task, and two scripted chats browse on it: **Sleep, wake and
  per-task control** below.
  A local stand-in (`uv run cloud-computer serve …` and a fake broker socket, Gotchas below) still
  needs a binding, but no AWS. The live picture, `screen-input`, the dock and native apps, real
  wake and hibernation, and teaching need the designated EC2.

- **Needed.** `$V click button Home --exact --in navigation:Atlas`, `$V fill textbox "Ask Atlas"
  "Open example.com and tell me its heading"`, `$V press Enter`, `$V wait complementary "Cloud computer" --timeout 240000` (a sleeping computer wakes first, and the side pane opens automatically in direct chats; if closed, click `$V click button "Toggle chat panel" --exact` and `$V click tab Browser --exact`, or `$V click button "Cloud computer" --exact` in legacy non-direct chats). Read the result through
  `session.history`, and capture the chat and Screen before sign-in.
- **Private login** (wording from source, not driven since). Ask to open a sign-in page that
  takes a password or code. Expect a Secure Form under the reply: the row `Opens a secure form`;
  `$V click button Open --exact` shows the panel (`Cancel`, `Submit`, and checkbox `Save to the
  Vault`, ticked, for a login the Vault can keep); the person types the values and presses
  `Submit`. For single sign-on, a passkey or a captcha Atlas couldn't pass, wait for
  `$V wait region "Atlas needs you to sign in" --timeout 240000`, then
  `$V click button "Take over" --exact --in "region:Atlas needs you to sign in"`, or
  `--in "complementary:Cloud computer"` once the Screen is
  open: a bare `--exact` matches both. `$V see "You're in control. Atlas waits until you hand back."`, and let
  the person enter credentials. Do not capture screenshots, inspect pixels, or automate protected
  fields while private control is held. Continue only after the person presses `I'm done` on the
  card or `Hand back` in the Screen (`Skip` declines the step); the card settles to `Cloud
  computer · Done · <instruction>` with `Open computer`. Confirm continuation and sign-in
  status without exposing secrets.
- **Passive viewing and teaching.** With EC2 stopped, open an earlier chat's `Cloud computer`
  entry. Confirm the entry says `Sleeping` and that the instance remains stopped, with no restore
  request. Check that the header has Take over and Teach a task, without
  an Atlas is working chip or a permanent teaching form below the display.
  `$V click button "Teach a task" --exact` starts recording at once and gives human control; the
  header then shows `Recording · m:ss`, `$V wait button "Stop recording" --exact` and `Discard
  recording`. Demonstrate a short public-page task, then `$V click button "Stop recording"
  --exact`: the chat shows `The recording is finished. Learn the task from it.` and Atlas's
  reply (the learned steps, the inputs, a dry run offered); `~/teach-sessions/` is empty again
  once it is done. `Discard recording` instead deletes the recording with no chat message, and
  the user keeps control: `Hand back` and `You're in control. Atlas waits until you hand back.`
  stay until they press Hand back, as after Discard. Driven on the scripted fixture
  2026-11-18, run `2026-11-18-14-36-23-18` (New chat, `Open example.com and tell me its heading`,
  then `Teach a task` and `Discard recording` in the Screen; `screen.endings` `held_by` stays
  `user`, `teaching.list` reads `cancelled`, `session.history` gains no message).
- **Sleep, wake and per-task control** (`cloud-sleep-seen`, `cloud-presence`, `cloud-wake`,
  `cloud-task-control`; *scripted*; driven 2026-11-11, run `2026-11-11-06-24-04-20`, all four
  cases pass, evidence `.verify/linux/2026-11-11-06-24-04-20/evidence/cloud/`). Start
  `infra/verify-linux/verify up --fixture productivity` (no binding, no AWS, no model key; `$V`
  below means that wrapper). The fixture runs the real machine broker (`atlas.machines.broker`) on a
  short Unix socket over a pretend fleet whose one machine is awake at start and takes about 5 s
  from a start to answering; the pretend cloud computer fails to connect while it is stopped.
  `$V fixture computer state` prints the broker's record (`broker.state`: running, pending,
  stopped), the machine (`starts`, `stops`), and what the engine last told each chat
  (`engine.told[<session>]`: `lifecycle`, `state`, `held_by`); it lags the engine's push by a
  moment, so read it again a second after a change.
  Each chat browses through a computerUse helper, so its reply holds only the helper's step and no
  card; direct chats toggle the Screen via `button "Toggle chat panel"` › `tab "Browser"` (while legacy non-direct chats show `button "Cloud computer"` with `Sleeping`, `Waking up…`, or `Awake`). With the
  Screen showing, its foot says the stage (`The cloud computer is sleeping`, `Starting the cloud
  computer…`, then `Browsing from the cloud`). The Screen opens by itself while the
  helper browses; once it is closed, or after `$V reload`, reopen it via `$V click button "Toggle chat panel" --exact` › `tab "Browser"` (or `button "Cloud computer"` in legacy chats), with no wake (`fixture computer state` keeps `starts` as it was; broker `fixture computer state` re-verified 2026-12-24, run `2026-12-24-17-04-23-35`). The
  chat's ask card is scripted too ([take_over_chat.py](../take_over_chat.py)): from `New chat`,
  `Read my open leads on Sales Navigator` (or `Read my saved accounts on Sales Navigator`, so a
  second ask can end another way) brings `Opening Sales Navigator.`, `Over to you on the Screen.`
  and region `Atlas needs you for a step only you can do`, its line `Sign in to Sales Navigator and
  approve the code on your phone, then hand back.`; `Take over` in it shows `You're in control`,
  and `I'm done` or `Skip` brings `Done: I read it.` and the settled line with `Open computer`.
  Its settled card keeps `human_control` from `RequestTakeOver` (`reason: "other"` → `purpose:
  "manual"`): titled `Atlas needs you for a step only you can do` with the instruction (`Sign in to
  Sales Navigator and approve the code on your phone, then hand back.`), not `Atlas needs you to
  sign in` with the helper's job (from source; driven 2026-11-16, runs `2026-11-16-18-15-50-20`
  and `2026-11-16-18-21-43-19`: the waiting card was 560 px wide, its preview 528 × 330, in the
  760 px column at 1280 × 800 and 1728 × 1080, when settling still fell back to `Atlas needs you
  to sign in` and the helper's job).
  Two chats browse, each on its own task: from Home, `$V fill textbox "Ask Atlas" "Open example.com
  and tell me its heading"`, `$V press Enter`; the reply is `Its heading is “Example Domain”.`, the
  Screen opens beside it, and the rail names the chat `Example.com heading` (chat A). Again from
  Home with `Open the IANA example domains page and tell me its heading`: `Its heading is “Example
  Domains”.`, rail `IANA example domains` (chat B). `fixture computer state` then lists both
  sessions with `lifecycle: ready`.
  - (a) **Sleep now is seen, no reload.** On chat A, `$V fixture computer sleep` (root's sleep, as
    the server's builder stops a machine; the engine's follow hears it once the stop went
    through). Without `reload`, the Screen's foot reads `$V see "The cloud computer is sleeping"`
    and the entry `Sleeping` (with the Screen hidden, the entry alone) (`$V screenshot
    cloud/sleep-seen`); `fixture computer state`: `broker.state` stopped, every
    session's `lifecycle` sleeping. Chat B, opened from the rail, says the same. `$V fixture
    computer idle` from awake does the same through the broker's idle sleep (one watch, the
    machine unused past the 5-minute grace). Driven: the foot changed 0.7 s after the command, no
    reload; idle sleep showed at +0.3 s.
  - (b) **Typing wakes it early; clearing and opening don't.** Asleep after (a), on chat A,
    `$V fill textbox "Message Atlas" "a"` without Enter: the desktop reports typing, the engine
    answers `woken`, and the foot reads `$V see "Starting the cloud computer…"`, then `Browsing
    from the cloud` within about 10 s (`$V screenshot cloud/presence-starting`, then
    `cloud/presence-ready`); `fixture computer state`: `machine.starts` 1. Clearing: wait over a
    minute after that report (the desktop sends one a minute, and the engine asks the broker at
    most once a minute, so a report inside it can't show anything), `$V fixture computer sleep`,
    then `$V fill textbox "Message Atlas" ""`: nothing starts (`fixture computer state` keeps
    `machine.state` stopped and `starts` 1 for 15 s, the foot stays on sleeping). Opening: still
    asleep, open chat B from the rail with its Screen showing and click into its message box:
    nothing starts. Driven: Starting… 0.5 s after the keystroke, ready by 6.3 s; clearing 82 s
    later and opening chat B each started nothing in 16 s.
  - (c) **A step's wake from sleep.** Asleep, from Home ask `Open example.net and tell me its
    heading`, a third chat (rail `Example.net heading`) that never used the computer, so typing in
    it wakes nothing. Two things start the machine as its run begins: the run's early wake, which
    reads browsing words in the request (`atlas/harness/early_wake.py`), and the step's own wake;
    the broker starts it once either way. The new chat's Screen reads `$V see "Starting the cloud
    computer…" --timeout 30000` (`$V screenshot cloud/step-starting`), then the reply `Its heading
    is “Example Domain”.` and `Browsing from the cloud`; `fixture computer state`: `starts` one
    more, `engine.starts_seen` one more, and chat A, opened from the rail, went Starting… then
    ready too. To repeat it, ask the same words again: each new chat takes the same rail name, so
    pick the newest with `--nth 0`. Driven: Starting… at +0.9 to 1.5 s, ready at about 7 to 9 s,
    the reply at 8 to 14 s, one start each time; once in four wakes the new chat's note read
    sleeping at +10.3 s after the engine had told it ready (tickets 19 and 22).
  - (d) **Per-task control.** Awake, on chat A with its Screen open: `$V click button "Take over"
    --exact --in "complementary:Cloud computer"`, `$V see "You're in control. Atlas waits until
    you hand back."` (`$V screenshot cloud/task-control-a`). Open chat B from the rail (send
    `Check it again` there if its Screen isn't showing): its foot doesn't read `You're in control`,
    `$V count button "Hand back" --exact --in "complementary:Cloud computer"` is 0 and `Take over`
    shows (`$V screenshot cloud/task-control-b`); a message there is browsed and answered while
    chat A is held. `fixture computer state`: chat A's `held_by` user, chat B's atlas. Back on
    chat A, `$V click button "Hand back" --exact --in "complementary:Cloud computer"`: `Take over`
    returns and chat A's `held_by` is atlas. `$V fixture evidence cloud/computer` keeps the pretend computer's
    requests (`cloud_computer_paths`: the `/browser/navigate`s, one `/screen/take-over` and one
    `/screen/hand-back`) with the model's.
- **Apps and wake.** Check recognizable app icons and dock launch behavior before real sign-in.
  With the designated broker's normal idle controls, request work again after observed sleep;
  capture waking/recovery and the completed result. Record any skipped UI path explicitly.
- **Route.** With the machine awake on a Screen, its foot ends `Browsing from the cloud`
  (`$V see "Browsing from the cloud"`). On Connectors switch `Route the cloud computer's browsing
  through this Mac` on ([Connectors](./connectors.md) `connectors-mac-route`): once this Mac's
  traffic line attaches, the Screen reads `Browsing from your Mac's connection` without a reload,
  and ask for a page that shows the visitor's address (say, "what IP address do sites see me
  from?"): it is this Mac's public address, not the cloud computer's. Switching it off returns
  the Screen to `Browsing from the cloud` at once. Capture both Screen states.
- **Fallback.** The switch stays on with this Device while its line is down. With it on, have a
  page opened while no Mac carries the route (a routine's or Atlas's own work running while the
  run's app is quit, or this Mac asleep): that page's step reads `Opened <title> (<url>). The
  user's Mac isn't connected, so browsing from the cloud.`, in the chat once the app is back and in
  `session.history`'s tool step. With the switch off, or the line attached, the step says nothing
  of the Mac.
- **Deletes while it is switched off** (`cloud-off-deletes`; *scripted*, Linux container, no
  binding, no AWS, no model key). `infra/verify-linux/verify up --fixture switched-off-computer`
  ([switched-off-computer-engine.py](../switched-off-computer-engine.py)) runs the real engine
  with a machine broker, as on the server, over two stand-ins: a broker on a short Unix socket
  that says the machine is sleeping (`status`), starting (`wake`, never ready), a priced machine
  (`usage`) and holds `follow` open; and a cloud computer address nothing holds
  (`10.255.255.1:8080`), so each request to it waits out its own connect timeout: a raw connect
  there waited 5.01 s in the container, where a closed local port is refused in 0.00 s
  (2026-11-18). Every request to it goes through a counting transport, and the engine's
  `session.delete`, Forget everything's store work and each chat it takes are timed where their
  callers look them up; `$V fixture evidence <path>` returns both (`contacts`, `engine_calls`),
  with the profile's chats, tasks and owed cleanups (`task_cleanup`, its `attempts`);
  `python3 .claude/skills/verify-atlas/switched-off-summary.py <that file>` reads them per call.
  `$V exec uv run python .claude/skills/verify-atlas/seed-finished-chats.py 40` seeds 40 chats
  (`Finished chat 01` to `40`), each with one completed task, so each delete owes the machine one
  cleanup. [switched-off-deletes.sh](../switched-off-deletes.sh) `<round> [chats] [deletes]`
  drives a whole round on a fresh run: seed, delete the newest chats from the rail
  (`click button "Finished chat 40" --exact --in navigation:Atlas --right`, `click menuitem
  Delete --exact`, `click button "Delete chat" --exact`, timed to `Chat deleted.`, then the row
  checked gone: the toast shows for about 3 s, so it is looked for first), then Settings › `Privacy` › `Forget everything` and confirm, timed to the dialog's
  `Forgetting` going and then to the engine's end, saving `evidence/switched-off/<round>-*`. Run
  each round on a fresh `up`, so no engine remembers an earlier round's failed contact, and
  `verify down` after. A branch without the scenario takes it by cherry-picking the commit that
  added it; the scenario touches only this skill's folder.
  Expected (driven 2026-11-18 on its branch, same fixture): the first call that
  can't reach the machine waits out one 3 s connect, and every delete and Forget everything after
  it touches the machine no more until it wakes.
  - Two deletes, then Forget everything (runs `2026-11-18-17-39-02-20`, `-17-39-51-20`): the
    first delete's `Chat deleted.` at 4.1 and 4.3 s, the engine's `session.delete` 3.0 s with
    one `/tasks/delete` that waits out its 3 s connect; the second's toast at 1.4 and 1.8 s,
    `session.delete` 0.0 s, no contact. Forget everything on the 38 chats left: the dialog ends
    at 2.5 and 2.1 s with `Forgotten: 38 chats.`, the engine's call 0.7 s, no contact, and 40
    cleanups owed, each with `attempts` 0.
  - Forget everything alone on 40 chats (runs `2026-11-18-17-12-02-20`, `-17-31-13-19`): the
    dialog ends at 10.3 and 4.5 s with `Forgotten: 40 chats.`, the engine's call 7.5 and 3.2 s
    with one contact (3.0 s), and 0 contacts in the 300 s after.
  - Forget everything past the window's 30 s (driven 2026-11-19): 30,000 chats
    (`switched-off-deletes.sh <round> 30000 0`; the seed takes about three minutes) make the
    engine's forget take 190 to 205 s, where 3,000 take 7.5 s. On main `5d07d39d8` the dialog
    ended at 30.9 and 31.0 s with `Atlas could not forget that. Nothing was deleted.` while the
    engine went on and left 0 chats (runs `2026-11-19-09-35-24-20`, `-09-43-19-20`), and a ping
    from another connection waited 240.7 s, the engine answering nothing while it forgot. Now
    the dialog reads `Forgetting` until the engine ends (`Forgotten: 30,000 chats.` at
    192.6 s) and pings are answered in under a second (run `2026-11-19-09-59-52-20`). With the
    window's socket dropped 10 s in (`fault drop`), or the window reloaded, pressing again joins
    the forget still going and ends with `Forgotten: 30,000 chats.`, one forget in the engine
    (run `2026-11-19-10-07-16-20`). A second
    press within ten minutes of an answer the window lost goes under the same request key and is
    answered with the first forget's result, deleting nothing new: seed again on a fresh `up`.

  Baseline on main `7ec591619`, before the fix, driven 2026-11-18 (rounds r1 to r3 with two
  deletes first, runs `2026-11-18-16-22-04-20`, `-16-27-02-20`, `-16-35-56-20`; f1 and f2
  Forget everything alone, `2026-11-18-16-31-22-19`, `-16-40-11-20`): each delete waits 5 s on
  the machine per cleanup it tries, and Forget everything outlasts the desktop's 30 s request
  limit.
  - A first delete: the row leaves the rail at 0.9 to 1.7 s (the session's row goes before the
    cleanup), `Chat deleted.` and the move to Home at 5.7 to 6.4 s; the engine's
    `session.delete` 5.0 s, one `/tasks/delete` that waits out its 5 s connect.
  - A second delete straight after: toast at 10.6 to 11.2 s, `session.delete` 10.0 s: its own
    cleanup and the first chat's, owed and due again, tried one after the other. The engine's
    upkeep pass retries owed cleanups beside it (more contacts in the same window), and
    `/tasks/stop` is tried once per run, then held until the machine wakes.
  - Forget everything: the dialog reads `Forgetting` (disabled), then at 30.8 to 32.5 s shows
    `Atlas could not forget that. Nothing was deleted.` with `Forget everything` enabled again,
    while the engine carries on and deletes every chat: `rep.forget`'s store work ends at 200.6
    to 201.6 s, 40 contacts at 5.0 s each, one after another (40 × 5 s = 200 s; after two
    deletes, 38 chats' cleanups and the 2 owed ones, which the first chat retries, 15 s). Its
    clock is fixed at the press, so a cleanup it already tried isn't due again inside it.
  - After it, the 40 cleanups stay owed, and the upkeep pass keeps trying them: `IDLE_SECONDS=300`
    on the round script (round f3, run `2026-11-18-16-45-28-20`) counted 50 contacts in the next
    304 s, 243 s of them waiting; the pilot run `2026-11-18-16-01-36-126`, 96 in 10 minutes.
- **Recordings owed a delete while it is switched off** (*scripted*, Linux container, same
  fixture). `$V exec uv run python .claude/skills/verify-atlas/seed-demonstrations.py 3` seeds
  three discarded demonstrations whose recording's delete is still owed, each in its own chat
  (`Discarded demo 1` to `3`); `--read` prints each one's state, whether its delete is owed and
  why. Wait two minutes, then `$V fixture evidence <path>` counts `/screen/teaching/delete`
  contacts. Expected (run `2026-11-19-09-45-57-20`): one contact that waits out
  its 3 s connect, still one by 180 s, and all three still owed for the machine's wake. Baseline on main
  `5d07d39d8` (run `2026-11-19-09-41-38-20`): 12 contacts in the first 121 s (110 s waiting),
  19 by 180 s, each a 10 s connect, every one of the three tried again on each pass.
- **A queue of cleanups after a wake** (`cloud-off-deletes`; *scripted*, Linux container, same
  fixture). `$V fixture wake [seconds]` switches the machine on: the broker says ready (its held
  `follow` too) and the cloud computer answers every request itself after `seconds` (0.3 unless
  given). Each contact in `fixture evidence` names the timed engine call it was made inside
  (`caller`, empty for the upkeep), each upkeep pass is timed (`upkeep pass`), and the evidence
  counts the Stops still owed (`task_revocations`) beside the cleanups.
  [switched-off-drain.sh](../switched-off-drain.sh) `<round> [chats] [seconds] [minutes]` runs
  Forget everything on `chats` seeded chats (each leaves a Stop and a cleanup owed), seeds three
  more, wakes the machine, deletes `Finished chat 03` from the rail, and reads the drain every
  10 s until neither is owed (`switched-off-summary.py --drain`). 0.3 s an answer reproduces
  production's pace: on main 1,520 queued cleanups took about 40 minutes on 2026-11-18,
  and here 47.
  - Expected (runs `2026-11-19-10-18-53-20`, `-11-11-50-20`; 1,520 chats): the
    upkeep sends 1,521 Stops and 1,513 cleanups 8 at a time, the last answered 234 and 233 s
    after the wake (13 a second), in 12 passes, the longest 10.5 s (5 s for Stops, 5 s for
    cleanups, then the 8 in flight answer). The chat deleted after the wake: `session.delete`
    0.3 s, 8 cleanups of its own sent at once.
  - Baseline on `c1866ad7c` (run `2026-11-19-10-23-43-20`, same fixture): one at a time, the last
    answered 2,829 s after the wake (1.1 a second), in 190 passes; the first held 468 s sending
    every owed Stop, then 8 cleanups a pass. The chat deleted after the wake: `session.delete`
    2.4 s, its 8 cleanups one after another.

**A Secure Form's fill that answers late** (`cloud-private-login`; scripted: real engine and UI,
no live-model judgment; `fixture_vault.py`'s `WORK_LOGIN` and `STATEMENTS`, on the pretend cloud
computer). The user's answer carries the work on only while the work still waits on its form
(`sign_in_answers.carry_on`, formal/sign_ins). Since commit `171ea6648`, `SecureFormPanel`
(`desktop/src/renderer/app/cards/SecureFormCard.tsx`) sets `busy = submit.busy || cancel.busy` and
blocks closing the dialog while busy, so pressing `Escape` (or clicking outside) while `Submit` is
held (`Filling…`, fields and `Cancel` disabled) is ignored and no longer closes the panel. To
exercise the late-fill engine checks while the fill stays held without hitting the guarded dialog
(from source, not re-driven since `171ea6648`), submit the waiting form over a separate background
`$V rpc secure_form.submit` call while keeping the UI panel closed. `up --fixture productivity`,
then:

- In a chat: `New chat`, `Message Atlas` `Sign in to Acme widgets so I can read my statements`,
  `Send`, `wait button Open`. `fixture hold-private-fill`, read the waiting form's `id` (`$V rpc
  secure_form.list '{"session_id": "<id>"}'`), and start `$V rpc secure_form.submit '{"form_id":
  "<id>", "values": {"username": "...", "password": "..."}}'` in a separate background shell so its
  socket stays open (driving `Open`, fill, `Submit` in the UI instead leaves the panel locked open
  with `Filling…`, disabled fields/`Cancel`, and ignores `press Escape`). Write `Use my work login
  instead` and `Send`: `see "with your work login"`, a second form. `fixture release-private-fill`.
  Expect the first form `Filled` and the second still `Open`; open it, fill and `Submit`: `see
  "Signed in with what you typed in “Sign in to Acme widgets with your work login”."`, and `rpc
  secure_form.list` has both `filled`. Before the fix the release carried the chat on with the
  first form's receipt (`Filled in the form.`, `Signed in with what you typed in “Sign in to Acme
  widgets”.`) and the second form's `Submit` ended it (`No longer needed`, state `ended`).
- A login card's work: `rpc routine.save` a routine named and instructed `Download the Acme widgets
  statements` (any schedule) and `rpc routine.run` it; Needs you › `Continue` on `Sign in to
  app.acme-widgets.example for Download the Acme widgets statements` leaves the row `Sign in to
  Acme widgets for the statements` with `Not now`, `Stop` and `Open`. `fixture hold-private-fill`,
  read the waiting form's `id` from `execution.list`, start `$V rpc secure_form.submit` for it in a
  separate background shell, and `$V reload` the window (only the window's socket reconnects,
  leaving the background fill held; driving `Open`, fill, `Submit` in the UI instead keeps the
  dialog locked open and ignores `press Escape`): the row reads `The fill outcome is unknown. The
  page may already hold what you typed.` and keeps `Not now`, `Stop` and `Open` (the form reads
  `uncertain` while its fill is held). Press `Stop` (`--exact --in "region:Sign in to Acme widgets
  for the statements"`): the row goes and Needs you reads `Nothing is stopping Atlas.`; then
  `fixture release-private-fill`. Expect `task.list` to stay `stopped` (`stop_requested` true), the
  form `filled`, and `fixture evidence` to hold no model request after the release (the count of
  `requests` unchanged, none told the receipt `Filled 2 of 2 fields`). Before the sign-ins fix the
  work went `ready`, then `completed`, its run told the receipt.
- **A login card's Stop while its form waits** (`cloud-private-login`). The same routine and
  `Continue`; press the row's `Stop` with nothing submitted: the row goes, Needs you reads `Nothing
  is stopping Atlas.`, `execution.list` has the card's task `stopped` and `needs_you` false, and
  `task.list` `stopped` with `stop_requested` true. Stop is `task.stop` on the form's task, not the
  card's Dismiss: `rpc routine.run` again leaves a new login card at once (a Dismiss would hold one
  off for a day). The stopped card's form still reads `waiting` in `execution.list`; a Submit on it
  would be refused, as its task no longer waits.

The late fill driven 2026-11-19 on Linux directly (Xvfb, no container; before commit `171ea6648`
guarded `Escape` mid-submit): before the sign-ins fix (its
`atlas/` change taken back) run `2026-11-19-07-01-09-9462`, after it run
`2026-11-19-07-03-36-13878`; evidence `sign-ins/before/*` and `sign-ins/after/*` (screens,
`chat-forms.json`, `card-task-after-release.json`, `card-after-release-model.json`). The login
card's Stop driven 2026-11-19 on Linux directly (Xvfb, no container), scripted: real engine and UI,
no live-model judgment: before it run `2026-11-19-08-04-40-1346` (the row offered `Not now` and
`Open` only, waiting and during the held fill), after it run `2026-11-19-08-10-02-3038` (both cases,
pressed); evidence `login-card-stop/*` (`form-waiting.png`, `form-filling.png` in both,
`after-stop.png`, `after-release.png`, `case1-*.json`, `case2-*.json`, `model-*-release.json`).

## Gotchas

- A Secure Form's fill lasts a second or two on the real cloud computer, too short to press into:
  `fixture hold-private-fill` holds the pretend computer's next private fill until `fixture
  release-private-fill` (which answers whether it was reached).
- Service keys stay in the private binding and run credentials; `down` removes the run profile.
- The productivity fixture's sleep and wake are the real broker's code over a pretend fleet; what it
  doesn't show: AWS's own start and stop times, hibernation and the recovery check after it (the
  pretend machine stops and starts afresh, its tasks' holders kept as the service's state files
  keep them), the watch's minute-by-minute idle count (`fixture computer idle` runs one watch),
  the broker's healing of a silent machine, the month's hours running out, and the live picture
  (the Screen has none). On the real service a finished chat's browser closes after a while, so
  its Screen may have nothing left to take over; the stand-in's never closes, which makes (d)
  easier here than on a real computer. The engine's presence answer (`woken`, `too_soon`, …) isn't shown in the
  app: read it with `$V rpc computer.presence '{"session_id": "<id>", "intent": "typing"}'` only
  as a second view, never in place of typing. A probe on 2026-11-11 (run
  `2026-11-11-06-17-08-20`, rpc only, no UI) saw each step at the engine: a browsing chat told
  ready, `fixture computer sleep` told it sleeping, a typing report answered `woken` and the stage
  went starting to ready in about 6 s, Take over on chat A left chat B's `held_by` atlas, and
  `fixture computer idle` stopped the machine.
- The route words show only while the machine is awake to browse (ready, waiting its turn or in
  the user's hands); a sleeping or starting machine's Screen says neither.
- A challenged page step names the route it was seen on (`Seen while browsing from the cloud.` or
  `Seen while browsing from the user's Mac's connection.`). The step tells Atlas to try a check or
  captcha itself, twice at most, and to ask for Take over only if it blocks required work.
- `cloud-route` and `cloud-route-fallback` were driven 2026-10-24 (run
  `2026-10-24-16-53-52-46052`, live model) against a **local** cloud computer instead of the
  designated one: `uv run cloud-computer serve --data-dir <dir> --key-hash-file <sha256 file>
  --headless --port 8795` from `cloud_computer/`, and a stand-in broker on a short Unix socket path
  (macOS refuses paths over 104 characters) answering `{"state": "ready"}` to `wake`/`status` and a
  priced `usage` (`pricing_configured: true`; without it every browse fails "Computer pricing is
  unavailable"). The `usage` answer also needs a non-empty `machine_id`, and `seconds` and
  `hour_usd`, or the engine rejects it. The binding names `http://127.0.0.1:8795`, its key and
  that socket. Headless, the
  Screen shows `This cloud computer has no screen to show.` but its foot still names the route.
- A cloud computer run in Docker (the rig `infra/cloud-computer/` builds) needs two sizes under
  `cloud_capabilities:` in the run profile's `config.yaml`: `project_bytes`, the project disk the container was given (e.g.
  `536870912`), and `free_bytes`, a reserve smaller than that disk (e.g. `67108864`). The engine's
  defaults (10 GiB and 1 GiB) fit the real machine, not the container. Without `project_bytes`
  every call fails "Storage capacity differs from the provisioned disk"; without `free_bytes`,
  "Cloud file storage reached its reserve" (`cloud_computer/cloud_computer/storage.py`).
- On one Mac both routes leave from the same address, so the page's echoed address can't tell them
  apart. Ask for a slow page (`https://httpbin.org/delay/8`) and sample `lsof -nP -iTCP@<its
  addresses>` every half second: the run's Electron holds the connection on the Mac route, the
  cloud computer's `python3` on the Cloud route. `/browsing-route` on the service (with its key)
  reads `mac` within seconds of the switch and `cloud` once the app quits.
- The fallback step was read with the app quit (kill the run's Electron; the driver has no quit):
  `session.history`'s step read `… Your Mac isn't connected, so browsing from the cloud.` (since
  reworded `… The user's Mac isn't connected, so browsing from the cloud.`, not driven since); seeing it
  in the chat once the app is back needs a relaunch the driver doesn't have yet. The route's
  refused private address is proved by the Docker conformance
  (`infra/cloud-computer/conformance/mac_route.py`).
- The conservative broker test estimate is not an AWS invoice. Record actual timing separately.
- A real sign-in requires the person's private interaction. Synthetic cookies alone do not prove it.
- Do not restart or update the cloud computer while the person is signing in.
- Driven 2026-10-17, live model, run `2026-10-17-09-13-38-87330`: requested example.com
  navigation/heading and live Screen; installed dock icons visible in
  `evidence/cloud-computer/example-success.png`. File creation/read-back also succeeded. Native
  follow-up exposed a stale prior-task Screen; rerun after the typed task/display fix is required.
  A driver Escape interrupted the native attempt. That run did not verify private sign-in,
  download or app-triggered sleep/wake. The user's eight-hour test is paused, with no schedule.
- Rebuilt run `2026-10-17-09-25-09-91715`: requested page, file creation/publication and Download
  verified (synthetic file saved in Downloads). Follow-up task clears the old browser metadata
  and switches Screen. Visual proof `evidence/cloud-computer/retained-editor.png` shows the
  native editor after reply completion with release `a0991f12f4ef`; normal release no longer
  closes it. The normal idle watcher reached EC2 stopped, and a new app request woke it and
  applied the required release before work (`restore=cold`). The prior app wake restored memory.
  Real authenticated sign-in/retention and manual dock launch remain pending human interaction.
- Run `2026-10-17-09-44-29-99837` reaches GitHub's protected sign-in refusal, switches Screen to
  that task without exposing the page to the model, and offers private Take over in chat
  "Sign in to GitHub privately". The user has been asked to sign in and explicitly Hand back.
  Do not capture Screen or inspect UI while that private step is pending. Keep the run open;
  finish login/retention proof and cleanup after the person hands back.
- Natural-language acceptance in that same run: new chat "HubSpot vs Pipedrive vs Zoho CRM
  pricing" asks for official CRM pricing and a downloadable Excel comparison without naming a
  browser, terminal or cloud computer. Atlas independently selects `OpenUrl` (then named `browser_navigate`) after its
  Excel skill/catalog reads. HubSpot and Zoho public pages are refused as protected input; Atlas
  asks for an unnecessary sign-in and produces no workbook. A normal follow-up correcting that
  public-page assumption is rejected while the task waits for sign-in. Evidence:
  `cloud-computer/crm-autonomy-blocked.aria.txt`, `crm-follow-up-state.aria.txt` and
  `crm-autonomy-failed.aria.txt`; public history confirms no terminal/artifact execution.
  The CRM task was stopped. GitHub's private hold remains separate. This is a failed end-to-end
  acceptance case; discovery passes, Excel production/quality is unverified.

- Follow-up live-model run `2026-10-17-10-14-13-11477` independently chose the cloud browser for
  the same natural-language CRM request and completed a real downloadable XLSX. Retained-byte
  inspection confirms pricing, five-person calculations, limits, sources and recommendation;
  actual Download saved the 10,353-byte detailed workbook. First workbook took ~15 minutes,
  final reply ~23: speed remains unaccepted. HubSpot is catalog list pricing, not verified lowest
  promotional pricing. After the Screen follow-up rebuild, historical Open leaves EC2 stopped
  and says Sleeping; header Teach Atlas opens the explicit goal dialog, with no permanent form
  or redundant working chip. Evidence: `cloud-computer/passive-open-live.aria.txt`,
  `teach-dialog-live.aria.txt`, `passive-header-live.png`. No real teaching recording or private
  login was performed in this follow-up; recording/finish/privacy controls have renderer tests.

- Same follow-up run: a natural example.com heading request wakes the test EC2 and returns the
  correct heading with service `restore=memory` (~139 seconds overall). A fresh IANA heading
  request while awake takes ~11 seconds and uses OpenUrl (then named browser_navigate). Public-page Take over then
  explicit Hand back succeeds; no capture during private control. Evidence:
  `cloud-computer/wake-follow-up-latest.aria.txt`, `warm-navigation-result.aria.txt`,
  `public-hand-back-result.aria.txt`. These single checks do not establish typical latency.

- Native desktop follow-up, same live run: `19d5002b` installed through normal idle sleep/wake,
  and a four-line checklist was saved/read back and left in real Mousepad. A separate Files
  request opened real Thunar; a Chrome request opened public example.com. Actual visuals:
  `cloud-computer/native-editor-expanded.png` and `native-chrome-expanded.png`. The Screen
  fills its pane with no right-side activity feed; Take over / Teach Atlas remain. Explicit
  public-page Hand back returned Take over (`native-handback-settled.aria.txt`). Installed
  HTTP conformance verified Alt+F4, real app classes and Terminal capture refusal. The first
  native icon check exposed a missing GTK SVG loader; provisioning and installed conformance
  now cover it. No private sign-in/recording or manual dock click is claimed by these checks.

- Final native-desktop release `d10a0caa` completed ordinary cold recovery, saved
  `Reviews/welcome.txt` and opened Thunar with rendered toolbar/folder icons. Actual final
  Screen: `cloud-computer/native-final-files-expanded.png`; completed task:
  `cloud-computer/native-final-result.png`. Installed service conformance passed SVG decoding,
  real Files/Editor classes, Alt+F4 and Terminal capture fences. The synthetic Files chat was
  deleted through the UI after capture to permit idle sleep. A failed test source staging had
  exposed an exhausted counter surviving cold boot; the root journal is now bounded by both
  operation and kernel boot ID, with isolated real root-CLI red/green proof. Full cloud-suite
  green is not claimed: separate CDP-start and navigation-deadline failures passed individually.

- Compact Screen correction in the same built-app run: normal Open shows a 16:10 display at
  the top and blank space where the removed logs were; Expand remains a fitted larger view,
  and Show the chat restores the compact shape. Actual proof: `compact-screen-actual.png`,
  `compact-screen-restored.png` and `compact-screen-actual.aria.txt` under cloud-computer/.
  The computer stayed EC2 stopped and reported Sleeping. Desktop checks passed3517 tests.

- Full-app acceptance 2026-10-18, live model and built Electron, run
  `2026-10-17-20-41-22-84627`, designated disposable CRM computer: public navigation and current
  Screen, explicit public-page Take over/Hand back, goal-only Teach Atlas, synthetic standalone
  HTML dashboard publication/real Download/visual preview, and retained Mousepad checklist all
  passed. Normal short-idle controls reached stopped; historical Open showed Sleeping and did
  not wake EC2; a fresh IANA request woke it and completed with `restore=memory`. Evidence:
  `cloud/public-screen.png`, `dashboard-preview.png`, `native-editor-retained.png`,
  `passive-sleeping.png`, `wake-result.png` plus history/task/recovery reads. Initial 120-second
  update waits were insufficient; final 240-second wake wait completed. Manual dock clicking,
  private sign-in/retention and teaching recording remain human-only acceptance. An explicit
  request for Atlas itself to click Files could not observe the browser desktop and ended on
  an answer card; no `Computer` click (then `computer_action`) occurred, so that path is not marked verified. All owned runs, broker/tunnel and
  release adapter were stopped; the test computer and coordinator were restored to stopped.
- Scoped live AWS pass 2026-10-26, run `2026-10-26-10-23-51-34516`: actual public browser
  navigation/Screen, Google Docs routing to private sign-in without native substitution,
  four-app dock and native Editor appearance, downloadable DOCX/PDF generation/verification
  and real Download, idle hibernation/wake (`restore=memory`), and retained-file continuation
  after a prepared ordinary EC2 stop. The first continuation attempt recreated content instead
  of restoring it; corrected prompt guidance then published before waiting and copied the exact
  published version on Continue. Final bytes were independently checked and Editor observed.
  The late recovery endpoint reported `restore=unknown`; the cold path is established by the
  actual ordinary stop rather than a `restore=cold` assertion. Native Office observation failed
  on the pre-feature baseline too and remains open; headless conversion passed. Owned compute/disks and
  local transports were removed, the shared coordinator restored, and the run stopped.
- Not driven yet: the chat's `Cloud computer` entry (its stages, lit while a helper browses,
  reopening the Screen after Close and after a reload), and the window's own focus (no window manager in the Linux
  container); a real private sign-in and its retention, Chrome coming forward after its dock click, a helper's
  sign-in card, `Show the Screen` on a meeting or paused card's page, a paused card's `Take over`
  and Task details' `Sign in for task`; the ask card's `Take over`, then `I'm done` and `Skip`, and
  its settled line; the Secure Form's row, panel and `Save to the Vault`; a routine's login card on
  Needs you;
  a connected password manager in a chat, `EnterSignInCode`, command-line logins, a captcha tried
  twice, and one home folder kept across chats. Each needs `up --cloud-binding <private-json>` on
  the designated computer with the model key, and a private sign-in needs the person at the
  keyboard. The 2026-10-25 pass drove none of this file. Not driven 2026-11-03 or 2026-11-07
  either (no private binding): the ask card, Secure Form, teaching and fallback wording above is
  written from source; only the fixture's routine Take over and Hand back were driven. Public teaching and Terminal/Files/Editor dock clicks were driven in the
  recording-first pass below; the 2026-10-26 runs below stand as history.

## Combined newer-main verification, 2026-10-26

Run `2026-10-26-12-39-48-38611`: real built desktop/engine, live gpt-6-luna, isolated AWS
without an instance role or metadata. Reconciled service `03de190a2` has the same runtime trees
as source `ea9d389ef`. Public example/IANA/Python browsing and the visible Chrome Screen, passive
sleep viewing, real memory hibernation, ordinary-stop retained-file continuation, actual file
downloads and Editor/dock were driven. Two concurrent task browsers and stale-epoch refusal were
checked through the actual cloud service HTTP boundary. The first browser task recovered from
a transient navigation HTTP 500; it is not a first-attempt latency pass. No real sign-in,
teaching recording, Mac route/fallback or Ubuntu native Office acceptance is claimed. The app
profile was deleted and owned AWS resources/transport cleaned up; shared infrastructure was
restored.

## Recording-first teaching and saved accounts

Teaching is now one press: `Teach a task` records, `Stop recording` (or the ten minutes running
out) shows `Recording ended · Atlas learns from it once it's free`, and Atlas learns the task in
the chat. Finish, the skill preview, Edit instructions, Save, Test skill, Preview only and Teach
another task no longer exist (from source, not driven since); the 2026-10-26 runs below drove that
older flow and stand as history.

For credential-free public pages only, the driver can operate the actual noVNC canvas after
Take over or explicit teaching: `screen-input click <x> <y> --public-screen` uses fractions of
the visible canvas. `screen-input press Control+l --public-screen` and `screen-input type
"<public text>" --public-screen` send real keyboard events through the view. Never use these
commands for private data or credentials. Choose coordinates from a public Screen screenshot,
wait for each app to settle, then verify its visible result. A launch-socket request is not a dock click.

Saved sign-ins: a site the user signs in to during Take over is signed in for every task that
starts after Hand back; nothing asks which account. Real retention requires the user's private
sign-in and explicit Hand back; synthetic cookies alone are insufficient.

Run `2026-10-26-15-19-44-25759`, live gpt-6-luna, rebuilt app after `fbea7a65a`, isolated AWS:
cloud-teaching passed blank-goal recording, Finish, generated Markdown preview, Save without
automatic execution, retained human control and a separately requested safe test. Actual public
Python tutorial navigation, search and the correct section heading establish that test's result;
browser find-bar highlighting remains unverified. The earlier run exercised instruction editing.
Actual Screen dock clicks established Terminal, Files and Editor; the Chrome-click image was
too early in that pass. Repetition in the cleanup run below still left Editor visible, so
Chrome foreground behavior remains failed acceptance. Authenticated retention is pending private
user login. Installed dock notice
conformance needs rerun after fixing its dismissal.

Run `2026-10-26-15-47-05-31578` verified the subsequent copy cleanup on isolated AWS with the
live model and rebuilt app: a blank-goal demonstration finishes and saves, and Test skill alone reveals the optional form with Preview only selected.
No test starts on Save. The public run was stopped and deleted; the original private GitHub
handoff remains open and unobserved. This is UI acceptance, not authenticated-retention proof.

Run `2026-10-26-15-19-44-25759`, isolated AWS release 64d5582c9: user-confirmed GitHub sign-in
survived an earlier refresh. Guided private account confirmation and Hand back exposed a lost
CDP current-target HTTP 500, fixed by existing-target-only private attachment. The first
successful handback then exposed full-snapshot session drift; the GitHub-only login-cookie
comparison preserves refusal for actual credential/marker/scope changes. The previously refused
handback and two complete repeated Take over/Hand back UI cycles now pass without reconfirmation
or page input, with independent control-holder reads. No private pixels were captured. The
user's refreshed authenticated status after the latest restart is still pending. This does not
establish generic site-renewal support or fix the existing Chrome dock foreground gap.

Current card progress was driven in the built app on 2026-10-27, run
`2026-10-26-15-19-44-25759`: older cards agreed on Starting and Atlas is working during a new
public Python-docs task. The preview was closed for chat-only evidence. Focused renderer checks
cover current verification, private control and resumed progress after Hand back.
