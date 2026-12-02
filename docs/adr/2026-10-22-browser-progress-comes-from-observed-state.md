# Browser progress comes from observed state

Status: accepted.

Successful click, type and scroll dispatches can leave a website unchanged. Existing exact-call
and cycle guards miss a model that varies those arguments, while treating every browser mutator
as progress erases useful evidence of a loop.

The engine fingerprints the complete protected page snapshot before output shortening, together
with its URL, title and transfer observations. Reference numbers are normalized; action-specific
messages, match feedback alone and saved-output paths do not count as page changes.
Actual safe input values, checked states and attachment/option selections are retained separately
by the task-scoped node reference (bounded to256 controls). Missing action feedback on a later
read does not erase that control state. A newly verified desired value is useful evidence;
a changed match boolean without a changed actual value is not progress. The fingerprint is
an observation identity, never evidence that the requested business outcome is complete.

The existing durable Task guardrail observations carry these fingerprints across execution
quanta and restarts. Ineffective browser input shares the configured repeat warning/refusal
thresholds across tool names and arguments. The first refusal permits inspection or diagnosis;
a repeated ineffective input after that uses the existing stalled Task path. A new direction
starts the existing counts afresh. Actual observed page changes, including changed condition-wait and tab-switch observations,
clear browser stagnation and stale successful-result/cycle guards.

Condition waits and download-status queries remain available. New observed transfer bytes or
completed receipts can release stagnation; unchanged status polling cannot. Navigation and
history recovery remain available under their existing failure/exact-call guards. Independent
work and its verified results stay available; no new permission or automatic scope expansion is
introduced.

This deliberately uses observed state rather than a new model judge. Changes to unrelated page
content may hide a loop, and visually changed canvas contents absent from the textual snapshot
may need inspection. Final workflow outcome verification is still required.
