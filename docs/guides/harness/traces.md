# Runs, Traces and Reruns

Run records, Traces of every model and tool call and how long they are kept, desktop beats, run marks, Rerun and test sets. Moved from `atlas/harness/AGENTS.md`.

- **Copies go to the user's own Langfuse, off until they set one up** (`langfuse_config.py`;
  `docs/adr/2026-12-03-a-self-hosted-atlas-copies-traces-only-to-the-users-own-langfuse.md`).
  `atlas langfuse set <address>` takes the project's public and secret keys on stdin (asked for
  at a terminal, the secret unechoed), refuses an address that isn't http(s) or keys that
  aren't `pk-lf-`/`sk-lf-` before writing anything, then saves the address in config.yaml's
  `langfuse:` and the keys in the profile's key file (`paths.key_file`, 0600, its other lines
  kept byte for byte); `atlas langfuse off` takes both out. The engine copies every
  `trace_copy.EVERY` seconds and reads both files at each copy (the key file's keys before the
  environment's), so either takes effect within seconds, with no restart. `atlas langfuse check`
  sends a canary run to that Langfuse and removes it (`langfuse_check.py`), leaving only an empty
  `conformance` test set. Traces recorded while it was off wait in `trace_outbox` and go once it
  is on; copies already in Langfuse stay there after `off`.
- **Every run is recorded** (`run_record.py`, `store/runs.py`;
  `docs/adr/2026-10-17-traces-stay-in-the-profile-and-copy-to-a-private-langfuse.md`). As a
  task's execution starts, `Agent._task_events` begins its run (session, task, trigger, toolset,
  surface, prompt version, model, start) and sets `runs.current`, which everything the run does
  inherits; on the user's Claude or ChatGPT subscription the runner names the plan's model once
  Claude Code or Codex starts the turn (`runs.ran_on`), the engine's JSON log lines included (`atlas/log_lines.py`); however it ends, the row
  gets its ending (`answered`, `waiting` with the wait reason, `stopped`, `yielded`, `failed`
  with why, `superseded`, `cancelled`, `crashed`) and its calls' usage; a run the engine was
  killed during ends `cancelled` at the next start, at the last moment it recorded
  (`run_record.settle_interrupted`). A run that crashed or was killed has no last event to say
  what it used: its row carries the sum of its recorded calls (side calls among them), and its
  marks are flagged as any ended run's; a crash's traceback is logged once, as an ERROR stamped
  with its run and session (`run_record._logged`; the chat's catcher then logs one line without
  it, `run_record.logged_with_its_run`). Always on, no switch.
  A Subagent's run names its parent task's newest run (`parent_run_id`); a routine's run names
  its routine and occurrence (`routine_runs`). `atlas trace list [--trigger] [--jobs]` reads them;
  `--jobs` adds the job runs and the side calls made outside any run (`side:<id>` to show one).
  To go from "user X hit a bug around time T" to the run: `--since` and `--until` list that
  window's runs oldest first (UTC unless an offset is written, such as `2026-11-10T16:00+02:00`),
  `--session <id or 8+ of its first characters>` one session's, and `--grep <words>` the runs
  whose Trace holds the words, in any letter's case: what the user wrote to start the run or sent
  while it went (a correction steered into it; `user_messages_by_time` reads only those), the
  values a model call's output holds (its answer, its tool calls' names and arguments, its
  reasoning, never the keys they are stored under), and a tool call's arguments (whole, key names
  too) or result, however JSON escaped them. SQL `LIKE` finds the rows that may hold the words and
  Python confirms each (`store/trace_words.py`); fast within a window, and a second or two
  unwindowed on a gigabyte profile, more for a word every output's keys hold. With `--jobs`,
  `--grep` searches the job runs' and side calls' model calls too (a coding job's among them);
  `--jobs` refuses `--session` and `--failed`, which only runs have. `--limit` is 1 or more.
  `trace timeline` takes `--until` too.

- **Every model call is traced** (`store/traces.py`). `OpenAITransport.stream` builds one body
  (`_body`) that it both sends and records before sending (`traces.begin`, under `runs.current`
  or, outside any run, the transport's own database), then records how it ended: `answered`,
  `failed` with OpenAI's status, code and message, or `cut` (a Stop or correction) with the text
  that streamed, or, with no end time, the engine killed during it (`traces.settle_interrupted`
  at the next start); its output, usage and start, first-token and end times. The instructions, each
  input item and the tools are stored once by fingerprint in `trace_texts`, which nothing but
  Traces uses, so a prompt rebuilt or a history pruned never changes what a Trace recorded. Every
  text but a reasoning item is scrubbed of secrets, including nested JSON escaping; trusted
  credential revisions invalidate cached scrubbing (`text_security.redact` and any key-file
  value in the environment); nothing else is masked. A picture is kept only as its media type,
  size and fingerprint. A video Subagent's Gemini call (`GeminiTransport._stream`) is traced the
  same way, held against the spending cap (`allowances.reserve`) and priced from
  `pricing.PRICES`: its Trace keeps Gemini's system instruction as `instructions`, its contents
  as `input` and its `generationConfig`, each as sent, and its `scope` (`<profile>:<cache_scope>`,
  which an OpenAI call sends as its prompt cache key); its video (`inline_data`) is kept only as
  media type, size and fingerprint; it ends `failed` with Gemini's status, its `status` word
  (`INVALID_ARGUMENT`) as the code and its message. Its usage is Gemini's `usageMetadata`: the prompt count holds the cached tokens, which
  come off it once, and Gemini counts its thinking (`thoughtsTokenCount`) apart from the answer
  (`candidatesTokenCount`) and bills both as output, so its output is their sum, the thinking
  among it as reasoning, as `Usage` counts it. A single-call Rerun of it refuses
  (`rerun.NotRerunnable`). In Langfuse a call's output goes as its answer and reasoning buckets
  (`trace_spans._usage_buckets`); a call recorded with more reasoning than output (a provider
  counting them apart, or a Gemini call recorded before its thinking counted as output) sends its
  answer bucket as 0, never negative, with a WARNING each time it is built. `record_usage` labels
  the call it records (`call_id`, the `ModelReply.call_id` its transport traced: the kind and
  stored reply), so side calls show under the run they served. `atlas trace show <run>` prints a run call by call
  (`atlas/trace_view.py`). A paid call that isn't a model's reply is traced the same way by
  `store/paid_calls.py`, with its kind and cost: a picture GenerateImage made (`image`, under its
  run, so `atlas trace show` lists it with its cost beside the run's model calls, $0 for one the
  user's ChatGPT plan made) and a voice
  memo's speech (`speech`, a side call). A picture's description stays in its call's Trace: the
  call is its run's, so it goes with its session, as the tool call's arguments holding the same
  words do. A voice memo's speech has no session and outlives its chat, so it keeps only the
  stretch's length and voice (`719 characters as aura-2-thalia-en`), never its words. A picture
  OpenAI delivered without reporting its usage was charged, so it is recorded at what it was
  held at (the task's spending keeps that hold as uncertain); one cut short or never answered
  costs $0, as a model call cut short does. The run's own line still totals only its model calls,
  as it does for a side call such as Auto Review's, however the run ended (a crashed or killed
  run's sum of its recorded calls leaves pictures and speech out); `atlas cost` and the spend
  alarm (`run_metrics`, `trace_calls.cost_usd`) count both. A Rerun refuses a picture or speech
  call, which isn't a model call (`rerun.NotRerunnable`). A failed one leaves a WARNING line with
  the provider's status and message, scrubbed, stamped with its run. A model call's spending
  hold settles however the call ends: one that breaks before it is sent (its Trace couldn't be
  begun) settles at $0 (`OpenAITransport._stream`, `GeminiTransport._stream`).
  Each tool call is traced as its result is
  saved (`tool_results.save_result` → `traces.tool_called`): its arguments, the result exactly as
  the model is sent it (bounded, previewed or noted), whether it worked, whether its result says
  it failed though the tool said it worked (`failed_in_its_result`), and its start and end; a
  call a stop or guardrail kept from running starts and ends at once. What a card's press
  carried out runs outside any run (`ApprovalDesk._execute`), so the desk records it in the
  proposing run's Trace as a tool call of its own (`api/card_press_traces.py`,
  `traces.card_pressed`): named for the card's kind (`email.send`), the card's payload as
  carried out, how it ended (`status`, `outcome`, `problem`, the result's id and link), from its
  decision until it ended; a Deny, an expiry or a cancelling message too, as not ok and never run
  (`traces.never_ran`, which no `tool_failure` counts). Its call id `card:<card>:<decided at>`
  is one per execution: written again (a restart finishing it, a publish after) it keeps the
  first record that says how it ended; one Atlas can't tell went yet is replaced. The proposing
  run is the one whose tool call proposed the card, else the run of its session or task going
  when it was made; a card no run made, or whose run went with its session, records nothing.
  `atlas trace show` lists them after the calls ("carried out on its card's press"), and
  `atlas trace timeline` says when each card was decided and when its press ended, with its
  problem. A failed one marks an ended run `tool_failure` (`run_marks.flag_tool_failure`). A
  press never travels in its run's copy (`trace_spans.run_spans` leaves it out): the copy alone
  sends it, alone, into the run's trace (`trace_outbox.queue_card_presses`,
  `trace_spans.tool_spans`, under the run's root with the run's shared attributes), once its
  record is final (one Atlas can't tell went yet is never sent), never copied
  (`trace_tool_calls.copied_at`, -1 when someone discarded it), and its run has ended with no
  copy of its own still waiting, so the root span arrives first; a run whose copy Langfuse
  refused holds none back. Its record decides what goes, not the API process, so no race can
  lose a press or send it twice, and a release that drops outbox items it doesn't know loses none.
  A Trace goes with its session, and a coding job's calls with the chat that launched it:
  deleting the session cascades to its runs and their calls, deletes the model calls of every
  coding job its tasks or its Subagents' tasks launched and their copies waiting
  (`traces.forget_coding_jobs_of`), then drops each text only they named
  (`traces.texts_of_runs`, `traces.drop_unused_texts`), and queues their copies in Langfuse for
  deletion, any test item made from them too (`trace_outbox.queue_deletion`); `rep.forget` deletes every
  Trace and copy (`forget_all`). Langfuse keeps a copy 90 days (`trace_outbox.KEPT_THERE`, our
  own expiry: its retention setting is paid), its test items kept; job runs' calls and side
  calls, which have no session, last 90 days in the profile too (`traces.drop_job_calls_before`).
  A side call made outside any run or job reaches Langfuse too: the copy queues each one
  settled and never copied, oldest first (`trace_outbox.queue_side_calls`; one still `going`
  waits, one the engine was killed during goes once `settle_interrupted` cuts it, one answered
  waits up to a minute for its caller to record its kind; one waiting already or refused is
  passed over, so refused ones never hide newer ones). Side calls made before this was built
  are never copied (the migration marks them -1). A coding job's calls through the model relay carry
  their coding job (`trace_calls.coding_job_id`) and go as one trace
  (`trace_spans.coding_job_spans`): named `coding job: <title>`, the profile its user, the
  launching chat its session, the coding job, its task and the run whose tool call launched it in
  its metadata. Langfuse files a span sent again as a second copy, so a coding job's root span
  goes with its first export only (its end is that export's last call) and each later export
  carries only calls never taken (`trace_calls.copied_at`, set once Langfuse took them; -1 when
  someone discarded the calls a refused export carried, never the job's calls made since). Every
  other side call is a trace of its own named for its kind (`trace_spans.side_spans`). Their
  copies expire after 90 days, and deleting the launching chat or Forget everything deletes
  them, an export in flight fenced by the exact calls it carried
  (`trace_outbox.after_side_export`).
  Langfuse files a span sent twice as two, so an export is sent at most once
  (`integrations/langfuse.py` says which failures it may have taken): one whose request went out
  and whose answer was lost or broken (a read timeout, a 500, 502 or 504, a success that isn't
  JSON) counts as sent, its spans copied, with a WARNING naming the item and trace; Langfuse may
  then be missing it, which `atlas trace size` and `atlas.langfuse_maybe_missing` count. One
  that certainly never arrived (no connection, a 4xx, a 503) waits for its retry. A deletion, an
  expiry or a score is the same however often it goes, so it is always tried again. A session
  Atlas started itself goes 30 days after its
  work ended, Trace and copy with it, unless something still shown reads it
  (`api/finished_work_expiry.py`, `store.finished_work`;
  `docs/adr/2026-11-05-atlas-own-finished-work-goes-after-30-days.md`), so a Rerun of Atlas's own
  work reaches back 30 days; the user's chats keep theirs until deleted.

- **The desktop's timings** (`desktop.beats`, `store/desktop_beats.py`): a Compose press's key,
  working, sent, answered and typed, each with its session, join the run of that session that
  covers them (from the run before's end to the run after's start). So does an error the desktop
  logged (`desktop.error`, up to 4,000 characters, scrubbed again as it is stored), when the main
  window's page logged it, under the chat open in it then; one with no chat open, from main or
  another window, or naming a session the store no longer holds (`desktop_beats.keep` stores that
  as none) has no session, shows only in `atlas trace timeline`, and is deleted after 90 days in
  the pass that drops job runs' calls
  (`desktop_beats.drop_sessionless_before`, `proactive/trace_copy.py`).

- **Marks** (`store/run_marks.py`). As a run ends, its Trace's flags mark it (`model_error` and
  `length`, of its own calls, not a side call's; `tool_failure`, a result that says it failed
  included; `stopped`; `corrected`, a call of its own the user's correction cut short in a run
  they didn't stop; `stalled`, `budget`). A traced call records as it begins whether it is its
  run's own (`ModelRequest.runs_own`, which every request sets and only the loop's sets true) and,
  once a correction cut it, `redirected` (`traces.redirected`, as the run takes the correction,
  naming the call by the id its stream's `CallTraced` gave); a call cut by a Stop, a
  time limit or the engine stopping is only `cut`. The user's thumbs on its reply mark the run that
  answered (`reply.rate`: 1 up, 0 down, off with None). Each mark goes to Langfuse as a score on
  the run's trace, a changed one replacing it. `atlas trace list --failed` is the failing runs,
  oldest first: failed, crashed, a model or tool failure, or a thumbs-down.
  `atlas trace size` says how much they hold (its calls are model, picture and speech calls
  together; `atlas trace timeline`'s job lines count model calls alone). Each run also records once what it began from
  (`runs.Start`: its message, the accounts connected, memory's words), for a whole-run Rerun. A
  run of Atlas's own work loses its start 7 days after it ended (`finished_work.START_KEEP_DAYS`,
  `traces.forget_starts`, in the expiry pass), its calls kept; one that failed, came out failed
  or stuck, carries a mark a person gave or a `stalled` or `length` mark
  (`finished_work.MARKS_KEEPING_THE_START`), or was Rerun for a test set keeps it as long as its
  work. Saving a run in a test set marks it (`run_marks.TEST_SET`).

- **Rerun** (`atlas/rerun.py`, `atlas/rerun_run.py`, `atlas rerun`). One call: its recorded
  body sent again, or with other instructions; a picture is left out and said so. A whole run:
  on a throwaway copy of the profile (ATLAS_HOME set to it while it runs), `Agent(tool_answers=)`
  answers every tool call from the Trace (the first unused recorded call of that tool with the
  same concrete arguments) and no tool runs; recorded results reach the model byte for byte,
  with their original evidence and end-of-run behavior. A call the Trace never recorded ends the run there
  (`ends_run`) and the Rerun says what it wanted. Nothing of the user's changes; the model calls
  are live, on the key of whoever runs it. Test sets (`atlas/trace_sets.py`): `atlas trace save
  <run> --set <name>` makes a Langfuse dataset item naming the user and run (its recorded answer
  the expected one, no more of the user's words); `atlas rerun --set <name>` Reruns each whole from
  its profile and records the results there as an experiment (v4's OTel experiment attributes).
  Each experiment is tracked before export, expires after 90 days and is deleted with its source
  session. Exports, score writes and dataset saves recheck the source after successful or uncertain sends and
  requeue deletion when it vanished while the send was in flight; job exports fence their exact
  call identities across Forget everything. Outbox identities never get reused by late
  acknowledgments. A copy that fails in Atlas itself (a Trace it can't read back) waits for its own retry and holds up none behind it; a job run whose process was killed during it is queued by the engine's first copy after (`trace_outbox.queue_jobs_left`). Whole-run Reruns restore recorded settings, accounts, full task authority and
  active history (`rerun_state.py`, captured by the run's record) before rebuilding today's prompt, reinserting recorded text rows after pruning.
  Older Traces without that full versioned snapshot refuse whole Reruns, as does a run of
  Atlas's own whose start went after 7 days (saying so); its single calls still Rerun. Later real-family Stop
  flags are cleared only in the throwaway copy, so historical child replay can proceed while
  the real Stop remains intact.
