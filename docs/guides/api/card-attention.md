# Card attention and a card's evidence

`execution.attention` (Not now, Dismiss, Pause and Stop tracking, Stop bringing these), the reason on a Dismiss (`trail.dismiss_reason`) and `approval.decide`'s `not_now`, and the evidence, prepared files and reviews an `ExecutionCard` keeps. Moved from `atlas/api/AGENTS.md`.

Card attention (`card_attention.py`, `store/execution_attention.py`, `store/approval_attention.py`):
`execution.attention {action: not_now|dismiss|pause_tracking|stop_tracking|resume_tracking|stop_bringing}`:
Pause and Stop tracking pause or stop the card's Open item, its Next check cleared (the card
stays); Resume tracks it again, its Next check now (`next_checks.resume`). The card says
its item's tracking (`ExecutionCard.tracking`: active, paused or stopped; null once the item
closed or with none), so its keys follow it. Stop bringing these, offered only on a card of Atlas's own work (`ExecutionCard.own_work`,
`ApprovalCard.own_work`: `execution_cards.own_work_card`, the work Atlas started itself behind the
card, never a chat's or work the user asked for), keeps `Stop bringing me cards like "<heading>".`
in Preferences in the user's name, the card staying; said again, the rule is there once. After the
user's Dismiss of such cards (one, or a card group's Dismiss all), `trail.dismiss_reason {card, ids,
reason}` keeps their one-tap reason on each, or on none
(`not_useful`, `already_handled`, `wrong_time`, `stop_bringing`) on the dismissal
(`card_dismissals.reason`, read by `card_dismissals.reason_of`), the last one given; a new
dismissal starts with none, and `stop_bringing` also writes that Preference from the heading of the
work's card. It is refused, saying why, for a card not dismissed, one Atlas withdrew itself
(`withdrawn_reason` stays Atlas's), a chat's card and a card of work the user asked for (ESO-156).
A stuck card's Dismiss leaves it failed and keeps its dismissal, so it takes a reason too; What
Atlas did's Dismissed list leaves it out, since Bring back can't make it wait again. Not now sets the card aside until the first 8am
after now in the user's time zone (`execution_attention.next_morning`, `config.rep_timezone()`, UTC
when unset), answered as `until_at`; at that moment it is back as it was, telling the user nothing
new (`card_attention.wake`, run by `execution.list`, `approval.list` and the recovery loop). A card
set aside whose work needs the user afresh (newly stuck, a new question, a new approval card) is
back at once and notifies (`execution_attention.needed_afresh`). Dismiss removes it for good
(`dismissed`), dismissing the pending approval cards its work prepared along with it, and an
optional opportunity dismissed so stays quiet until its evidence changes; on a stuck card, or one
whose work waits for the user's answer, Dismiss is their Stop of that work first (`task.stop` of
`execution_attention.to_stop`), though never of the Open items it follows: their checks keep
running (`keep_open_items`) and a check's own item waits for news as after a quiet check
(`next_checks.dismissed`). A chat's question has no Atlas card: `execution.attention` on its
waiting run sets it aside until the morning (`question_attention`, read back as `task.questions`'
`set_aside_until`, its notice settled) or, for Dismiss, stops that run. `approval.decide` takes
`not_now` the same way, on a waiting card or a stuck one (`failed_cards`): the card keeps
waiting, carries `set_aside_until`, leaves `approval.list` and stops making its owner need the user
until the morning, when `card_attention.wake` brings it back, published again as
`approval.update`. `execution.list` leaves out a result card the user never touched (no
discussion, nothing waiting on them, its work completed) once the user's working day it came in
ends, or at its own moment if sooner (`store.card_liveness.faded`, the fade the tidy-up and an
Open item's one card read too, from `execution_cards.shown_at`,
`store/working_day.py`, `store/card_moments.py`); `execution.get` still reads it.
It lists at most 200 cards, counted after those results are left out, so no number of faded
results pushes a card that needs the user off Home and Approvals. `execution.list` sends each card's
discussion as who said what, each message's `parts` empty; `execution.get` keeps the steps and
cards. With `discussion: "newest"`, as the desktop asks, each card carries only its discussion's
newest exchange (the user's last message and what came after it) and `discussion_left_out`, how
many earlier messages `execution.get` carries; without it (0.1.4) the whole discussion.
`routine.list` with `run_results: false`, as the desktop asks, empties each run's `result`: its
words come once, in `run_words`; with `run_words: "start"` a finished run's words are cut to
their start (`cut`), and `routine.run_words` reads one run's whole when its row opens.
`execution.list` with `followups: "live"` lists only the follow-ups still going and the newest
(`followups_left_out`). The page-change watcher reads the cards as the desktop does, without the
wake (`executions.cards_listed`), on the step's own thread. The
desktop asks both through `requestNewer`, so an older engine's strict check falls back instead of
failing. What
each first read sends is held under a budget on a busy profile by
`tests/api/test_first_read_budgets.py` (seeds: `tests/api/heavy_profile.py`).
None of this mutates Open items, approves an external action or Stops an actual obligation. `ExecutionCard` is what Atlas wrote on
its cards: `title` (the heading), `communication` (what happened), `your_move` (a result's next
step for the user, '' for none and always '' on a card of work nobody asked for; never a wait), `category` with its
reason, `estimate` (Atlas's estimated worth with its reason, `WorthEstimate`; never in the Month
line), `about` (`CardAbout`: the user's routine by its name, and `item`, the app item the
observation that started the work was about: `AppItem {app, title, state, people, link}`, built by
`store/app_items.py` from what the app sent when the observation arrives, never from the model,
and deleted with its observation when that is pruned;
each app with events describes its items in `store/app_item_descriptions.py`, any other shows its
app, title and link; `api/card_about.py`), `set_aside_until` and `dismissed`. Each approval card
the work prepared carries the same about line as its own `ApprovalCard.about` (null for a card
made in a chat), so it holds whatever becomes of the result card. Exact permission remains on
action cards.
A stuck card (`store/stuck_cards.py`) carries `stuck_reason` in plain words, `stuck_fix`
(`connect`, `take_over`, `try_again` or `apply`: every stuck card has one, and `ExecutionCard`
refuses a reason without its fix) and, for Connect, `stuck_connector` (the
provider id the Connectors page opens): it surfaces whatever its quiet choice, `needs_you` is true
and one `stuck` notification tells the user, again only for a new reason; the fix or the user's Stop
takes it off. The engine's own stuck cards (a connection's, the calendar briefs need, a brief that
can't be written) keep their reason and fix the same way (`watched_stuck_cards.stick`): Connect with the
connection's provider for lost access or a missing calendar, Try again for a source that stays
Interrupted or a brief. A card's work is stuck when it ends failed (a brief's failure stays the
brief's; a routine's run that failed while its routine runs again by itself, a schedule or an app
event, ends quiet in the routine's history, its next run reading the failure in routine memory;
only a failure before the model answered, such as a watched page unreadable in the pre-check,
shows one Try again card when the run before it failed too and no card of the routine is stuck
yet: `store.routines.fails_quietly`), when it publishes `PublishResultCard` with a `stuck_reason` (Atlas's words and its fix,
checked by `stuck_cards.refusal`), when it finishes leaving a checklist item `blocked` or a campaign with blockers (it then
waits as `blocked`, never completed: `tasks.finish`), when it pauses on the user (a provider
that stays down, a stall, too long a context, its step stretch, a
Check-in, its computer time used up: Try again with `waits.PAUSED_ON_THE_REP`'s plain words,
`tasks.paused_on_the_rep`; a checkpoint it couldn't save is Atlas's own, never stuck: the
recovery loop resumes it by itself, waiting longer each time, and after `resumes.TRIES` stops
Atlas's own work (a Wake-up, a round, an Open item's check) quietly and ends the user's (a chat,
Compose, a brief, their routine) failed, a chat saying so in the chat; work lost a day before
Atlas first saw it is let go at once, `store/resumes.py`), when its routine's dependencies or its source can't be read
(`routine_guard.stuck`), when the recovery loop can't start or prepare it (it fails), and when
`tasks.fence` stops a card already in front of the user. A fence of work nobody has seen, of a version a newer one replaces, or after
the user changed the routine leaves no trace. Work with no run of its own gets a stuck card of
its own, one per thing (`stuck_cards.raise_card`, origin `follow`, apart from an Open item
check run's `check`; Try again): Find a time
(no time picked, a picked time past, a thread unread for a day, no model, 14 days unpicked;
a later pick or a read thread takes it off), a promise whose source can't be read, an Open
item's deadline passing undone (on its check's card when there is one) and a job failing a
day in a row (`store/jobs.py`; off again once it runs well). Wait codes reach the screen only as words
(`desktop/src/renderer/lib/wait-words.ts`).
Each fix does what it says (`store/stuck_fixes.py`): Try again is `task.continue` on the card. It
runs the work that got stuck again (a helper's, when a helper's), and work waiting for Atlas to
tell whether an approved action went carries on told it still can't (`stuck_fixes.reconciled`:
the action's card stays unknown and is never redone without a yes); on a `raise_card` card it
follows that thing again (a job due on the next look, the offers job due now, a promise's retries
reset; the card stays, already told, until that goes well), an Open item's card runs Atlas on its
words. Take over is `screen.take_over` on the card's session; `screen.hand_back` with
`continue_session` carries the stuck work (waiting `blocked`) on, told the user handed it back
(`stuck_fixes.handed_back`). Connect: once the user connects that connector (an account of it
connected after the card got stuck, or every account of it connected when the loop looks), the
recovery loop carries the stuck work on, told "I connected HubSpot: carry on."
(`stuck_fixes.connected`; a `raise_card` card leaves, its follow-up going again by itself; work
that can't carry on by itself keeps its card stuck, saying so, with Try again). Connect is refused
for an app already connected and working (`stuck_cards.connector_refusal`, as `AskToConnect`
is): the model picks Try again. Stop is
`task.stop`, on every stuck card whatever its work's state (`stuck_cards.stopped`): the card
leaves, notices settled; a `raise_card` card's key raises no card again until that thing goes well
(`stopped_checks`, cleared by `withdraw`), and a connection's card stays off until its trouble
clears. Try again is never the fix of work no Try again could carry on (its routine stopped or
past its deadline, as an expired routine's unfinished run is: `stuck_cards.carries_on`): that
work reaches the user as a result card saying it ended before it finished and what it got done
(`stuck_cards.ended`), with Dismiss and no notice, and the model's `try_again` on it is refused;
a card already stuck when its routine stops or expires ends so too (`routine_automation.
stop_routine`), and `tasks.continue_task` refuses such work, so no fix (Connect, Hand back, Try
again) restarts it;
an Open item past its deadline whose check can't carry on gets a card of its own, whose Try again
runs Atlas on it. `tests/api/test_stuck_card_fixes.py` presses Try again on each engine-made kind.
The words Atlas wrote with a stuck result (`stuck_cards.said`) leave the card once a fix or Stop
takes it off, so they never come back as its result; an engine-made stuck card keeps the card's
message as it was.
The Connect card in a chat (`connect_cards.py`, `store/connect_cards.py`): the model's
`AskToConnect {connector, why}` (chat only) keeps a `ConnectCard {id, session_id, tool_call_id,
connector, name, why, state: waiting|connected|not_now, asked_at, connected_account,
connected_workspace, target_account, target_workspace, missed_account, missed_workspace,
key_help}` (the
account that answered a connected card, `connect_cards.connected_as`; the account or workspace a
card for another account of a connected app needs; while it waits, the account connected since
that misses it, `connect_cards.missed_as`), published as `connect.card`
right after that step's tool.complete; the run ends and its task waits for an answer.
`connect_card.list {session_id}` reads them; `connect_card.not_now {card_id}` settles one, and
connecting the connector settles it by itself (`carry_on_connected`, the recovery loop): either is
the user's next message in that chat ("Not now: do what you can without HubSpot.", "I connected
HubSpot: carry on."), published as `connect.card` with its new state, and the waiting task resumes
with it as its answer. A card with a target settles only on a connection that reaches it (`connect_cards.reaches`: names
in full, the account's email domain for an app with no workspace), its reply naming that account
("I connected HubSpot as jordan@northwind.io: carry on."); one that misses it is noted (`connect_cards.note_missed`) and the card published once more, naming it,
still waiting: the task never resumes as if it were fixed.
A card for an app that connects with only a key (`connect_cards.key_help`: a key connector, not
Stripe's sign-in-or-key, asking nothing beside the key without a default) carries that connector's
`key_help` and asks for the key in the chat: `connect_card.save_key {card_id, key}` connects it
through `connection_keys.add_key`, the Connectors page's own path and test read (settings asked
once the key is good stay for the Connectors page), then runs `carry_on_connected` at once, so the
card settles and the chat carries on with "I connected Instantly: carry on." A refused key answers
`{card, refused}` with the card still waiting and nothing stored. The key is never in a reply,
event, log or transcript, only the private key file (`tests/api/test_connect_card_keys.py`).
The Secure Form (`secure_forms.py`, `store/secure_forms.py`, `contracts/secure_forms.py`): the
model's `RequestUserForm` keeps a `SecureForm {id, session_id, tool_call_id, task_id, origin,
reason, fields: [{id, label, kind, secret}], login, savable, saved: vault|once|null,
password_rules, submit_after_fill, code_only, state: waiting|uncertain|filled|declined|on_screen|ended,
asked_at, settled_at, receipt: [{id, status, detail}], submitted}`, never a value, published as `secure_form.card` right after that step's
tool.complete (`LiveSessions(form_asked=...)`); a background run's forms are on its Atlas card
(`ExecutionCard.secure_forms`): the only background run that asks is a login card's own sign-in
work (`store.login_cards`), whose card is where the user fills it. `savable` (a waiting login form
with one username field and a password field, while the Vault can be opened) makes the card offer
Save to the Vault (ticked, `vault`; unticked, `once`).
Secret request cards (`secret_requests.py`, `store.secret_requests`, Grok Bot's secret-request):
a chat's `request_secret` step makes one, published as `secret_request.card` right after its
tool.complete (`LiveSession`'s `secret_asked`), and its task waits `answer`.
`secret_request.list {session_id}`; `secret_request.submit {request_id, value}` (a `SecretStr`)
saves it under the card's name (`store.cloud_secrets`; a name or size the store refuses is
`INVALID_PARAMS` with the card still waiting), settles the card `saved` and carries the chat on as
the user's answer "Saved.", the model told only the name and `$NAME`; `secret_request.dismiss
{request_id}` settles it `declined` and carries on with "Not now.". A card whose work no longer
waits on it ends and is refused. No answer, event or log holds a value.
`secure_form.list {session_id}`; `secure_form.submit {form_id, values, saving: vault|once}` (a
`SecretStr` per field, every field required; `saving` defaults to vault and counts only on a
savable form) claims the form's answer first (a second Submit, Dismiss or Do it on the screen
while one is under way is refused "already being submitted", so nothing is typed or Entered
twice), refuses a form whose task no longer waits
on it (settled `ended`), turns the values into `PrivateValue`s at once, settles what a login form
will keep (`approvals.secure_form_saves.planned`: a username the Vault can't take is used once,
said in the receipt), fills the page
(`approvals.secure_form_fills.fill`, with the task's current epoch) and lets go of the browser; a
known cloud computer refusal is `UNAVAILABLE` and the form keeps waiting. Before dispatch,
`submission_started_at` durably claims the form. A lost response or engine restart leaves that
claim and shows `uncertain`: Submit is blocked, and `secure_form.on_screen` or
`secure_form.dismiss` resolves it (the desktop offers neither; the user answers in chat).
Only a known refusal clears the claim for another Submit. A login form is then kept
(`approvals.secure_form_saves.kept`): saved, the values go from memory into a Vault login for the
form's origin (`created_by` secure_form; the login already saved for that site and username gets
the new password instead, and the receipt says a different one was replaced so the run can tell
the user if the sign-in fails), every password field having to match; otherwise used once. The form
settles with `saved` and its `vault_entry`, and the receipt adds `saved` and the login's
`fill_references`. The receipt carries the work on:
in a chat the run resumes with "Filled in the form." shown and the receipt as the model's words
(held values dropped once that run ends); Atlas's own work takes it as its next direction and
message, and continues. `secure_form.dismiss` carries it on as declined ("Not now."; the model is
told not to ask again now). For an uncertain fill, Dismiss also tells the run the values may
already be on the page or its code submitted, and requires a fresh page read before further
input, without repeating the fill or submit. `secure_form.on_screen` takes over the cloud computer for the task,
moves its wait to `sign-in` with a direction saying so, and the user's Hand back
(`continue_session`) resumes it. The user's next chat message ends each form still waiting in
that chat (`secure_forms.end_waiting`, from `prompt.submit` beside `chat_approvals.cancel_waiting`;
one whose answer is under way is left to it): it settles `ended` ("No longer needed" on the card),
wakes nothing, and the model reads a note above that message naming the form, that the user wrote
instead, and an uncertain fill's unknown outcome. No value is stored, logged, published or
answered back.
Its answer carries the work on through `sign_in_answers.carry_on` and `waiting_on`, which the
saved-login row's ask shares.
The coding job card (`coding_job_cards.py`, `contracts/coding_jobs.py`, GLOSSARY: Coding job),
Grok Bot's `cursor-agent` card: `CodingJobCard {id (the job's), session_id, title, agent (the coding
agent as the user reads it, never OpenCode), where: cloud_computer|mac, project (owner/name, or
"New project", never a folder), state: starting|working|done|failed|stopped|unknown, branch (null
for Atlas's own `atlas/job-<id>`), changes {added, removed, files}, pull_request {url, state:
draft|open|merged|closed}, artifacts [{name, kind: image|video|file, bytes, path, file_id}],
started_at}`. It shows under any message that lists the job (SendToUser `coding_jobs`, which
refuses a job the chat neither launched nor watches), never by itself; the message's
`coding_jobs` rides `message.sent` and the stored message. It is published as `coding_job.card`
to the launching chat and each chat watching the job whenever how the job stands changes
(`store.coding_jobs.show_changes_with`, installed while the sessions serve, as the engine's
`coding_job_cards` service in `own_work.py`): its launch (starting), a read of its receipt
(working, its end), Atlas's cancel, the user's Stop of the chat (stopped), its pull request moving
on GitHub (`github_events._pull_request_moved`, kept as `coding_job_repositories.pr_state`). A
cloud computer job's artifacts are kept as files of its chat at its end
(`coding_job_artifacts.kept`, from `coding_job_github.settle`), so its tiles show them by
`file_id`. It asks nothing and carries no tag. `coding_job.list {session_id}` (the jobs the chat
launched or watches); `coding_job.work {job_id}` is the card's Open: its card, its conversation and
steps from the cloud computer's `/coding/transcript` (read without claiming its task) or, for a Mac
job, from its Mac (`coding.transcript`, the same entries and cut), its summary and commits (its
summary, messages and steps with any path into the job's folder written from the repository,
however the job wrote it, and its scratch folder, transcript and temporary folder in words, by
one rewrite for both machines, `coding_job_paths.py`; its Work branch is left as it is), and
`unavailable` when its steps can't be read (the cloud computer or the Mac out of reach);
`coding_job.stop {job_id}` (keyed, sent once per press) is the card's Stop: the job is
cancelled on the cloud computer as the
launching task, without claiming it (no card: the user's own press on Atlas's own work), and it
answers the card. An end it brings as stopped, then or later from the Mac, is kept as told and
wakes no run, the turn waiting on it done once nothing else is awaited
(`coding_jobs.stopped_on_its_card`): the card shows the user what they did, as Grok Bot's card
Stop goes straight to the coordinator; an end that came as done before the Stop landed is news as
any end is. A job that already ended answers its card as it stands.
The saved-login row (`saved_logins.py`, `store/saved_login_rows.py`, `contracts/saved_logins.py`,
GLOSSARY: Saved-login row): `SavedLoginRow {id, session_id, tool_call_id, source:
vault|1password|bitwarden, site, title, username, saved_for, state:
asking|filling|filled|failed|declined|ended, reason, asked_at, settled_at}`, published as
`saved_login.card` whenever it changes, mid-call too (`saved_logins.publishing`, installed by
`app.py` into `tools.saved_login_fills`). The username is read from the Vault as the row is shown,
so no table, log or model message holds it; a manager's row has none. `saved_login.list
{session_id}`; `saved_login.allow {row_id}` and `saved_login.decline {row_id}` answer a Vault
login's ask before it fills a website it isn't saved for, by click only (nothing spoken reaches
them). Both refuse a row no longer asking, and one whose task no longer waits on it (settled
`ended`). Allow claims the row (`filling`), adds the website to the login
(`store.vault.add_login_site`), and fills the page in front if it is still on that website (else
`failed`, nothing typed); the chat resumes with "Allow." shown and the fill's receipt, saying the
user allowed it, as the model's words. Don't allow settles it `declined`, fills and saves nothing,
and resumes with "Don't allow." and words telling the model not to fill it there and to offer the
Secure Form or Take over. At start-up (`app.py`'s lifespan) a row an engine restart left
`filling` settles `failed` with "Atlas restarted before it finished"
(`saved_login_rows.fail_cut_off`); a second start finds none.
Ready validated write-ups and the promises on the Rolodex's pages (each `owes` item, by
version, and once more when one Atlas followed leaves its page) enter direct Atlas investigation;
meeting rewrites retain source identity and fulfilment of a promise may finish only a stage.
Mail events refresh actual source context immediately before execution, with bounded retries
and the same card stuck when access can't be read. Observation admission rotates fairly among available accounts;
temporary receipt context is bounded and expires a day after admission (three days for a change
the Decision model left asleep, as long as it may turn out a miss: `observations.ASLEEP_WORDS_KEPT`,
which `atlas trace misses` reads), while replay identities remain. Handled observation rows are pruned after 90 days, except `atlas.commitment` and
`atlas.meeting` identities and rows whose Task is unfinished (`observations.forget_context`,
run every 5 minutes).

ExecutionCard retains bounded supporting evidence facts beside category/reason and communication
intent, plus `prepared_files` (the published file ids its communication links, filtered at read
time to ones that still exist and belong to the card's own work) and `reviews`: every approval
card the card's own work prepared, its occurrence, follow-ups and their helpers by the task each
card is bound to (`execution_cards.reviews`), oldest first, as the same `ApprovalCard` Approvals
lists (same id, payload and state; a helper's withdrawn draft is left out). It is computed by the
engine, never linked by the model, and an approval appears on at most one card. The card's
`needs_you` holds while any of its reviews is pending, whatever its tasks are doing, so a finished
result whose review still waits needs the user (`tests/api/test_execution_needs_you.py`). Home/Approvals
render each review inside its card with the ordinary approval component and decide it through
`approval.decide`; the file opens on What Atlas did. Notifications
(`store/notifications.py`, `.scratch/card-system/spec.md` decision 12) are for a card that
needs the user, and a Comeback's message: `kind` is `approval`, `question` (an `answer` or `reconciliation` wait) or
`stuck` (a stuck card, or a wait such as `check-in`, `sign-in`, `budget`, `connect` or
`try-again`), each wait's meaning read from the one table the desktop reads too
(`store/waits.py`, generated as `WAIT_MEANINGS`),
and `heading` is the card's heading. Both are worked out when a Device claims the notice
(`notifications.open_need`), from what the work needs now, the most pressing first: its stuck
card, then a question, then a yes; a notice whose need closed before anyone claimed it is settled
and never shown. The one notice that needs nothing is `message`: a
Comeback that showed the user a message raises it once, its heading those words, and clicking it opens
the chat (the desktop says `Atlas wrote`; `notifications.MESSAGE`,
`docs/adr/2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md`); a Device viewing
that chat settles it unshown like any. A Comeback that showed nothing raises no notice and is no
activity in its chat: the chat list keeps its order and the chat's mark reads past it, so a card
an earlier turn left waiting still marks the chat as needing the user. An approval notice reads its newest pending approval card's heading, as Approvals
shows it; an open question's is the question asked, a "did it go through?" question's reads as
that card does ("Did this go through: Sending a Slack message?", recorded by
`action_reviews.settle` when an approved action's outcome is unknown); otherwise the Atlas card's
title, or the chat's. A finished run or a result never notifies; its card still surfaces. Each
notice uses the owning card Task identity, and one no Device has claimed yet takes the newest need
instead of a second being added; each question stays separately versioned, so a new question,
a new stuck reason or a newly prepared review card notifies again, and the same one never does.
A wait on review (`approval`) surfaces the owning card urgently, even one that started hidden. A
chat's own review wait notifies too, its `card_id` the pending card, so a chat in the background
waiting for a yes is never silent; a Device claiming with that chat in its focused window
(`viewing_session_id`) settles it unshown, and only then does the OS banner stay away. Every projected `ApprovalCard` names its optional owning
`execution_id`, including while its owner is postponed; chat reviews have none. Clients show a
pending review on its own wherever its owner isn't on the page (postponed, or only a line), so
no review is hidden by the work that prepared it (`.scratch/card-system/spec.md`, decision 10).
Viewing expanded cards in the focused window (`viewing_execution_ids`, bounded to 200) acknowledges
only those owners' notices; the singular `viewing_execution_id` remains supported for older clients.
Card attention and notice writes commit together. See
docs/adr/2026-10-14-proactive-card-notification-ownership.md.
