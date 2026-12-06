"""Every declared lifecycle (`lifecycle.Lifecycle`), the one place its states, its moves and the
groups of states its readers use are written down. A new state, move or group is added here, and a
state column with a CHECK in the schema is declared here or in a sibling by topic
(`campaign_lifecycles`, `chat_lifecycles`, `money_lifecycles`, `proactive_lifecycles`) and listed
in `DECLARED` (docs/adr/2026-11-10-every-lifecycle-is-declared-once.md)."""

from typing import Any, Literal, Never

from atlas.store.campaign_lifecycles import (
    CAMPAIGN_CONTROLS,
    CAMPAIGN_CRM_EVENTS,
    CAMPAIGN_OPERATIONS,
    CAMPAIGNS,
)
from atlas.store.chat_lifecycles import (
    CARD_WORK_AREAS,
    COMPACTION_ATTEMPTS,
    DEMONSTRATIONS,
    SECRET_REQUESTS,
    WORK_AREAS,
)
from atlas.store.lifecycle import Lifecycle
from atlas.store.money_lifecycles import FINANCIAL_CARDS
from atlas.store.proactive_lifecycles import FAILED_YESES, WAKE_UPS

type TaskStatus = Literal["ready", "running", "waiting", "completed", "failed", "stopped"]

type TaskStatusGroup = Literal[
    "finished",
    "unfinished",
    "going",
    "not_done",
    "ran_to_an_end",
    "stalled",
    "not_going",
    "not_given_up",
    "queued_or_waiting",
    "waiting_or_completed",
    "failed_or_waiting",
]

# A task begins running (`tasks.begin`), or already completed when Atlas wrote it without a run
# (`tasks.posted`, `tasks.written`). Each move is here because a writer makes it:
TASKS = Lifecycle[TaskStatus, TaskStatusGroup](
    table="tasks",
    column="status",
    moves={
        # Claimed (`tasks.claim`); queued again by a correction (`tasks.correct`); held waiting
        # (`task_states`: on the user, for access, for its budget; `task_suspension`); done
        # with nothing to run (`task_states.done`); failed or stopped while queued.
        "ready": ("ready", "running", "waiting", "completed", "failed", "stopped"),
        # Claimed again once its lease ran out; given back (`tasks.requeue`, `release_owner`, a
        # checkpoint's yield, a run admitted then queued, `correct`); and every way a run ends.
        "running": ("running", "ready", "waiting", "completed", "failed", "stopped"),
        # Woken (`wake_waiting`, `continue_task`, a retry or report due, a decided card, a helper
        # paused for computer time as its main task is claimed again, `tasks.claim`); held for
        # another reason; answered or done (`complete_blocked`, a chat's answer); failed or
        # stopped.
        "waiting": ("ready", "waiting", "completed", "failed", "stopped"),
        # A chat reopened for a refinement (`chat_questions.reopen_completed`); a card whose
        # outcome is unknown asks the user again (`action_reviews.settle`); a turn still sending
        # a card stopped (`tasks.stop`).
        "completed": ("ready", "waiting", "stopped"),
        # Try again (`continue_task`); a brief that failed left waiting on Try again
        # (`briefs.stick_failed`).
        "failed": ("ready", "waiting"),
        # Continue (`continue_task`); a paused routine's run resumed (`routine_automation`); a
        # stopped run's own end and a Stop again (`tasks.finish`, `tasks.stop`).
        "stopped": ("ready", "waiting", "stopped"),
    },
    groups={
        "finished": ("completed", "failed", "stopped"),
        "unfinished": ("ready", "running", "waiting"),
        # Queued or running: neither waiting nor finished.
        "going": ("ready", "running"),
        # Ended without its result: it failed or was stopped.
        "not_done": ("failed", "stopped"),
        # Ended by its own run, as a stop never is.
        "ran_to_an_end": ("completed", "failed"),
        # Neither going nor completed: what Continue or Try again carries on (`continue_task`).
        "stalled": ("waiting", "stopped", "failed"),
        # A Subagent's change its parent hears of: it finished, or it waits.
        "not_going": ("completed", "failed", "stopped", "waiting"),
        # Going, waiting or completed: neither failed nor stopped.
        "not_given_up": ("ready", "running", "waiting", "completed"),
        # Unfinished and held by no run.
        "queued_or_waiting": ("ready", "waiting"),
        # A Wake-up that had its look: waiting on what it found, or done.
        "waiting_or_completed": ("waiting", "completed"),
        # A brief's run that couldn't write it: failed, or left waiting.
        "failed_or_waiting": ("failed", "waiting"),
    },
    starts=("running", "completed"),
    # Only a run owes a move. Work set aside waits on the user or the outside world
    # (`waits.SET_ASIDE`), and a paused routine's ready run on its Resume (`routines.blocked`).
    rests=("ready", "waiting", "completed", "failed", "stopped"),
    literals=("atlas.api.contracts.tasks.TaskState", "atlas.store.lifecycles.TaskStatus"),
)

type CardStatus = Literal["pending", "dismissed", "sending", "sent", "failed", "unknown"]

type CardGroup = Literal[
    "settled",
    "in_play",
    "sending_or_unknown",
    "unresolved",
    "may_have_gone",
    "sent_or_failed",
    "known_ending",
    "not_sent",
    "pending_or_failed",
    "in_play_or_dismissed",
    "send_ended",
]

# An approval card is made waiting (`approvals.create_card`). Each move is here because a writer
# makes it; all but `approvals.dismiss`, `undismiss`, `finish`, `settle_unknown` and
# `purchases.settle_waiting` still write their own fenced `WHERE`. The `approval_versions`
# trigger (a migration) spells the `settled` group out itself.
APPROVALS = Lifecycle[CardStatus, CardGroup](
    table="approvals",
    column="status",
    moves={
        # Approved (`approvals.start_sending`, fenced on the card's content revision; an email's
        # save to Drafts claims it so, `email_draft_saves.claim`); the user's no or Atlas
        # withdrawing it (`approvals.dismiss`); a Link purchase Link denied, let expire or failed,
        # or one Atlas can no longer follow (`purchases.settle_waiting`).
        "pending": ("sending", "dismissed", "failed", "unknown"),
        # Brought back to wait again (`approvals.undismiss`).
        "dismissed": ("pending",),
        # How the send ended (`approvals.finish`); a send a restart cut off
        # (`approvals.settle_interrupted`, `purchases.settle_left_paying`,
        # `email_draft_saves.settle_interrupted`); a save to Drafts refused, saved or not known
        # (`email_draft_saves.finish`: waiting again, dismissed, unknown); a send its lost
        # connection turned back, waiting again (`approvals.wait_again`, `returned_cards`).
        "sending": ("sent", "failed", "unknown", "pending", "dismissed"),
        "sent": (),
        # Try again (`failed_cards.try_again`, fenced on the card being shown and its revision).
        "failed": ("sending",),
        # Atlas found out (`approvals.settle_unknown`) or the user said
        # (`action_reviews.resolve`).
        "unknown": ("sent", "failed"),
    },
    groups={
        # Decided or ended: the model hears of it with the session's next user message.
        "settled": ("dismissed", "sent", "failed", "unknown"),
        # Still in play for the work that proposed it: waiting for the user's yes, or on its way.
        "in_play": ("pending", "sending"),
        # On its way, or not known whether it went.
        "sending_or_unknown": ("sending", "unknown"),
        # Waiting, on its way, or not known whether it went: no known ending yet.
        "unresolved": ("pending", "sending", "unknown"),
        # On its way, sent, or not known whether it went: a send that may have reached people.
        "may_have_gone": ("sending", "sent", "unknown"),
        "sent_or_failed": ("sent", "failed"),
        # Ended with a known outcome: sent, failed, or set aside.
        "known_ending": ("sent", "failed", "dismissed"),
        # Known not to have gone: set aside, or failed.
        "not_sent": ("dismissed", "failed"),
        # Waiting for the user's yes, or failed and waiting on Try again.
        "pending_or_failed": ("pending", "failed"),
        "in_play_or_dismissed": ("pending", "sending", "dismissed"),
        # Its yes ran: sent, failed, or not known whether it went.
        "send_ended": ("sent", "failed", "unknown"),
    },
    starts=("pending",),
    # Only a send owes a move. A waiting card expires only in a chat nobody waits in
    # (`chat_approvals.expire`); an unknown one Atlas can't look up waits on the user's word
    # (`checked_sends.lookable`, `action_reviews.resolve`).
    rests=("pending", "dismissed", "sent", "failed", "unknown"),
    literals=(
        "atlas.api.contracts.approvals.ApprovalStatus",
        "atlas.store.lifecycles.CardStatus",
    ),
)

type OpenItemStatus = Literal["open", "fulfilled", "dropped", "not_applicable"]

type OpenItemGroup = Literal["closed"]

# An Open item is added open (`open_items.add`).
OPEN_ITEMS = Lifecycle[OpenItemStatus, OpenItemGroup](
    table="open_items",
    column="status",
    moves={
        # Changed and kept open, or closed with a resolution (`open_items.change`, fenced on the
        # item's revision after checking it is open).
        "open": ("open", "fulfilled", "dropped", "not_applicable"),
        # Reopened by real new news (`open_items.reopen`, after checking it is closed, in the same
        # transaction).
        "fulfilled": ("open",),
        "dropped": ("open",),
        "not_applicable": ("open",),
    },
    groups={"closed": ("fulfilled", "dropped", "not_applicable")},
    starts=("open",),
    # An open item whose tracking is paused or stopped is checked by nothing.
    rests=("open", "fulfilled", "dropped", "not_applicable"),
    literals=("atlas.store.lifecycles.OpenItemStatus",),
)

type OpenItemMonitoring = Literal["active", "paused", "stopped"]

type OpenItemMonitoringGroup = Literal["inactive"]

# An Open item's tracking, added as asked (`open_items.add`, active unless said otherwise). The
# user or Atlas may set it to any of the three with any change (`open_items.change`, `reopen`).
OPEN_ITEM_MONITORING = Lifecycle[OpenItemMonitoring, OpenItemMonitoringGroup](
    table="open_items",
    column="monitoring",
    moves={
        "active": ("active", "paused", "stopped"),
        "paused": ("active", "paused", "stopped"),
        "stopped": ("active", "paused", "stopped"),
    },
    groups={"inactive": ("paused", "stopped")},
    starts=("active", "paused", "stopped"),
    # A setting, not work: each may last.
    rests=("active", "paused", "stopped"),
    literals=(
        "atlas.api.contracts.executions.OpenItemTracking",
        "atlas.store.lifecycles.OpenItemMonitoring",
    ),
)

type ConnectCardState = Literal["waiting", "connected", "not_now"]

# A Connect card is asked waiting (`connect_cards.ask`), and settles once (`connect_cards.settle`).
CONNECT_CARDS = Lifecycle[ConnectCardState, str](
    table="connect_cards",
    column="state",
    moves={"waiting": ("connected", "not_now"), "connected": (), "not_now": ()},
    groups={},
    starts=("waiting",),
    # A waiting card waits on the user's connect or Not now (`connect_cards`).
    rests=("waiting", "connected", "not_now"),
    literals=(
        "atlas.api.contracts.connect_cards.ConnectCardState",
        "atlas.store.lifecycles.ConnectCardState",
    ),
)

type SecureFormState = Literal["waiting", "filled", "declined", "on_screen", "ended"]

# A Secure Form is asked waiting (`secure_forms.ask`), and settles once (`secure_forms.settle`).
# The wire's `SecureFormState` adds `uncertain`, a view of a waiting form whose submission began
# (`api.secure_forms`), never stored, so it isn't named here.
SECURE_FORMS = Lifecycle[SecureFormState, str](
    table="secure_forms",
    column="state",
    moves={
        "waiting": ("filled", "declined", "on_screen", "ended"),
        "filled": (),
        "declined": (),
        "on_screen": (),
        "ended": (),
    },
    groups={},
    starts=("waiting",),
    # A waiting form waits on the user, or on the work it was asked for (`secure_forms`).
    rests=("waiting", "filled", "declined", "on_screen", "ended"),
    literals=("atlas.store.lifecycles.SecureFormState",),
)

type RolodexNoteStatus = Literal["pending", "applied", "rejected"]

# A Rolodex note is left pending (`rolodex_notes.leave`); a reading applies or rejects it once
# (`rolodex_notes.settle`).
ROLODEX_NOTES = Lifecycle[RolodexNoteStatus, str](
    table="rolodex_notes",
    column="status",
    moves={"pending": ("applied", "rejected"), "applied": (), "rejected": ()},
    groups={},
    starts=("pending",),
    rests=("applied", "rejected"),
    literals=("atlas.store.lifecycles.RolodexNoteStatus",),
)

type RunState = Literal[
    "going",
    "answered",
    "waiting",
    "stopped",
    "yielded",
    "failed",
    "superseded",
    "cancelled",
    "crashed",
]

# A run goes (its ending NULL) from `runs.begin` until it ends, once (`runs.end`): however its
# execution ended (`run_record.ended`), or, when the engine stopped without ending it, `cancelled`
# at the next start (`run_record.settle_interrupted`).
RUNS = Lifecycle[RunState, Never](
    table="runs",
    column="ending",
    unset="going",
    moves={
        "going": (
            "answered",
            "waiting",
            "stopped",
            "yielded",
            "failed",
            "superseded",
            "cancelled",
            "crashed",
        ),
        "answered": (),
        "waiting": (),
        "stopped": (),
        "yielded": (),
        "failed": (),
        "superseded": (),
        "cancelled": (),
        "crashed": (),
    },
    groups={},
    starts=("going",),
    rests=(
        "answered",
        "waiting",
        "stopped",
        "yielded",
        "failed",
        "superseded",
        "cancelled",
        "crashed",
    ),
    literals=("atlas.store.runs.Ending",),
)

type TraceCallStatus = Literal["going", "answered", "failed", "cut"]

# A traced model call goes from `traces.begin` until it ends, once (`traces.ended`); one the engine
# stopping cut short is `cut` at the next start (`traces.settle_interrupted`).
TRACE_CALLS = Lifecycle[TraceCallStatus, Never](
    table="trace_calls",
    column="status",
    moves={"going": ("answered", "failed", "cut"), "answered": (), "failed": (), "cut": ()},
    groups={},
    starts=("going",),
    rests=("answered", "failed", "cut"),
    literals=("atlas.store.traces.CallStatus", "atlas.store.lifecycles.TraceCallStatus"),
)

type AllowanceStatus = Literal["reserved", "billed", "uncertain"]
type AllowanceGroup = Literal["unsettled"]

# A hold on spending begins reserved (`allowances.reserve`). The call it was for settles it:
# billed at what it cost, or uncertain when that isn't known (cut short, or a provider that didn't
# say), which a later answer may still bill (`allowances.settle`). A hold the last process was
# still calling under is uncertain at the next start (`allowances.settle_interrupted`). The cloud
# computer's hold is released, billed at nothing, once its time window ends or is retired or a
# new one replaces it, its time billed from the broker's intervals instead (`computer_costs`).
ALLOWANCES = Lifecycle[AllowanceStatus, AllowanceGroup](
    table="call_allowances",
    column="status",
    moves={"reserved": ("billed", "uncertain"), "uncertain": ("billed",), "billed": ()},
    groups={
        # Still counted against a spending cap at the amount it holds.
        "unsettled": ("reserved", "uncertain"),
    },
    starts=("reserved",),
    # An uncertain hold may never hear what it cost.
    rests=("billed", "uncertain"),
    literals=("atlas.store.lifecycles.AllowanceStatus",),
)

type RoutineState = Literal["active", "paused", "stopped", "completed", "expired"]

type RoutineGroup = Literal["live", "over", "held", "not_held", "stopped_or_expired"]

# The goal of a routine Atlas made (`routine_automation.save`; a routine the user made has none),
# changed beside the other stores a routine's state lives in by `routine_states`. An Open item's
# check follows its item (`open_items_control`), and the item's own changes can move it from any
# state to any other the item has. Each move is here because a writer makes it:
ROUTINE_AUTOMATION = Lifecycle[RoutineState, RoutineGroup](
    table="routine_automation",
    column="state",
    key="routine_id",
    moves={
        # Kept by its item's check, a failed check retrying (`_rearm`) or a new goal saved
        # (`routine_edits`); paused (`routine_states.pause`, `hold`); stopped (`stop`, `hold`);
        # a one-off delivered (`finish_one_off`) or its item closed; past its end
        # (`routine_recovery.expire`, a check's `_rearm`).
        "active": ("active", "paused", "stopped", "completed", "expired"),
        # Resumed, or found past its end as it resumes (`routine_states.resume`); its item's
        # Resume (`reactivate`); paused again; stopped; its item closed.
        "paused": ("active", "paused", "stopped", "completed", "expired"),
        # The user's new goal (`routine_edits`) or Resume of its item (`reactivate`); its item
        # paused while no Stop fences it (`hold`); stopped again; its item closed; ended by its
        # end date after the stop that fenced its runs (`routine_recovery.expire`).
        "stopped": ("active", "paused", "stopped", "completed", "expired"),
        # Its item reopened, or its check failed and retries (`_rearm`); a new goal; paused with
        # its item; the user's Stop; its item closed again; a check past its end (`_rearm`).
        "completed": ("active", "paused", "stopped", "completed", "expired"),
        # The user's new goal or Resume of its item; paused or stopped with its item, or by the
        # user's Stop; its item closed.
        "expired": ("active", "paused", "stopped", "completed"),
    },
    groups={
        # Neither stopped nor ended: a Stop or an item's close still has something to end.
        "live": ("active", "paused"),
        # Switching it on can't run it again until the user gives it a new goal or end date.
        "over": ("stopped", "completed", "expired"),
        # Fenced from Atlas carrying it on by itself: only the user brings it back.
        "held": ("paused", "stopped", "expired"),
        # What Atlas may carry on by itself: a check that ran rearms (`_rearm`).
        "not_held": ("active", "completed"),
        # Resume leaves these as they are.
        "stopped_or_expired": ("stopped", "expired"),
    },
    # A routine's goal is saved active; an Open item's check as its item stands
    # (`open_items_control`).
    starts=("active", "paused", "stopped", "completed"),
    # A goal, not a run: a routine may go on, or stay paused or over, for good.
    rests=("active", "paused", "stopped", "completed", "expired"),
    literals=(
        "atlas.api.contracts.routines.RoutineLifecycle",
        "atlas.store.lifecycles.RoutineState",
    ),
)

type RoutineFence = Literal["paused", "stopped"]

# The fence the user's Pause or Stop puts on a routine's runs, Atlas's routines and the user's
# alike (for the user's own it is the only record besides `routines.enabled`): its ready runs wait
# while paused (`routines.blocked`), and Continue and Try again are refused. No row is no fence:
# `routine_states` alone adds a row (`fence`) and takes it away (Resume, Switch on, a new goal).
ROUTINE_CONTROLS = Lifecycle[RoutineFence, str](
    table="routine_controls",
    column="state",
    key="routine_id",
    moves={
        # Paused again (`pause`, `hold`); stopped (`stop`, `routine_recovery.expire`).
        "paused": ("paused", "stopped"),
        # Stopped again. A Pause never loosens a Stop.
        "stopped": ("stopped",),
    },
    groups={},
    starts=("paused", "stopped"),
    # Only the user lifts a fence, by taking its row away.
    rests=("paused", "stopped"),
    literals=("atlas.store.lifecycles.RoutineFence",),
)

type ConnectionState = Literal["connected", "needs_reconnect"]

# A connection is made connected (`connections.save_connection`), and connecting the account again
# connects it whatever it was (`save_connection`'s upsert; `custom_mcp.save` for a custom MCP).
CONNECTIONS = Lifecycle[ConnectionState, Never](
    table="connections",
    column="state",
    moves={
        # Its sign-in refused (`connections.mark_needs_reconnect`, fenced on the connect the
        # refused call read, `connected_at`; a custom MCP's on its credential's generation too,
        # `custom_mcp.refused`); connected again.
        "connected": ("connected", "needs_reconnect"),
        # Connected again; refused again by another call on the same connect.
        "needs_reconnect": ("connected", "needs_reconnect"),
    },
    groups={},
    # A Rerun's throwaway copy puts back each connection as it was (`rerun_state.restore`).
    starts=("connected", "needs_reconnect"),
    # Needs reconnect waits on the user to connect it again.
    rests=("connected", "needs_reconnect"),
    literals=(
        "atlas.api.contracts.connections.ConnectionState",
        "atlas.store.lifecycles.ConnectionState",
    ),
)

type ResearchRunStatus = Literal[
    "waiting", "starting", "running", "done", "refused", "unknown", "not_run"
]

type ResearchRunGroup = Literal["stops_the_rest", "never_ran"]

# A research's run in Clay waits until it is started (`research_runs.begin_research`). Its row is
# (approval_id, part): `research_runs.record_run` moves it with its part in `where`.
RESEARCH_RUNS = Lifecycle[ResearchRunStatus, ResearchRunGroup](
    table="research_runs",
    column="status",
    key="approval_id",
    moves={
        # Asked of Clay, or never started (`clay_research._start_waiting`).
        "waiting": ("starting", "not_run"),
        # Clay gave its id, refused it, or its answer was lost (`_start_waiting`); a start the
        # engine stopping cut off is unknown (`clay_research.carry_on`).
        "starting": ("running", "refused", "unknown"),
        # Its results read, or given up on (`_check_until_done`, `_record_state`).
        "running": ("done", "unknown"),
        "done": (),
        "refused": (),
        "unknown": (),
        "not_run": (),
    },
    groups={
        # A start refused or lost: no run after it starts.
        "stops_the_rest": ("refused", "unknown"),
        # Its companies were never researched.
        "never_ran": ("refused", "not_run"),
    },
    starts=("waiting",),
    rests=("done", "refused", "unknown", "not_run"),
    literals=("atlas.store.lifecycles.ResearchRunStatus",),
)

type CoordinatorReportStatus = Literal["done", "stuck", "failed", "answered"]

type CoordinatorReportGroup = Literal["blocked"]

# A run's report to the Coordinator is made done (`coordinator_reports.report`), stuck (`stuck`)
# or failed (`failed`). `stuck` and `failed` are upserts over the report already there.
COORDINATOR_REPORTS = Lifecycle[CoordinatorReportStatus, CoordinatorReportGroup](
    table="coordinator_reports",
    column="status",
    key="task_id",
    moves={
        # Its run stuck on the user (`stuck`), or failed again once decided (`failed`).
        "done": ("stuck", "failed"),
        # The user answered what it asked (`coordinator_reports.answered`, once the routine is
        # stuck on its question; a run failed since keeps the question).
        "stuck": ("stuck", "failed", "answered"),
        "failed": ("stuck", "failed", "answered"),
        "answered": ("stuck", "failed", "answered"),
    },
    groups={
        # What blocks its routine waits on the user: stuck, or failed again.
        "blocked": ("stuck", "failed"),
    },
    starts=("done", "stuck", "failed"),
    # Stuck and failed wait on the user's answer.
    rests=("done", "stuck", "failed", "answered"),
    literals=("atlas.store.lifecycles.CoordinatorReportStatus",),
)

type RoundSlotState = Literal["skipped", "missed"]

# A Round's slot that didn't run, recorded once and never moved: passed by (`rounds.skipped`, its
# reason kept up to date) or passed while Atlas wasn't running (`rounds.missed`).
ROUND_SLOTS = Lifecycle[RoundSlotState, Never](
    table="round_slots",
    column="state",
    key="occurrence",
    moves={"skipped": (), "missed": ()},
    groups={},
    starts=("skipped", "missed"),
    rests=("skipped", "missed"),
    literals=("atlas.store.lifecycles.RoundSlotState",),
)

type RecordingState = Literal["pending", "transcribing", "ready", "failed"]

type RecordingGroup = Literal["unfinished"]

# A meeting's recording is registered pending (`meetings.register`); `meetings.set_recording`
# moves it for each of its writers.
RECORDINGS = Lifecycle[RecordingState, RecordingGroup](
    table="recordings",
    column="state",
    moves={
        # Transcribed (`api.recordings._process`).
        "pending": ("transcribing",),
        # Transcribed again after a restart (`recover`); done, cut short back to pending, or
        # failed (`_process`).
        "transcribing": ("transcribing", "ready", "pending", "failed"),
        # A speaker renamed (`transcript_handlers.rename_speaker`).
        "ready": ("ready",),
        # Try again (`transcript_handlers.retry_recording`); its audio uploaded again
        # (`api.recordings.upload`).
        "failed": ("pending", "transcribing"),
    },
    groups={"unfinished": ("pending", "transcribing")},
    starts=("pending",),
    rests=("ready", "failed"),
    literals=("atlas.store.lifecycles.RecordingState",),
)

type TaskStepStatus = Literal["started", "completed", "uncertain"]

# A task's step begins started (`tasks.start_step`), or completed when Atlas wrote it without a
# call (`routine_guard`, `event_choice_questions`). Its row is (task_id, call_id), so a move names
# the call in `where`. Its writers don't look where it stands: done (`tasks.complete_step`,
# `step_reconciliation`, `api.reconciliation`) or uncertain (`tasks.uncertain_steps` from
# started; `tool_results`, `action_reviews.settle`, `campaign_operations.mark_uncertain`).
TASK_STEPS = Lifecycle[TaskStepStatus, Never](
    table="task_steps",
    column="status",
    key="task_id",
    moves={
        "started": ("completed", "uncertain"),
        "completed": ("completed", "uncertain"),
        "uncertain": ("completed", "uncertain"),
    },
    groups={},
    starts=("started", "completed"),
    # Nobody may ever learn whether an uncertain step's call went.
    rests=("completed", "uncertain"),
    literals=("atlas.store.lifecycles.TaskStepStatus",),
)

type JobRunStatus = Literal["running", "ok", "failed", "cut_off"]

# A job's run begins running (`jobs.claim_due_job`) and ends once: by its own end
# (`jobs._end_run`), cut off by the next worker that takes the job (`claim_due_job`) or from
# outside it (`jobs.cut_off_run`).
JOB_RUNS = Lifecycle[JobRunStatus, Never](
    table="job_runs",
    column="status",
    moves={"running": ("ok", "failed", "cut_off"), "ok": (), "failed": (), "cut_off": ()},
    groups={},
    starts=("running",),
    rests=("ok", "failed", "cut_off"),
    literals=("atlas.store.lifecycles.JobRunStatus",),
)

type MailboxOrderState = Literal["asking", "unknown", "placed", "failed"]

type MailboxOrderGroup = Literal["in_flight"]

# An Atlas mailbox order begins asking (`atlas_mailboxes.begin`), or unknown when the last process
# paid without beginning it (`recovered`). Each writer fences its own `WHERE`.
ATLAS_MAILBOX_ORDERS = Lifecycle[MailboxOrderState, MailboxOrderGroup](
    table="atlas_mailbox_orders",
    column="state",
    moves={
        # Placed, failed, or its answer lost (`placed`, `failed`, `unknown`); left asking by the
        # last process (`settle_interrupted`).
        "asking": ("placed", "failed", "unknown"),
        # Found or settled (`placed`, `failed`); lost again (`unknown`); proven absent, asked
        # again (`ask_again`).
        "unknown": ("placed", "failed", "unknown", "asking"),
        "placed": (),
        "failed": (),
    },
    groups={
        # Still in flight: nobody knows yet whether it was placed.
        "in_flight": ("asking", "unknown"),
    },
    starts=("asking", "unknown"),
    rests=("placed", "failed"),
    literals=("atlas.store.lifecycles.MailboxOrderState",),
)

type MailboxState = Literal["ordered", "ready", "ending", "ended"]

type MailboxGroup = Literal["live"]

# An Atlas mailbox is bought ordered (`atlas_mailboxes.placed`). Each writer fences its own
# `WHERE`.
ATLAS_MAILBOXES = Lifecycle[MailboxState, MailboxGroup](
    table="atlas_mailboxes",
    column="state",
    key="address",
    moves={
        # Ready to send from (`ready`); its end reached unrenewed (`ending`).
        "ordered": ("ready", "ending"),
        "ready": ("ending",),
        # Ended at the supplier (`ended`).
        "ending": ("ended",),
        "ended": (),
    },
    groups={
        # Still the user's to send from: bought, getting ready or ready.
        "live": ("ordered", "ready"),
    },
    starts=("ordered",),
    rests=("ready", "ended"),
    literals=(
        "atlas.api.contracts.atlas_mailboxes.AtlasMailboxState",
        "atlas.store.lifecycles.MailboxState",
    ),
)

type SavedLoginRowState = Literal["asking", "filling", "filled", "failed", "declined", "ended"]

# A saved login's fill begins filling, an ask before a Vault login fills an unsaved site asking
# (`saved_login_rows._added`). Each settles once (`saved_login_rows.settle`).
SAVED_LOGIN_ROWS = Lifecycle[SavedLoginRowState, Never](
    table="saved_login_rows",
    column="state",
    moves={
        # The user's Allow (`claim`); Don't allow, or the work it was asked for ended.
        "asking": ("filling", "declined", "ended"),
        # Filled or failed; cut off by a restart (`fail_cut_off`).
        "filling": ("filled", "failed"),
        "filled": (),
        "failed": (),
        "declined": (),
        "ended": (),
    },
    groups={},
    starts=("asking", "filling"),
    # An ask waits on the user's Allow, or on the work it was asked for.
    rests=("asking", "filled", "failed", "declined", "ended"),
    literals=("atlas.store.lifecycles.SavedLoginRowState",),
)

type SentMessageStatus = Literal["streaming", "redirected", "steered"]

# How a message the user sent under the desktop's own id landed, as prompt.submit answered: a run
# started on it (streaming), or the run going took it as a correction (redirected, steered).
# Recorded once with the message and never moved (`sent_messages.record`); its row is
# (session_id, client_message_id).
SENT_MESSAGES = Lifecycle[SentMessageStatus, Never](
    table="sent_messages",
    column="status",
    key="session_id",
    moves={"streaming": (), "redirected": (), "steered": ()},
    groups={},
    starts=("streaming", "redirected", "steered"),
    rests=("streaming", "redirected", "steered"),
    literals=("atlas.store.lifecycles.SentMessageStatus",),
)

type WriteUpPartsState = Literal["ready", "failed"]

# A write-up's reading into parts, kept ready (`write_ups.keep`) or failed
# (`write_ups.keep_failed`).
WRITE_UP_PARTS = Lifecycle[WriteUpPartsState, Never](
    table="write_up_parts",
    column="state",
    key="write_up_id",
    moves={
        # Read again: a failed try counted (`keep_failed`), or kept in its place (`keep`, which
        # deletes the failed row and adds the ready one).
        "failed": ("failed", "ready"),
        "ready": (),
    },
    groups={},
    starts=("ready", "failed"),
    # A reading that keeps failing stops being tried (`api.write_up_parts`).
    rests=("ready", "failed"),
    literals=("atlas.store.lifecycles.WriteUpPartsState",),
)

DECLARED: tuple[Lifecycle[Any, Any], ...] = (
    TASKS,
    APPROVALS,
    OPEN_ITEMS,
    OPEN_ITEM_MONITORING,
    CONNECT_CARDS,
    SECURE_FORMS,
    ROLODEX_NOTES,
    RUNS,
    TRACE_CALLS,
    ALLOWANCES,
    ROUTINE_AUTOMATION,
    ROUTINE_CONTROLS,
    CONNECTIONS,
    CAMPAIGNS,
    CAMPAIGN_OPERATIONS,
    CAMPAIGN_CRM_EVENTS,
    CAMPAIGN_CONTROLS,
    RESEARCH_RUNS,
    COORDINATOR_REPORTS,
    ROUND_SLOTS,
    RECORDINGS,
    TASK_STEPS,
    JOB_RUNS,
    ATLAS_MAILBOX_ORDERS,
    ATLAS_MAILBOXES,
    SAVED_LOGIN_ROWS,
    SENT_MESSAGES,
    WRITE_UP_PARTS,
    SECRET_REQUESTS,
    FINANCIAL_CARDS,
    COMPACTION_ATTEMPTS,
    DEMONSTRATIONS,
    WORK_AREAS,
    CARD_WORK_AREAS,
    WAKE_UPS,
    FAILED_YESES,
)
