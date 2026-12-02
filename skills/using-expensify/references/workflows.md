# Expensify task procedures

## Inspect reports and expenses

Use ListFinanceActions app=expensify and RunFinanceRead for the requested report/policy/expense scope
and period. Keep IDs, status, merchant and currency attached to each result.

## Summarize or reconcile

Aggregate complete eligible pages where supported, identify missing receipts or mismatches as
findings, and retain report links and unresolved rows.

## Explain unsupported edits

Atlas uses a read-only catalogue. Submission, approval, reimbursement and record changes are not
supplied by the skill; report the required action in Expensify without claiming it ran.
