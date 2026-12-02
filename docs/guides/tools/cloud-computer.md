# The cloud computer

The cloud computer's browser, Shell and screen tools, and the browser's inputs, downloads, dialogs, page files, regions and diagnostics. Moved from `atlas/tools/AGENTS.md`.

- Which tools Atlas's Chrome is offered: every tool whose calls reach only the browser, the
  user's take-over and the task's claim registers with `check_fn=browser_configured` (the
  browser tools of `cloud_computer.py` but AttachFileToElement, the `browser_*` modules but
  ListDownloads and FetchPageFile, FillVaultLogin, FillSentValue, EnterSignInCode,
  RequestUserForm and its remap, the login card's two tools and RequestCardPurchase), as does the
  computerUse Subagent; the rest stay on `cloud_computer_configured`: Shell's waits, Computer, the
  files a page takes or gives, copies, recordings, RequestSecret (its secrets are for commands),
  the password managers (Atlas's Chrome loads no extensions) and coding jobs
  (`tests/tools/test_atlas_chrome_tools.py` lists both).
- `cloud_computer.py` owns the user's cloud-computer browser tool handlers and registration, one
  spec per tool (`_Tool`: its schema, handler, step words, place on the screen, card, Status
  kind, gates and run counts); `cloud_computer_schemas.py` owns their descriptions, argument
  schemas and advertised limits, each schema named for its tool (`OPEN_URL`). A cloud-computer
  tool's card is declared with it; `computer_cards.py` holds the parts those cards share and a
  native app input's card.
  `shell.py` owns Grok Bot's `Shell` and `AwaitShell`, Grok Bot's words with box made cloud
  computer. `Shell` (always listed; with no cloud computer and no `machineId` it says what to do
  instead, before any scope check: `action_context.with_live_evidence` refuses a cloud computer
  action that has no cloud computer to inspect, in the same words) runs a command in the task's folder, or `cd` first into its `working_directory`, for
  files and data, and blocks the call for `block_until_ms` (30 s by default, 780,000 ms at most;
  the cloud computer kills a command at its 3,600 s limit; output over 12,000 characters comes
  back as its start and end, saved whole; Stop also kills the session's commands there). A
  command still running when its block runs out, or started with `block_until_ms` 0 (which
  answers its first output), answers its `shell_id` and carries on in the background, followed
  from then on (`store/background_commands.py`, read by `api/command_notices.py` on the cloud
  upkeep pass only while the machine is awake, never waking it; one whose start went unanswered
  is followed too, as it may have started): its run is told, from the command's saved receipt,
  when it ends and the first line holding its `watch` (plain text in any case, `|` between
  alternatives; never a pattern, so no output can make the service's matching slow), as news on
  the newest tool result while the run works, or in the Task note of the run woken for it
  (`harness/command_news.py`); a run that answers first leaves its task waiting
  `background-command` (one that failed or was stopped doesn't, and a task that ended is no
  longer followed). `AwaitShell` reads one by its `shell_id` until it ends, its output matches
  `pattern` (a regular expression) or `block_until_ms` runs out (30 s by default, 119 minutes at
  most), stops it first with Atlas's `stop`, or without a `shell_id` just waits; what the run
  read itself counts as told; the user's Stop drops the rest. Every command of every task
  (chat, routine, Subagent, any trigger) sees the user's
  CLI logins (`gh`, `glab`, `npm`; `cloud_computer/cli_logins.py`). The floor refuses a command
  that deletes or changes who has access through those logins (`floor.command_clear`), checked
  before Auto Review in `auto_review_gate.as_it_runs`. The description has Atlas
  start a login itself in the background, open the approval page and hand over with
  `RequestTakeOver` for the code, password, 2FA or approval, and keeps the login to reads and
  work the user asked for directly, never around an action Atlas's own tools refused (the
  `using-github` skill says the same for GitHub writes). Every command also gets the user's
  saved Secrets (`saved_secrets`), including `RunSkillHelper`.
  `coding_agent.py` owns `CodingAgent`, Grok Bot's `CloudAgent` with Cursor made a coding job
  (namespace `cloud-computer`, looked up when needed; offered with no cloud computer too, its
  jobs then on the user's Mac). Its actions are one table (`_ACTIONS`: what runs each, what the
  model is told, whether Auto Review checks it), round-2 decision 2: `launch` (a `prompt`, a
  `repo` the user picked, owner/name, any other refused with the AskToConnect call to make once,
  or `new_repo`; an optional `title`, `starting_ref` (the branch it starts from and its pull
  request goes back to), `model` (only one `models` lists for that coding agent; on the cloud
  computer only), `secret_names` (the user's saved secrets set for every run of an Atlas coding
  agent's job on the cloud computer, names kept, values never; a GitHub token refused), and
  `draft` for the pull request; which coding agent and where is `coding_agent_choice.py`, below;
  the checkout is `coding_repositories.py`) answers the job's id at once and is
  followed as a background command is (`store/coding_jobs.py`, wait `coding-job`, the end in the
  Task note); `list` this chat's jobs (launched or adopted) or every job (`scope` all), archived
  ones only with `include_archived`, `limit` 20, each with who started it; `find_by_pr`, `models`,
  `repositories` (the picked ones, searchable, 100 a page), `places` (the cloud computer and each
  Mac with Commands on, awake or not) and `list_artifacts` are reads (`coding_job_reads.py`);
  `rename`, `archive`, `unarchive`, `watch` (told once when a job this chat didn't launch ends its
  run; `confirm` adopts it, told of each later run) and `unwatch` change only how Atlas keeps a job
  (`coding_job_upkeep.py`, `coding_job_watches`); `delete` (only with `confirm` after the user's
  yes in a question card) stops it and removes its folder on the cloud computer, its row kept for
  the Trail; `publish_repository` makes a new project's Repository with the name and visibility
  the user picked and pushes its history as `main`
  (`docs/adr/2026-11-12-a-new-project-is-published-only-on-the-users-answer.md`). Any job can be
  read; acting on one this chat didn't launch or adopt needs `confirm`. `get` one job's state from
  its receipt (read as its launching task, without claiming it), with its change counts once read
  (none on the Mac until its end); `dump` writes its full transcript to
  `~/coding-jobs/<job id>.transcript.jsonl` on the cloud computer (a job that ended has it
  written already, its path in the wake and in `get`); `reply` sends it more work by `mode`:
  queued after its current turn, steered into the running turn, or interrupting it (Grok Bot's
  legacy `interrupt` too). A job's end tells its change counts, its artifacts, a question the
  coding agent ended its turn on (`Question for the user:`, which every brief asks for; the run
  asks it in a question card), who started a watched job's run, and Grok Bot's runaway notice once
  20 runs in a row were started by no chat (`harness/coding_job_news.py`). A reply to a job whose turn ended
  mints a fresh relay token (for Atlas's coding agent's jobs only) and makes the job the replying
  task's (`from_task_id` on the cloud
  computer, `coding_jobs.followed_up` here): that run waits on it and is woken with the
  follow-up's result, which replaces the end kept before, and the server pushes again and updates
  the same pull request. `images` and `files` on a launch or reply are files on the cloud computer
  (paths or Grok Bot's `{"url": "file://…"}`), or a file the user sent in the chat or Atlas made
  (`{message_file_id}`, `{published_id}`), which the launch copies into `~/uploads/` first
  (`coding_attachments.py`), as Grok Bot's chat files are on its box already; the cloud computer
  checks each against Grok Bot's limits and copies it into the job's repository under `uploads/`; a refusal comes back as the tool's
  error with nothing started. `launch` and `reply` are Auto Reviewed (`AsItRuns`), more strictly
  in work nobody asked for. Chat, a routine's run (not a brief's), a
  Wake-up and the Coordinator have it; no Subagent type does (`subagent_types._HANDS_OFF_CODE`).
  A job's folder is the job's: the action decision refuses any call with a path, at any depth of
  its arguments, in the home folder's `coding-jobs/` on either machine (a command or its working
  folder, a file tool's path, a copy's source), before anything runs, saying to go by the job with
  `get`, `list_artifacts` and `reply`, or, for a Subagent, which has no CodingAgent, to say in its
  report what it needed (`coding_job_folders.py`; Grok Bot's "looking as well as writing").
  A job's file handed on as it is stays open: attached in SendToUser, or in any argument its tool
  declares `hands_on` where it registers (an email, Slack, text or external message's
  `attachments`, UploadFile's `from`, AttachFileToElement's `path`/`paths`, Task's
  `file_attachments`; registering a tool that takes `attachments` or `file_attachments` without
  declaring it fails), and such a call then goes through the rest of the action decision as any
  file does. CodingAgent's own calls stay open, and so does the transcript `dump` hands over, to
  Read and SearchFiles alone (a command on it is refused).
  Each job is a Trail record (`store/trail_coding_jobs.py`), not a reviewed receipt; the pull
  request it opened with no card is a Result of its own on Home's Today's output, tagged Answer.
  A job done
  in a picked Repository has its Work branch pushed and its pull request opened by the server
  with no card, the launch's review being its check (`connections/coding_job_github.py`); `get`
  answers its `pr_url`, or `not_pushed` saying why nothing was. The screenshots and recordings the
  coding agent saved in its repository's `atlas-artifacts/` and named in its summary come back as
  the result's `artifacts` (cloud computer paths, in the run's wake to attach), and the server
  links them in the pull request's description: each read from the cloud computer, kept as a file
  of the job's chat shown on no reply, and shared by a link that ends in 90 days at the server's
  public address (`connections/coding_job_artifacts.py`), as Cursor's artifacts are cursor.com
  links in its pull requests.
  `coding_agent_choice.py` picks the coding agent: the launch's `agent`, else the user's default
  (`store/coding_agent_choices.py`: Atlas's coding agent until `choose` with `default: true`
  makes their own the default, "always use my Claude Code" or "always use my Codex"; a launch
  naming an agent changes nothing). The user's own Claude Code and Codex are each off until
  config.yaml's `coding_agents:` switches it on (`config_coding_agents.users_coding_agents_on`, off until a legal
  OK, `docs/adr/2026-11-13-the-users-own-coding-agents-are-off-until-a-legal-ok.md`):
  `CodingAgent`'s description and parameters are built from the switches when a session pins its
  tools (`register(..., in_toolset=)`; a switch is part of `prompt.prompt_version`, so every
  session pins again at its next run), so one switched off is never named and `choose`, `models` and
  `sign_in` are offered only for one on; `agent` has no enum, so a launch, follow-up, `choose`,
  `models` or `sign_in` naming one off gets `switched_off`'s words (theirs isn't available in
  Atlas yet; Atlas's coding agent can do the job), and a default chosen while it was on is Atlas's
  coding agent until it is on again; its jobs still read. The user's Claude Code or Codex runs where they said: the
  first launch naming it with no `where` answers `needs: where` and Atlas asks in the chat (the
  cloud computer, or their Mac, the only place a Claude Pro or Max subscription works); a `where`
  given for it is their word and is remembered (`choose` changes it too). `where: mac` (any
  coding agent) goes to `coding_on_the_mac.py`: the desktop app runs the job on the user's Mac
  (`coding.start`, `.reply`, `.stop`, `.dump` over the device line, through Commands) in
  `~/Atlas/coding-jobs/<job id>`, cloned, pushed and its pull request opened with the user's own
  GitHub sign-in there, the user's Claude Code or Codex under their own sign-in (no key), Atlas's
  coding agent through the relay with a fresh token. It is approved once at launch by that Mac's
  Execution setting: Never allow refuses, Ask every time raises one card for the whole job
  (`action_review._prepare_command`, the command card's kind, its Always allow and Never setting
  the Mac, `held_policies.computer_of`), Always allow leaves it to Auto Review as it runs
  (`auto_review_gate.as_it_runs`, as the user's computer); a follow-up is Auto Reviewed as on the
  cloud computer. A Mac asleep or with Atlas closed (`Devices.unreachable`), a Windows PC, or the
  user's coding agent not installed there fail the launch saying so and offering the cloud
  computer. `get` answers from the store (working until the Mac tells the end, `api/
  mac_coding_jobs.py`); its images and files, named the same ways, are read and checked against
  Grok Bot's limits by the engine (`coding_attachments.for_the_mac`), at most 12 MB together on
  one call since one ask over the device line carries 16 MiB, and go base64 with the start or
  follow-up into the job's repository's `uploads/` there; its brief names the coding skills the
  desktop gives it in the job's folder and says to save what it shows in `atlas-artifacts/`
  (which the desktop leaves out of its commits and reads its artifacts from) and name them in its
  summary, the same words as on the cloud computer (`coding_job_results.SHOW_IT_AND_SUM_UP`)
  (`docs/adr/2026-11-07-a-coding-job-on-the-mac-is-approved-once.md`). On the cloud computer Claude
  Code needs `ANTHROPIC_API_KEY` among the user's command secrets: without it the launch is
  refused saying to ask with `RequestSecret`, never in the chat. Codex starts without asking
  anything: it works under the sign-in kept on the cloud computer, else an `OPENAI_API_KEY` among
  the user's command secrets. Their driver (`integrations/coding_agents.UsersCodingAgent`) sends
  with its start and each follow-up only the agent's own secrets, its key and base address
  (`ANTHROPIC_API_KEY` and `ANTHROPIC_BASE_URL`, or `OPENAI_API_KEY` and `OPENAI_BASE_URL`),
  never another of the user's, no model relay and no job token; a job
  that couldn't work (the receipt's `trouble`: not installed, not signed in, a refused key) ends
  failed in words offering Atlas's coding agent, and for Codex first its sign-in or else an
  OpenAI API key through `RequestSecret`. `sign_in` (`coding_agent_sign_in.py`, agent `codex`)
  starts the device sign-in on the cloud computer (`/coding/sign-in`), followed as a background
  command of the task, and answers once its output shows OpenAI's link and one-time code, which
  the run shows the user in a plain message (no sign-in card fits: the user signs in on OpenAI's
  own page, on any device); the sign-in's end wakes the run, which launches again. The link and
  the code are all the model sees; the sign-in itself stays on the cloud computer with the
  user's command-line logins. Not Auto Reviewed, as it reaches nobody and acts on nothing until
  the user enters the code themselves.
  The browser tools work its Chrome: `OpenUrl` opens a web address and `ReadPageElements` reads
  the page in front. `ClickElement`, `TypeIntoElement`, `SelectOption`, `PressKey`, `ScrollPage`,
  `GoBack` and `AttachFileToElement` answer with the page once it settles. `ManageBrowserTabs`
  lists, switches to and closes tabs by number. `FillBrowserForm` dispatches each field through
  the corresponding checked step tool, stopping at the first refusal. `RunBrowserCode` runs
  one async Playwright function through an allow-list and returns its result and standard
  output or an error. Auto Review checks the whole script, and the worker checks inputs
  for protected controls and credentials
  (`docs/adr/2026-11-02-browser-scripts-run-through-an-allow-list.md`).
  `LookAtPage` takes a picture of the page in
  front (a JPEG) and answers a question about it through `ToolContext.look_at` (the harness's
  side call, with its words for Atlas's browser), so only words come back; `RequestTakeOver`
  asks the user to take over for a necessary human step (a sign-in, a code, a CAPTCHA Atlas
  tried and could not pass), after independent work is finished. Only the user's own
  conversation (the chat, a discussion) and a login card's sign-in hold it; Compose and work
  nobody watches don't, and a computerUse Subagent never does: it reports the step
  `Status: blocked` for the run that started it to hand over, as Grok Bot's main agent alone
  holds `request_box_help` (`docs/adr/2026-11-19-the-chat-hands-the-user-the-screen.md`).
  Atlas attempts a CAPTCHA
  first: a checkbox click, a press-and-hold (`ClickElement`/`ClickPoint` with mode
  `hold` and `hold_ms`, 100–10,000 ms), a puzzle, slider or picture through the pixel tools;
  the cloud computer refuses a third click, hold or drag on a challenge two left standing, and its
  words send the run to `RequestTakeOver`, or a Subagent to its blocked report; no paid solving
  service
  (`docs/adr/2026-10-29-captchas-are-attempted-before-take-over.md`). Repeat-visit challenges do not invalidate verified public facts;
  optional gaps are labelled rather than blocking delivery. Its step offers Take over in the orb;
  requested browser input checks scope against live element/form evidence and validates its
  digest again at dispatch. `ProposeElementClick` parks the page in its task's own browser for exact review (`run_asker`); Send, Dismiss and Send it myself (`do_it_myself`) reach that browser by the task the card is bound to.
  DOM clicks can follow a clearly related newly opened tab and return bounded `new_tabs` plus
  `tab_notice`. Unknown/competing targets require inspection and explicit selection through
  ManageBrowserTabs before more input; the opening click is never repeated to retrieve its result.
  A `ClickElement`, `ClickPoint`, `PressKey` or `TypeIntoElement` whose evidence says
  it presses a control reading as a send (`sends`, the cloud computer's word check: any way of
  writing Enter, and a typed line break, which browser-use types as Enter) waits on that card
  instead of running (`action_context.with_live_evidence` sets `review_required`;
  `action_review.prepare` parks by the clicked element, the pixel's point, the button Enter
  presses, or, for typing, the button Enter presses in its field once the words are put in as
  words, `cloud_computer.park_for_review`).
  `LocatePageTarget` locates visual controls in a transient vision call; only words, viewport
  dimensions and a one-use observation ID enter the run. After full-viewport vision, a fresh
  capture must match the original image bytes and viewport before its new receipt is returned;
  page changes discard the answer and require reobservation. With that ID and `crop` bounds it can
  inspect a small unchanged region; the vision prompt maps its pixels to original viewport
  coordinates. Cropping neither renews nor consumes the observation. `ClickPoint` uses that ID and
  unscaled viewport coordinates when numbered elements cannot address the target. Scope checks
  include the saved visual description and live target/form evidence; stale pixels, protected
  pages, frames and unsupported zoom require a new observation or explicit human handoff.
  `browser_visual.py` owns these transient visual tools and `DragPoint`, whose
  complete bounded path is checked against the original observation and live supported
  canvas/slider evidence. One call presses, moves and releases; no held pointer spans calls.
  Failed/lost gesture replies enter ordinary reconciliation without replay. `browser_results.py`
  shares protected page outcomes, saved originals, challenge guidance and uncertainty handling
  with the numbered tools.
  Native `OpenCloudComputerApp` and `Computer` (Grok Bot's one tool: action `screenshot` looks,
  as computer_observe did, and every other action is one input, as computer_action was) use a
  task-owned display and recent one-use observations, with focus, geometry and
  execution/control epoch checks. A `Computer` screenshot is a read: no scope check, no Auto
  Review, no pending-card lock (`tool_effects.private_work`, `auto_review_calls.only_looks`).
  The browser's and the screen's tools each declare where they work on the screen as they register
  (`register(screen=...)`, `browser_state.OnTheScreen`: "page input", "browser", "desktop",
  "screenshot", "recording"); `atlas.browser_state` answers the sets once they have registered
  (`browser_tools`, `page_inputs`, `cloud_computer_tools`, `shows_screen`, through a lookup the
  registry installs, so the store and the harness import no tool), and no check finds them by a
  prefix of their name. The ones that drive the screen (`toolsets.drives_the_screen`: every tool
  on it but the looks and the Vault fill) are a computerUse Subagent's (every Subagent starts from the `child` toolset, whose type's manifest
  gives them to computerUse alone); every other run, Compose and Atlas's first runs on a new
  connection included, keeps only `ReadPageElements` (the numbered elements its Vault and Secure
  Form fills name), `Screenshot` and the recordings (`toolsets.LOOKS_AT_THE_SCREEN`), and a login
  card's own sign-in (`toolsets.SIGNING_IN`) presses the page's buttons itself.
  Before `OpenCloudComputerApp` opens a supplied editor/document/spreadsheet file, the engine checks
  its task-owned metadata and passes existence/name/size/digest to the scope check. Missing
  files refuse without launching; use WriteFile first or omit the path for the app default.
  File aliases normalize the same way as the file tools. Metadata is evidence, never authority;
  native edits still need their own checked observation/input.
  They are offered only when the profile has a
  cloud computer (`check_fn`: config.yaml's `cloud_computer:` and its key). A page comes back as
  `{url, title, snapshot, message}` (plus `notice` when something happened on the way, such as a
  crashed tab opened again, and `challenge` `{kind, detail, route}` when Cloudflare, a CAPTCHA or
  a refusal stands in the way, `route` being the one it was seen on, `cloud` or `mac`; the message
  then names it, says "Seen while browsing from the cloud." or "…from the user's Mac's
  connection.", and what to do: for Cloudflare's check or a CAPTCHA, try it first and hand it
  over only after the try failed; for a refused page, finish from verified facts), the
  snapshot being the page view: one line per element Atlas can act on, `[N] role "name" =
  "value"` and its states, `## ` before a heading, the page's words between, `*` before an
  element new since the last read (`cloud_computer/browser_page_view.py`). While the Mac route is switched
  on for a Device still signed in but no Mac carries it (`SessionUpdates.mac_away`), the message
  says instead "The user's Mac isn't connected, so browsing from the cloud." (shown as "Your
  Mac…"), with or without a challenge
  (`docs/adr/2026-10-24-a-mac-may-carry-its-cloud-computers-browsing.md`). Over 12,000 characters (48,000 with `full`) it comes back as its start and
  end, cut at line breaks and saved whole (`saved_as`, and a `note` saying how to read on).
  Every request names the run's session and trigger. A cloud
  computer that is down, refuses its key, can't open the page, finds an element gone or gives up
  on a stuck page is a plain `"error"`, and so is a wait the user's Stop ended. While another
  session holds the browser the client asks again (the orb hears `computer.update`
  `waiting_for_turn`), and the run lets go of it when it ends (`Agent(after_run=)`). Their
  guidance (connections first, the browser for other websites) joins the prompt's tool-guidance
  layer when `OpenUrl` is offered.

Browser type results preserve bounded accepted-value and autocomplete feedback from the cloud
service. The optional append argument is explicit; omitted append retains replacement. Model
results distinguish a reformatted value from the requested words without claiming a saved record.

Browser click results can include bounded `download_updates` entries (`path`, `name`, `size`) naming
completed task files. Read and verify their contents with file tools before delivering them;
completion alone does not establish content correctness, publication, or that the current click caused it.

`ClickElement` exposes `mode=hover|double|right` and optional `modifiers` (Alt, Control, Meta,
Shift). The existing live action-evidence, requested-work, uncertainty and task guards apply;
hover reveals menus without clicking. Ordinary clicks remain the default.

`browser_click(checked=true|false)` requests idempotent checkbox/radio state and returns typed
`control` feedback. A mismatch or replaced control requires inspection; it never triggers an
automatic retry. Do not combine desired state with pointer variants or modifiers.

`SelectOption` preserves singular `option` and adds desired native multiselect `options`.
An empty array clears; values or unique labels identify choices. `control.selected` contains
bounded observed values and `matches` verifies the requested set; unavailable/mismatched
results require inspection rather than blind retries.

`AttachFileToElement` accepts one `path` or a complete desired `paths` list, including [] to clear.
The selected file names and `control.matches` describe attachment selection, not submission.

`browser_history(action=forward|refresh)` is deliberate navigation. Refresh may lose unsaved
state and must never replay an uncertain save. `WaitForPage` waits for visible text or an
observed control's state with finite timeout, then returns a fresh page and explicit condition
feedback. A condition match is not proof of the whole workflow. Text frame omissions remain
visible. Both tools preserve original saved output/source handling and task/control fences.

`ListDownloads` reads retained task transfer status without repeating a click, starting an
export or claiming execution. Progressing/failed/unknown states differ from a completed file;
completion metadata does not prove content correctness or causal attribution. Pending export
clicks return typed `download_status` for continuation. `BrowserReads` owns browser text/image
reads, allowed visual-operation transport and retained download queries in the integration transport.
Lost forward/refresh responses are uncertain, including service5xx; inspect/reconcile rather
than replaying navigation that could resubmit a form. This differs from harmless condition waits.
A server error after a page script or a password-manager fill is uncertain the same way, as after
a click or typing (`cloud_computer_answers.MAY_HAVE_ACTED`, the routes the service's route table
declares `may_have_acted`, read from `cloud_computer/wire.json`); opening an address or going back
only reads, so its failure keeps the service's words ("Couldn't open …").

Browser dialog responses carry exact pending-dialog evidence through `action_context` and
`inspect_action`; they are mixed effects checked against the original requested scope. A
confirmation of an ordinary requested save can proceed directly. A new discard, before-unload
loss or other consequential choice follows existing question/review behavior. The bounded
message is untrusted evidence. A dispatched response with no confirmed reply is uncertain and
must be reconciled rather than repeated. Page results preserve pending/accepted/cancelled
or unknown outcomes separately from verification of the actual website result.

`browser_resources.py` registers `FetchPageFile`: an observed numbered link plus requested
intent and optional byte cap. Live resource evidence uses the existing scope path; no URLs,
headers or JavaScript can be supplied. Fresh page/transfer outcomes preserve failed/unknown
states; a lost dispatch becomes reconciliation and is never repeated automatically. Use
`ListDownloads` to inspect retained status, and inspect actual retained file contents before
claiming a correct export. Query strings/cookies are not exposed in resource scope evidence.
When every retained transfer failed and no completed update was returned, the result guides
inspection of the site's actual download control with fresh browser evidence, including hover
or vision for unlabeled icons. Progressing, unknown or completed outcomes suppress that hint;
the hint dispatches nothing and never changes the transfer receipt or authorizes a retry.

Omitting `ref` retrieves the current non-HTML HTTP(S) document with a new guarded GET, including a raw
file page without links. The service selects and binds its native document/loader identity;
the model cannot supply a URL. Existing same-origin, no-redirect, privacy and authority checks
remain. Common browser discovery directly includes find, fetch, downloads and condition waits.
Optional `name` is a bounded plain filename in task downloads, bound into scope evidence before
GET; directory components refuse and duplicate finalization never overwrites existing bytes.
For an opaque sandboxed document, scope reports `credentials: omit`: a credential-free GET
uses the existing guarded browser proxy, without Chrome cookies/auth or relaxed CSP. Ordinary
links and nonopaque documents retain the native browser session. Every path retains source,
privacy, task/control, no-redirect and byte/time checks.

`browser_regions.py` registers read-only `ListPageRegions` and `ReadPageRegion`. Opaque
service scopes retain original task/document/node identity. Typed limits and revision-checked
continuations expose omissions; long chunks keep readable saved originals and engine-owned
source references. Regional output stays untrusted web evidence and does not replace the full
page fingerprint used for input stagnation. Full snapshots and other browser reading tools remain
available; a scoped read alone does not establish full-page coverage.

`browser_diagnostics.py` registers the read-only failure-counter tool. The engine retains service
availability, omission/coverage limits and opaque current-tab observation identity as untrusted
web evidence. Counters describe page failures; they cannot establish business success or
justify replaying uncertain input. The tool accepts no URL, script or raw request fields.

The browser human-step tool takes purpose sign-in, verification or manual with its reason.
Legacy calls without purpose retain sign-in; unknown purposes refuse. Explicit Hand back is
required, and resumed work must observe current page/screen state again before acting.

A typed browser-surface refusal from native observation returns fixed browser recovery tools
and retry_native=false. Chrome/DOM/canvas guidance is shared through the browser working rules.
Unknown native failures and uncertain input retain their original failure/reconciliation path.
