# The safety check reads four origins and answers four decisions

The safety check before an action (`atlas/harness/request_scope.py`) used to read every saved
direction as the rep's words, so a routine's accepted requirements, its inherited limits and a
wake-up's purpose all looked like the user speaking, and its overlapping `allowed`,
`review_required` and `execute_stacked` flags were each read differently per tool. It now reads
one authority contract, shared with the Task note under the same keys
(`atlas/harness/task_authority.py`): an `origin` (`user_request`, `routine`, `task_continuation`,
`atlas_initiated`), the user's own directions apart from the routine's mandate, Atlas's fixed
standing purpose and the trigger (evidence only), the accepted quote read from the server's
records (never a tool argument), limits carried down, and each tool's reach from its registered
metadata. It answers one of `proceed`, `card`, `deny` or `needs_context` (with who settles it:
Atlas inspects and calls again; the user is asked where the run can ask, a saved routine's run
ends stuck, a helper reports a blocker).

A later check Atlas schedules to finish a task the user asked for (`routine_schedule`, an Open
item's check) is now a `task_continuation` and keeps that task's directions, permissions and
limits exactly, where before every Open item check counted as Atlas's own work and every other
scheduled routine as the rep's request. A check Atlas schedules from its own wake-up stays
`atlas_initiated`. So each routine records who made it and the task it continues
(`routines.origin`, `routines.continues_task_id`, migration
`202610161804_routines_remember_who_made_them.sql`, set when its automation is saved), resolved to
the user's first task when a continuation schedules another. The cost: a continuation can do no
more than the task it continues, and once that task's chat is deleted it keeps only the request
its routine recorded.

A check of a card Atlas already made (`stacked_sales_action`) runs the card only on `proceed`; any
other answer short of `deny`, an unreadable one included, leaves the card for the user's click,
since the card already shows its known effect. This replaces the `execute_stacked` flag; sends
still need the server's own record that the accepted quote covers the exact email or launch.
A `card` for a tool that makes its own card runs it, which only prepares that card; a `card` for
a tool with no card (a read, `routine_schedule`, `open_items`, a document edit) refuses the call,
since nothing would wait for the user's yes.

Superseded by `2026-10-23-no-model-checks-actions-cards-do.md`: no model checks actions; the gate before a call is code.
