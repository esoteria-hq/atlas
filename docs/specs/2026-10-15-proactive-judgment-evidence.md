# Direct Atlas proactive judgment and failure replay evidence

Ticket 41 checks the implemented workflow through public source HTTP ingress, authenticated
socket responses, movable time and ordinary engine processing. Current source evidence is read
before related Open items; a free ambient investigation may discover other permitted readers.
Accepted event routines retain their own narrower scope. Jev is absent. Private outcome progress
and model prose stay private; useful results, questions and required inputs use cards.

The repeatable [eight-case corpus](../../evals/proactivity/cases.json) and
[runner instructions](../../evals/proactivity/README.md) separate execution evidence from judgment.
All replay providers are synthetic. Live production/weaker-model judgment remains **not run**;
[the pending manifest](../../evals/proactivity/results/pending.json) records that limitation.
Automatic labels are independent fixture expectations. A passing script or label check cannot
establish that a live model noticed every obligation or chose a useful response.

## New public tracers

- `test_proactive_judgment_eval.py`: real validated Graph mail → normal Task → card/report.
  A supported potential deal intentionally receives Answer; the independently expected Grow
  label fails. Another script claims a customer handoff while canonical Open items actually
  retains `waiting_on=me`; expected `them` fails. Both remain explicitly scripted judgment.
  A two-event invoice replay additionally rejects a claim of fulfilled payment when the same
  canonical saved outcome remains open. Reports retain latency, actual model usage and public
  cost totals; no external provider writes.
- `test_proactive_judgment_sources.py`: empty Outlook and CRM connection assessments are quiet.
  A current email leads to an actual Teams VTT read and fresh native CRM contact search. Actual
  scope approval and current procurement role reach Atlas before it maintains a private pending
  pilot outcome. The finished Grow card states amount and acceptance remain unknown. Provider
  writes are empty. Prompt order and refreshed Graph context are inspected at the model boundary.

## Existing failure replays retained in the focused acceptance gate

| Behavior | Public evidence |
| --- | --- |
| FYI does not imply a reply wait; cross-thread work advances one goal | `test_proactive_commitments.py::test_a_reply_in_another_thread_advances_the_outcome_and_fyi_creates_no_wait` |
| Verified related reply fulfils the expected wait before its clock check | `test_proactive_continuation.py::test_a_related_provider_reply_can_resolve_an_expected_wait_before_its_due_check` |
| PO and invoice are stages; payment fulfils the same goal with cross-app evidence | `test_open_item_identity.py::test_one_outcome_keeps_cross_app_references_through_payment` |
| Exact question and owned required file survive engine restart | `test_proactive_card_recovery.py::test_a_card_resumes_its_exact_question_and_owned_input_after_restart` (both variants) |
| Saturated queue retains each valid observation and processes it once | `test_linear_event_dispatch.py::test_ambient_receipts_wait_for_queue_space_and_each_reach_atlas_once` |
| Revoked source is fenced before queued investigation | `test_linear_event_dispatch.py::test_queued_ambient_events_do_not_investigate_a_revoked_source` |
| Ambient source discovery can read another permitted source | `test_linear_events.py::test_ambient_issue_can_investigate_another_permitted_source` |
| Changed direction invalidates the old approval | `test_action_review.py::test_new_chat_directions_withdraw_the_old_card_and_prepare_the_revision` |
| Lost provider reply never repeats a send; exact receipt reconciles uncertainty | `test_action_review.py::test_uncertain_send_requires_receipt_reconciliation_without_retry` |
| Accepted event routine owns its source change once | `test_event_routines_owners.py::test_one_accepted_event_routine_owns_a_matching_slack_change_once` |
| Expired mail delta freezes all catch-up pages across restart, including Sent | `test_graph_mail_catchup.py` |
| Teams and transcript collection pages resume after restart | `test_graph_scoped_pages.py` |

## Verification and limits

The first evaluator tracer failed before the replay module existed and passed after implementation.
The source investigation tracer initially exposed fixture mismatches: an absent header spelling and
HubSpot fake word-search semantics for a full email address. It then passed with the actual current
context header and customer-name search. These were fixture corrections, not runtime fixes.

Focused acceptance results are recorded below after execution. Final repository-wide checks,
renderer/native conformance and live application acceptance belong to ticket 42/root integration.
No full review or full suite was repeated after these small changes.

Focused gate: **18 passed in 130.57s**. After adding the two-phase invoice mismatch and tightening
current-provider-read evidence, the owned four new tracers passed in **31.43s** (19 distinct public
cases across the gates). Scoped Ruff/format and Pyright (`--pythonpath .venv/bin/python`) are clean;
`check_docs.py` passed. The representative wrong-category failure is retained as
[an actual scripted report](../../evals/proactivity/results/scripted-category-failure.json), with
its reproducible public test node, observed category, independent expected label, cost and usage.

After fencing unspecified public HTTP reads to a recorded synthetic 503 response, all three
scorer replay tracers passed again in **14.56s**. Unprovided provider evidence is a failed/incomplete
replay input, never an implicit live network fallback. The saved category-failure report recorded
**8.14s**, two main model calls and fake usage of **200 input / 40 output tokens**; these are
scripted measurements, not production latency or billed live usage.
