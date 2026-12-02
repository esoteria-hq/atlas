# Account confirmation uses retained task authority

**Status:** superseded by `docs/adr/2026-10-29-sign-ins-are-saved-once-for-every-task.md`:
no account is confirmed or picked any more.

Website account confirmation is an explicit user action on a retained task's browser, like
reviewing a retained recording. It must remain available after the task releases its execution
lease. Requiring an active execution incorrectly refused every real claimed task because this
user-facing request has no execution epoch, and prevented saving a completed private sign-in.

The authenticated account-selection endpoint uses retained-task admission. Account reuse checks
both retained source and destination before accessing either browser. Deleted tasks remain
refused. Confirmation does not claim or renew an execution lease, resume work, release private
control, export session credentials or edit another task. Origin checks and filled-credential
refusal still apply. Cross-task reuse stays a separate deliberate request with its existing
account-selection conflicts and private-control checks. Browser actions retain active execution
and epoch validation.
