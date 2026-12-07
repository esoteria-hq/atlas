# The service's checks and tests

How the service is checked and how its tests hold Chrome: the project's boundary, the commands, local pages and real headless Chrome, and the budgets and fault cases its fixtures keep. Moved from `cloud_computer/AGENTS.md`, which keeps the rules every change to the service needs.

This independent Python project never imports the engine. Only the browser driver and its
owned observation, input, lifecycle and SDK adapter modules import browser-use; they are a
driver, never an agent. Their responsibilities are recorded in the other files of `docs/guides/cloud-computer/`.
Check this project with `uv run ruff format --check .`, `ruff check`, `pyright`, `lint-imports` and
`pytest`; root `scripts/check` runs them all. The page scripts that parking, the private fill,
the checkout, a password manager's fill, the credential checks, action evidence and page reading share are named functions
in `cloud_computer/in_page/*.js`, which `page_scripts.py` joins into a script with the files it
names; `tests/test_page_scripts.py` has Node parse each file. Other modules still keep their own
page scripts as Python strings. Tests use local pages and real headless Chrome on
isolated task profiles. Externally controlled fixture changes use one acknowledged handler per
scenario: an acknowledgment must follow every state change that scenario requires.
The shared functional fixture uses the production 25-second budget for guarded input and
protected readback.
Deadline-specific scenarios select their explicit short budgets through `service_on`; the
never-settling page and whole-operation recovery cases retain three-second deadlines.
The held-drag timeout fault arms real request cancellation after the first held movement;
preflight work cannot substitute for the cleanup scenario.
Dialog-grant expiry uses a controlled monotonic clock after a real modal is observed; evidence
reads cannot renew the original grant and expired acceptance must not reach Chrome.
Context-transfer fixtures hold completion until an explicit server release and wait for actual
nonzero retained progress before interruption; a request ending before that phase fails setup.
