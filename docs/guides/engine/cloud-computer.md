# The cloud computer, from the engine

How the engine reaches the user's cloud computer: paying at a checkout, filling private values, the client's modules, sleep and wake through the machine broker, early wake, computer costs, owed Stops, the user's time zone on each request, command receipts and redelivery, fresh connections and phase timings. Moved from `atlas/AGENTS.md`. A code path in it that doesn't start at the repo root (`store/vault.py`, `api/rounds.py`) is under `atlas/`.

- Atlas's Chrome: on a Self-hosted Atlas with no cloud computer, `cloud_computer_from_config()`
  returns the same client for Atlas's Chrome (`browsing_place.where_atlas_browses()`), with no waker. Its
  service answers only the browser, a parked page, the user's take-over and hand-back and the
  task's claim (`/browser/*`, `/parked/*`, `/screen/take-over`, `/screen/hand-back`, `/tasks/*`)
  and refuses the rest with 403, so engine code that reaches a cloud computer's commands, files,
  repositories, feeds, coding jobs, recordings, teaching or Screen stream asks for a whole one:
  `whole_cloud_computer(client)` (None for Atlas's Chrome) or `ask_whole_cloud_computer`, which
  refuses in words without sending. `ask_cloud_computer` sets the storage policy and moves the
  home folder in only on a whole cloud computer. `screen.open` refuses with Atlas's Chrome (it has
  no Screen to stream; `screen.show` shows its browser in its own window for the user to watch,
  Atlas keeping it, and Take over gives it to them there), and `computer.update` and
  `screen.state` carry `browser: "atlas_chrome"` for the desktop (`screen.state` also says
  whether the window of `task_id`, else the chat's current task, is open, `shown`, from
  `/screen/control`)
  (`tests/api/test_atlas_chrome.py` records what the engine asks it). The user closing the shown
  window hands the task back on the service; the engine's `closed_windows` loop
  (`screen_control.hand_back_closed_windows`, every second while a chat's hand-over holds) reads
  `/screen/control`, and once Atlas holds it again, with no Take over or Hand back of that chat's
  under way as it asked or begun since (`CloudComputer.closed_by_the_user`, counted in
  `cloud_computer_screen.Presses`, so neither an engine restart nor a service that lost its data
  strands it), and the hand-over still holds, ends it as a closed Screen
  does: the waiting ask's ending (kept under the Take over call, or a helper's task id), the chat
  carried on, its windows told. Until then `screen.state` still says the user holds it. A Take
  over whose answer was lost (`NoAnswer`) asks the service who holds the browser, up to four times a
  second apart (`cloud_computer_screen.user_holds`), and records the hand-over if the user does;
  a Secure Form's Do it on the screen does the same, on a cloud computer too. With Atlas's Chrome
  the stage, a step's busy refusal and the working line name Atlas's browser
  (`computer_updates._ATLAS_CHROME_TEXT`, `cloud_computer_turns`, `status_line`'s
  `in_its_browser`).
- Paying at a checkout: `CloudComputer.fill_and_pay(card, pay_button=, evidence=, asker=)` sends a
  `OneTimeCard` (`atlas.integrations.cloud_computer_checkout`: memory only, its text masked to the
  last four digits, no JSON, pickled or copied form) in the one fill-and-pay request body and
  answers a `CheckoutResult` (confirmed, declined, unknown, take_over); `NoAnswer` means the card
  may have been charged. The fake cloud computer answers `fake.checkout` when a test scripts it
  (and waits at `fake.checkout_hold`). Link hands the engine its one-time card through
  `connections.link_spend.one_time_card`, Ramp its Agent Card through `integrations.ramp.agent_card`
  (each parsed straight into a `OneTimeCard`; never data, a log line or an error's words);
  `approvals.checkouts.pay` pays with it once, for `approvals.link_purchases` (after the user's
  Allow in Link) and `approvals.ramp_purchases` (after the user's Approve).

- Filling private values (a saved password, a Secure Form code): `CloudComputer.private.fill(fields,
  origin=, asker=, submit_after_fill=)` sends each `PrivateFieldFill` (an id, a `PrivateValue`, its
  kind, the Secure Form's `FieldKind`, and one target: `ref`, `selector` or `label`) in the one
  fill-private request body and answers a `PrivateFillReceipt`: per field filled, refused (the
  service's reason and words: a password typed only into a password field, no other secret into a
  search box or text area) or missing, and whether Enter was pressed (`submit_after_fill` takes a
  single `otp` field only). A `PrivateValue` (`atlas.integrations.cloud_computer_private_fill`)
  lives in memory only: its text shows nothing of it, and it has no JSON, pickled or copied form.
  `NoAnswer` means values may be typed. The fake cloud computer answers `fake.private_fill` when a
  test scripts it, and every field filled otherwise.

- `integrations/cloud_computer.py` owns cloud operations and execution fences;
  `cloud_computer_http.py` owns authenticated client setup and bounded HTTP delivery;
  `cloud_computer_types.py` owns transport values and response decoding.

- A Self-hosted Atlas has no broker: `atlas cloud-computer docker` (`atlas/cloud_computer_docker.py`)
  runs the same machine in Docker on the user's computer and gives the profile its address and key,
  so `CloudComputer` has no waker and calls it directly
  (`docs/adr/2026-11-28-a-self-hosted-atlas-runs-its-cloud-computer-in-docker.md`).
- On the server a cloud computer sleeps when idle: `CloudComputer(waker=)` asks the machine broker
  (`atlas.integrations.machine_broker`, its Unix socket at `paths.MACHINE_BROKER_SOCKET`) to wake
  it before a request, and the orb hears starting, then ready, or why it can't wake. Tests use the
  fake's broker (`tests/fakes/fake_machine_broker.py`). Early wake: as a run begins,
  `harness/early_wake.py` guesses without a model call whether it needs the cloud computer and
  calls `CloudComputer.wake_soon(reason)`, one broker wake in the background through the same
  pricing and hours gate (`MachineWake.ahead`), never raising; a start it sets off is told to
  the run's session and every session told before, stage by stage from the broker's status
  until it is ready or can't wake (`MachineWake._follow`); the
  broker logs the reason, a fixed label, as it starts the machine. A machine the broker put to
  sleep idle boots still holding that sleep (the service keeps it on its disk) until a wake
  releases it, and a status read meanwhile says sleeping: the early wake releases its own start
  with one more wake, and a status read while a wake of the engine's follows a start (a Screen
  opening) says that start's stage, so no window goes Starting, Sleeping, Ready. A sleep the broker decides
  itself (idle, or at the month's hours) reaches the engine as it is decided: the engine's own
  work keeps one `follow` asked of the broker (`CloudComputer.follow_broker`, the
  `computer_stages` loop), answered once the stop went through with the stage a status read then
  gives and a stamp the next ask names (a stage decided between asks is answered at once), and
  every session told before hears it (`SessionUpdates.heard`); the next step's wake goes
  sleeping, then starting. A broken line is logged once, then dialled again quietly. Admission reports unavailable, timed-out
  or incompatible usage separately from unconfigured pricing; invalid/nonfinite/negative usage
  never reaches accounting or dispatch. Cost-only reads retain unavailable-as-None behavior.
  Admission is rechecked before the wake cache; uncertain dispatched actions are never retried.
  A family using the computer holds a 20-minute window of its cost (`store.computer_costs`), which
  only accounts: the machine's awake seconds are shared among the windows in use, and a window
  that closes pauses nothing. Only the month's hours used (`out_of_hours`) pause work using the
  computer, never a run mid-step (`task_suspension.suspend_family`): work
  between turns at once, a run mid-turn before its next model call (`stops_at_its_turn`), work
  held aside not at all. An app's usage limit (YouTube's quota, a research app's units) pauses
  the run it refused the same way, as the `quota` wait, with its own words on the paused card.
  The broker itself is `atlas.machines`,
  run by root as `atlas machines`: standalone, and never imported by the engine
  (`[tool.importlinter]`); in it only `atlas.machines.aws` touches boto3 (outside it,
  `atlas.builder.telling` sends the builder's email through SES). Its tests (`tests/machines/`)
  drive `Broker.answer` with a pretend fleet (`tests/fakes/pretend_fleet.py`), never a pretend
  AWS. Idle shutdown rechecks and closes service admission before EC2 stop; per-Profile wake/stop
  serialize and persist pending stop intent. The client wakes/retries once only for an explicit
  pre-dispatch `Atlas-Machine-State: sleeping` refusal; unknown dispatched effects never replay.
  A call that never wakes the machine, an owed Stop, a deleted task's cleanup, or following,
  publishing or deleting a demonstration's recording (publishing and deleting keep a
  step's 75 s for the encoder, which the machine gives 10 s to close the file), waits for a wake untried: once one can't connect to a machine the broker wakes, later ones raise `Asleep`
  without touching the network, so a Forget everything on a stopped machine waits on one 3 s
  connect, not 5 s per task. Any word from the broker that the machine is ready releases that
  hold (`MachineWake.when_woken`): a step's wake, the early wake's start reaching ready, or the
  broker's line saying ready; so does any answer from the machine itself (`http_client`'s
  `machine_answered`), so a blip on an awake machine holds nothing past its next heartbeat or step; a
  connect that fails after a wake began holds nothing. Waiting
  counts as no try (`api.task_cleanup.retry_revocations` and `retry_cleanup`). Once it is
  awake, the queues drain with the upkeep pass (`UPKEEP_EVERY`, 10 s): the owed Stops due, then
  the cleanups, each 8 at a time, the next as one answers, none started once 5 s of the pass
  have gone apiece on the upkeep's clock (`task_cleanup.Budget`, `PASS_BUDGET`); the ones in
  flight then run past it, up to one more answer each. So a reset's queues (a Stop and a cleanup
  per task) drain in minutes without holding up the pass's renewals; an error other
  than the machine's (the database held by another writer) stops the queue's other sends before
  it reaches the pass, so none goes on outside it. A delete of the user's own sends at most 8 cleanups, at once. Without a broker, a cleanup that can't connect counts a
  try and waits longer each time, and an owed Stop that can't connect is skipped uncounted and
  tried again each pass. A cleanup that fails otherwise waits longer each time. An owed Stop
  (`task_revocations`) is never sent
  forever, since each counts as use and keeps the machine awake: one
  the machine refuses (a 4xx but 408 and 429) is given up at once, one that fails otherwise after
  five tries 5 to 60 s apart (`task_revocation_tries`); the machine's 90 s claim lapses by itself.
  See `docs/adr/2026-10-12-idle-sleep-closes-cloud-admission-before-ec2-stop.md`. Opt-in hibernation adds
  persisted operation identity and an OS workload fence. `cloud_computer_wake.py` admits work
  only after required-release and current Task reconciliation; `Using` binds that
  authority to the Profile database. Passive broker status never starts EC2. Private Take over
  remains independent of ready events; uncertain actions never replay.
  See `docs/adr/2026-10-16-ec2-cloud-computers-preserve-running-state-during-idle-sleep.md`.

- Every request `CloudComputer` sends names the user's time zone as the profile knows it then
  (`config.rep_timezone()`, read fresh each request) in `Atlas-Rep-Timezone`, so the Chrome, <!-- allow-word: rep -->
  commands and apps the cloud computer starts keep the user's clock; no header while it is
  unknown. Nothing wakes the computer just to tell it a new zone: the next request carries it.

Cloud command status is a retained-artifact read without claiming execution; release and Stop do
not erase its receipt, while task/epoch/deletion and machine reconciliation remain enforced.
Cloud HTTP response time has a total deadline after wake, turn refusal waits stop after two
minutes, and managed delivery plus receipt polling share the command limit plus one transport
allowance. After a lost managed-start reply, redeliver its exact identity/owner/epoch
request once: the server persists before launch and returns the existing receipt. Unknown
receipts remain unknown; unmanaged commands and ordinary UI actions never redeliver. See
`docs/adr/2026-10-20-managed-command-delivery-keeps-one-identity.md`.
Unknown outcomes retain their command identity and are never restarted automatically.

The engine works with cloud computers from Atlas 0.1.10, the first public release, on
(`versions.OLDEST_SUPPORTED`, checked by `refuse_older` in `integrations/cloud_computer_http.py`):
an answer whose `wire.json` version header names an older release raises CloudComputerError, which
the user and the model both read word for word: it names the release and says to restart the cloud
computer, or on a Self-hosted Atlas to run the installer again. One naming no version is from 0.1.10
or before and is let in, so the floor turns a cloud computer away only from the release after
0.1.10 on.

Cloud-computer HTTP requests use fresh connections: a server idle-close race must not lose
non-idempotent input on a reused socket. This adds connection setup to each request and does
not replay browser input or remove unknown-outcome reconciliation.

Terminal HTTP5xx replies do not establish an execution outcome. Managed starts may redeliver
one identical identity within the same deadline. Once a managed receipt says running, transient
read loss or a temporarily unreachable service permits rereading that same receipt within the
original deadline; it never dispatches another command. Explicit unknown receipts, exhausted
deadlines and failed unmanaged runs retain uncertainty. Key/control/execution and pre-dispatch
claim refusals remain immediate ordinary refusals.

Cloud work emits value-free phase timings from cloud_computer_timings: admission, readiness,
dispatch, whole browser tool and artifact publication. Durations use a monotonic clock, session
identities are hashed and payloads/URLs/credentials/exception text are excluded. Returned/raised
measures the phase boundary, not verified completion. Nested phases overlap; do not add them.
`scripts/cloud_computer_profile.py --log <engine-log>` reports counts, failures, median, nearest-rank
p95 and maximum from these fields only. Live comparison also needs matched workflows and verified
outputs, model/call/cost measurements and build/config identities.
