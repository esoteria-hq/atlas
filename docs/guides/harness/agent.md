# The Agent

The harness's public face: `Agent(...)`, `Agent.run(...)`, `Run.events` and its events, `request_guard`, and edit and regenerate. Moved from `atlas/harness/AGENTS.md`.

- **Public face.** `Agent(connection, openai, language_model=, profile=, clock=, on_title=,
  providers=, devices=, cloud_computer=, web=, blitz=, transcriber=, after_run=)` (`providers`,
  `devices`, `cloud_computer`, `web`, `blitz` and `transcriber` pass through to every tool call untouched,
  with the run's `trigger`;
  `after_run(session_id)` is awaited when each run ends, however it ends, Compose's included,
  with the session whose browser the run used (a computerUse Subagent's parent's,
  `tasks.browser_owner`), which `create_app` sets to the cloud computer's `release`; a run that
  completes first publishes each file its answer names on a `MEDIA:` line that its task hadn't,
  through `PublishFile` by the registry, `named_files.py`, with paths parsed by
  `media_lines.py`; paths compare in the one spelling published files record,
  `published_files.normal_path`, and a name retyped but for case and separators is the one
  published file in that folder it fits, as the desktop's card shows it) and
  `Agent.run(session_id, text, trigger=, toolset=, truncate_before=None, instructions=None,
  model_text=None, pictures=()) -> Run` (`model_text`: what the model reads in place of `text`,
  which is still what the user's message stores and shows; Compose frames the user's words with
  the screen. `pictures`, already prepared by the caller (`atlas.pictures.prepared`), go after
  it as input images through `RunContext.pictures` and `Message.pictures`, on that run's calls
  and the session's later runs while the engine keeps them (`sent_pictures.py`: in memory only,
  within `BUDGET`, the sessions used least recently forgetting first, a deleted session's
  forgotten), so each request still starts with the last one; they are never stored, so after a
  restart the message goes with its words alone. `from_atlas=True`:
  `text` is Atlas's own words on what started the run, such as a wake-up's account of the change
  it noticed; stored with `DisplayMetadata(from_atlas=True)` and recorded as no direction, so
  `task_directions.rep_instructions` has none for it. `surface=`: the surface section a new session's
  prompt is built with when it isn't its trigger's, kept as `sessions.surface` for every rebuild:
  a card's discussion is a job that reads Chat's). It stores the user's message before returning (`Run.message_id`: the message the run came on, an answer's own). A run queued
  instead of started (`run_admission`: any while Forget everything runs, a new top-level one past
  the work limits) ends at once on the line its chat is told, and Task recovery starts it later
  with the pictures it came with. `Run.events` is an async iterator of
  `RunEvent`s (`events.py`: `MessageDelta`, `MessageSent` (a SendToUser call that worked, or
  the words a run that talks through it ended on unsent, `speaking.py`), `StatusLine` (the
  same runs' Status line, set or cleared), `ToolStart`, `ToolWaiting`, `ToolComplete` (both
  stamped `at` from `run.now()`), `Thinking` (one reasoning summary part as OpenAI wrote it, for
  the API to word for the step line; the transport keeps every part in the call's Trace too,
  `traces.Output.reasoning`, never resent), `Compacting`, `Compacted` and `CorrectionTaken`, then always one `MessageComplete`, whose `status` is how
  the run ended: `complete`, `error`, `interrupted` or `yielded`), and `Run.control` stops it or hands it
  the user's corrections. Work that follows a run
  (a session's title) starts only once it ends. The caller keeps a session to one run at a
  time. `Agent.name_waiting_chats()`, called as the engine starts, names the user's chats still
  without a name (`titles.py`). `loop.py` is the tool loop: call the model, run the calls it makes, repeat until it
  answers without one. `Agent.request_guard(task, name, arguments)` passes an exact preparatory
  read through the same gate as a tool call (`request_scope.check`), returning its current
  dispatch guard or refusal without reaching the requested source.

- **Edit and regenerate deactivate, never delete.** `truncate_before` names an active user
  message: it and every message after it by id, whatever the role (tool calls and results
  too), get `active = 0` (`store.sessions.deactivate_from`) in the same transaction as the new
  message, so they are never sent or shown again. The frozen prompt and pinned tools stay as
  they are, and so does compression's summary. A compacted message can't be edited
  (`CompactedMessage`, which says so).
