# Coding jobs

Configure coding harnesses in `Settings › Coding`, follow in-chat coding jobs on `CodingJobCard`, inspect steps and diffs in `CodingJobView` and `CodingJobDiff`, stop a running job, and recover when sign-in expires.

## Sub-features

- `coding-settings` `Settings › Coding`: radiogroup `Default coding agent` (`Pi`, `Atlas's coding agent`), `More coding agents` ACP presets with install status, `Add a coding agent` button opening a dialog of the same name, custom-harness `Edit`, default switch, `Default run location` (`Local`/`Cloud` when a cloud computer is connected and default is not `atlas`), and `Remove` confirmation.
- `coding-job-card` In-chat `CodingJobCard`: agent, state pill (`Working`, `Done`, `Stopped`, `Failed`), computer, repository, branch, change counts, PR state, `Open`, `Stop`, `Retry`, and `Coding settings`.
- `coding-job-view` Side-pane `CodingJobView`: `Steps` tab (`Its work`, tool steps, output disclosures, `Its summary`, `Its commits`) and follow-up/steer composer.
- `coding-job-diff` Side-pane `CodingJobDiff`: `Changes` tab listing `Changed files` and `Unified diff`.
- `coding-job-stop` Stopping a running job from `CodingJobCard` via `Stop` (`coding_job.stop`).
- `coding-job-auth-expiry` Auth-expiry recovery: failed card shows sign-in error, `Coding settings` shortcut, and `Retry` (`coding_job.reply`) to resume.

## How to get to it (user POV)

- Account menu › `Settings` › `Computer` › `Coding`, or ⌘K › `Coding`.
- In-chat coding job: open a chat holding a coding job card; click `Open` for `CodingJobView`, then `Changes · <N>` (or `Changes` when 0 files) for `CodingJobDiff`.

## Driving it with atlas-verify

Preconditions:

- Scripted container run (`V=infra/verify-linux/verify`): `$V up --fixture coding-jobs` and clean `$V doctor` (**scripted coding-jobs fixture: real engine and UI, no live-model judgment**). A stand-in computer (`Work MacBook`) connects over `/device` with `pi`, `opencode`, and `goose` installed.
- After `$V fixture coding-job seed-*`, run `$V reload` so the rail lists new chats, then open each chat in `navigation:Atlas`.

- **Settings › Coding (`coding-settings`).** `$V click button "account and settings" --in navigation:Atlas`, `$V click menuitem Settings --exact`, `$V click button Computer --exact --in navigation:Settings`: `Use Pi as default` is checked (`In use`). `$V click button "Add Goose" --exact` (toast `Added Goose.`, Goose shows `Ready`), `$V click radio "Use Goose as default" --exact` (`$V rpc coding_harness.read` has `default_agent: "acp:goose"`). `$V click button "Remove Goose" --exact`, then `$V click button "Remove harness" --exact --in "dialog:Remove Goose?"`: default reverts to `pi`.
- **Running card, view, diff, Stop (`coding-job-card`, `coding-job-view`, `coding-job-diff`, `coding-job-stop`).** `$V fixture coding-job seed-running`, `$V reload`, open `"Fix login redirect loop"`: card shows `Working`, `acme/app`, `fix/login-redirect`, `+18 −4 · 2 files`, `Stop`, `Open`. `$V click button Open --exact`: `CodingJobView` shows `Its work`. `$V click button "Changes · 2" --exact`: `CodingJobDiff` shows `Changed files` (`src/auth/callback.py`, `tests/test_callback.py`) and `Unified diff`; confirm via `$V rpc coding_job.diff '{"job_id":"<id>"}'`. `$V click button Stop --exact`: pill becomes `Stopped` and `Stop` disappears; confirm via `$V rpc coding_job.list '{"session_id":"<sid>"}'`.
- **Finished diff (`coding-job-diff`).** `$V fixture coding-job seed-diff`, `$V reload`, open `"Add rate-limit middleware"`: card shows `Done`, `PR · Open`, `View PR`; `Open` › `Changes · 2` shows `src/api/rate_limit.py` and `RateLimiter` patch.
- **Auth-expiry recovery (`coding-job-auth-expiry`).** `$V fixture coding-job seed-auth-expired`, `$V reload`, open `"Repair OAuth token refresh"`: card shows `Failed`, sign-in expired problem, `Retry`, and `Coding settings`. `$V click button "Coding settings" --exact` opens `Settings › Coding`. Return to the chat, `$V click button Retry --exact`: card flips to `Working` and error clears. `$V fixture coding-job advance '{"job_id":"<id>","state":"done"}'` transitions it to `Done` over `/device`.
- **Evidence & cleanup.** `$V fixture evidence coding-jobs/engine`, `$V fixture settle`, and `$V down`.

## Gotchas

- `coding-jobs-engine.py` uses a stand-in `/device` computer (`Work MacBook`) and scripted model: no real CLI execution, git push, or live-model judgment.
- `Open folder` answers `opened: true` from the stand-in computer without launching an OS file manager.
- Not driven yet: real CLI harnesses, real GitHub PR creation, and cloud-computer coding jobs (require live CLIs, real GitHub sign-in, or `--cloud-binding`).
