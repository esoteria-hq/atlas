# Stop, Restart yield and Corrections

What a Stop cuts and keeps, a restart yield, and corrections. Moved from `atlas/harness/AGENTS.md`.

- **Stop** (`control.py`, Hermes's interrupt): `RunControl.stop()` cuts the model call in flight
  short (its task is cancelled, which closes the stream and aborts the request) and no model call
  or tool starts after it. A tool that has started always finishes and keeps its result: it may
  already have acted, and tools run on the event loop, so a stop is only seen between them.
  The exceptions are a tool waiting to try a busy provider again and a browser tool waiting on
  the cloud computer (`RunControl.stopped`, handed to tools as `ToolContext.stopped`): a busy
  provider's wait ends at once, as the refused try did nothing, and its `ToolWaiting(call_id,
  None)` comes before the step's `ToolComplete`; a wait on the cloud computer ends at once with a
  failed step, whatever the cloud computer then does.
  The run then saves what the cut call finished as an assistant message marked interrupted
  (`DisplayMetadata(interrupted=True)`), shaped as a finished reply is: its finished
  reasoning items in order, its words (empty when nothing streamed), its finished function
  calls. Calls go only with their reasoning: cut while reasoning with no item finished, it keeps
  its words alone (Hermes), and reasoning is never kept without a call. Every call without a
  result gets a
  synthetic one, after Hermes's, that says what comes next, said once, with the first call kept from running (`[Stopped by the user: memory did not run. Run
  nothing else from before the stop unless the user asks again; …]`, or "was not started" once
  some of its round ran), reported as a failed step ("Not run:
  you stopped Atlas."). It ends `MessageComplete("interrupted", text)` with the cut call's text
  and the finished calls' usage. A stop that lands after the call's whole reply arrived (while
  its stream closes) cuts nothing: the reply is saved with its usage, and the stop is seen
  before its first tool call. A correction the run hasn't taken yet is refused ("You stopped
  Atlas before it read this message."). A title call or the memory upkeep is its own
  task and never cut short by a stop.

- **The user's Stop leaves a hand-over alone.** The user's own Stop in the chat or on a task and a
  parent's StopSubagent (`tasks.stop(..., keeping_hand_overs=True)`) skip a helper below it
  waiting on the user's Hand back and every task between that helper and it:
  their rows stay as they were, a running turn among them is cut short by its control and ends
  waiting on the helper again (`task_endings.finished`), and Hand back carries the helper on to
  report. Only the user's press ends a hand-over, as Grok Bot's Stop reaches only a turn in
  flight. A stop of the helper itself still ends it, and every stop of Atlas's own (a withdrawn
  card, a retired profile, the Coordinator dropping a report, an expired brief, a fence, deleted
  work) ends everything under it, as Grok Bot's deletion forgets the hand-over: work that is over
  must not carry on, or wait for ever, after the user's press. StopSubagent names a helper it left in `not_stopped`, in the words it
  uses for one it was asked to stop.

- **Restart yield** (`RunControl.yield_for_restart()`, from `Agent.yield_for_restart()` as the
  engine stops): unlike a stop, nothing is cut short. The model call or tool going now finishes
  and keeps its result; no step starts after it. The calls its last model call made that haven't
  started are answered "Atlas restarted before this step ran", so the next run makes them again
  if they are still needed. The run ends `yielded` (`MessageComplete.restarting`) and
  `tasks.requeue` gives the task back ready and unowned, with no checkpoint: the next engine
  carries on from the saved history (`task_endings.yielded`). A question, sign-in or Connect
  card the run raised first keeps the task waiting on it instead. A finished answer stands: no
  to-do reminder or Connect-card answer call follows it. A correction is refused
  (`RESTARTING_FIRST`): the run is giving its task back, so it would never read it. A run that starts after
  the call yields before its first model call. A Stop wins over it.
  A run whose task lease ran out yields the same way (`task_endings.lost`, read before each
  turn, each round of calls and each closing call): the engine stalled past the 60 seconds
  (`tasks.claim`), and `tasks.heartbeat` never renews a lapsed lease, so the run gives the task
  back and a later pass takes it up again, as after a restart. Only a run that lost its task
  otherwise (the user's Stop, another engine's claim) stops.

- **Corrections** (Grok Bot's steer inbox, docs/adr/2026-11-04-a-message-sent-while-atlas-works-waits-for-the-step.md):
  the user's message while a run works goes to
  `RunControl.correct(text, told) -> Correction(text, status, taken, told)` (`told`: what the
  model reads in its place, when the words were said over Atlas's window with what it showed;
  the stored message keeps the words). It waits for the step going (`steered`): a model
  call, a compression or a tool finishes and is kept, and a reply that would end the run goes on
  to read it. The one exception (`redirected`,
  docs/adr/2026-11-07-a-message-sent-to-a-stuck-model-call-cuts-it-short.md): a model call stuck
  `control.STUCK_SECONDS` (30) without an event from the model is cut short for it, as Grok Bot
  ends a step stuck on an unresponsive model for a new message. The stream tells
  `RunControl.heard` of each event (`OpenAITransport.stream(heard=)`, `model_call_limits.watched`'s
  `on_event`); a keep-alive line is none, and a model thinking quietly is never stuck. Only the
  loop's own calls may be cut so (`model_call(cut_when_stuck=True)`), never a checkpoint call.
  The cut call's shown words are kept as a stop keeps them and its calls answered
  "[Tool execution cancelled — memory was skipped. The user sent a new message]", "Not run: you
  sent a correction." (`stopped_calls.cut_short`).
  Stored history from before the terminology change (the old out-of-band marker, cancelled
  calls, compression's old summary frame, the routine confirmation and files notes, the old
  `[Connected: …]`/`[Approval outcomes: …]` lines) was rewritten once by
  `202610161805_the_user_in_stored_history.sql`; only the new words are read. Corrections
  stored wrapped in the out-of-band markers were unwrapped by `202610311500_plain_corrections.sql`.
  Before every
  model call, after any compression, the run stores every correction waiting
  (`corrections.take_corrections`), in order, as a
  user message (`DisplayMetadata(out_of_band=True)`, its sent copy with the `[Now: …]`
  line), resolves each `taken` future with the stored id, yields one turn of the event loop so
  each waiting submit answers first, then reports `CorrectionTaken`; the call reads them. A
  correction is a plain user message wherever it lands, right after tool results too, as Grok
  Bot delivers a message sent while it works: tool results are their own wrapped items
  (`source_evidence.tool_result`), so nothing in them can pass for the user, and the prompt
  needs no note for it. A correction still waiting when the reply would end keeps the run going
  (during a checkpoint call, regenerate the private checkpoint under the new direction); one waiting when the run ends
  otherwise is refused. One run, one `MessageComplete`. Tools run on the event loop, so today a
  correction is never seen mid-tool: one sent during a tool lands as the next model call starts.
  A correction may supply a synchronous `prepare` callback. The loop invokes it only when taking
  the correction, inside the transaction that saves that user message; its returned text is what
  the model reads. `CorrectionRefused` rolls back that correction and rejects its submit without
  recording words or effects; other queued corrections remain ordered. Stop/end before taking
  never invokes preparation. API routine revisions use this for confirmed cancellation facts;
  ordinary corrections retain their existing immediate withdrawal and authority behavior.
