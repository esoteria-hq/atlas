# Tasks and questions

Where task, approval and computer behaviour is defined, compaction and task continuity, Task to-do lists, and answering a chat's questions (`task.answer`). Moved from `atlas/api/AGENTS.md`.

Current task/approval/computer behavior is defined by `docs/specs/2026-10-10-atlas-task-runtime.md`
and `.scratch/cloud-computer-reliability/spec.md`. The controlling action policy is
`docs/specs/2026-10-15-requested-work-autonomy.md`: supported requested reversible edits run
within checked scope, as do permitted research/navigation and private preparation. Outbound
communication, sharing and campaign sends require their action-specific card; protected and
unknown effects retain review or refusal. Connected research credits may execute within scope.
See `docs/adr/2026-10-15-requests-authorize-ordinary-work.md`. Protected login requires explicit
Take over and Hand back. Durable tasks and general subagents operate independently of a Device.
Routine configuration and execution delivery also follow
`docs/specs/2026-10-11-routine-chat-and-results.md`: user-accepted configuration and durable
routine results/questions on Approvals.

## Compaction and task continuity

Implemented behavior and per-call bounds: `docs/specs/2026-10-11-atlas-compaction-continuity.md`.
All agent surfaces share task-scoped summary coverage and retained source retrieval. A 90-call
quantum emits typed `yielded` with empty wire text, saves progress and fairly resumes the same
task. Task panels show checkpoint generations quietly; chat/meeting remain attached and Compose
keeps its listener through yields and disconnects. Compose submit carries its replay epoch/cursor;
authenticated session resume/replay can observe Compose but prompt/history editing stay chat-only.
Durable snapshots distinguish pending ready/provider retry work from final completion. Stop and
protected/uncertain state fence rewriting and requeue. Persistent stall/backoff evidence is reset
by authenticated Continue/new direction, never by scheduler ticks. Model/tool costs remain tracked.
Routine observations and staged progress/quiet delivery survive automatic checkpoint claims;
explicit Continue/new authenticated direction reconsiders quiet delivery.

## Task to-do lists

See `docs/specs/2026-10-11-atlas-task-todos.md`: optional durable Task-local TodoWrite progress,
revision/owner/direction fences, bounded current context and read-only shared Task panels.
Statuses are recorded claims; plans, goals and new completion/continuation rules are deferred.

## Answering a chat's questions

Held question replies use the existing `task.answer` task/question fence even for a root chat.
Only a non-card root in a stored chat may carry ordinary unbound same-session uploads;
`task_inputs.for_answer` rejects any execution-input binding there, while card and subagent
questions retain their exact binding rules. `chat_question_answer.py` prepares ordinary chat
file context/pictures, then rechecks the current waiting task/question after that await and
admits the normal chat continuation without yielding before message persistence and start.
Refusal leaves history/authority unchanged. Compose remains read-only on the chat socket.
An accepted `task.answer` in a chat session keeps the question it settled
(`store/chat_question_answers.py`, `task_methods.answer`): what each question asked (its words
and options, as `task.questions` read them before the answer) and the answer to each, from
`answers` (one per question, as the settled line says it) or else `text` as the one answer (an
answer said aloud). Kept once per task and question; an answer refused keeps nothing.
`task.answered {session_id}` returns them oldest first (`ChatQuestionAnswer {task_id,
question_id, questions, answers, answered_at}`), so the desktop's "Question · Your answer" line
outlives a reload. A chat's question id is its `ask_user` step's call id, which the reply that
asked holds.

Ordinary-chat optional questions (no longer asked: a chat's question is a SendToUser widget that ends the turn, docs/adr/2026-11-02-a-question-goes-last-and-ends-the-turn.md; one stored before is still answered) are durable in `store/chat_questions.py`; `TaskView.optional_question_id` identifies the exact current question and `task.questions.blocking` distinguishes it from a required wait. `chat_clarifications.py` admits `task.answer` as a Correction while running or resumes the same completed task for refinement, including file and picture inputs. Stop, newer task/direction and replaced or consumed question invalidate old answers. The answer is recorded, for the model and as direction, as the answer to its question ("The user's answer to …"), since mid-run it can land many steps later; it refines the work rather than redirecting it, so the work's cards keep waiting for their yes (`resume_answer(keep_cards=True)`). Correction history carries the files attached to that exact message. Optional questions do not create Needs you marks.

`task.answer` requires the exact current question identity, including required questions in a
plain root chat. A missing identity is refused without settling whichever question is now current;
new ordinary chat text continues through its separate prompt admission.
