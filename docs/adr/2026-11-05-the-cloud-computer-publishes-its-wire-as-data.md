# The cloud computer publishes its wire as data

Status: accepted (2026-11-05). Extends the "One wire contract" invariant (root `AGENTS.md`) and
follows the pattern of
[A Mac may carry its cloud computer's browsing](2026-10-24-a-mac-may-carry-its-cloud-computers-browsing.md):
two projects that can't import each other pass one shared file.

The engine and the cloud computer service are separate projects with separate environments; the
service never imports the engine, and the engine can't import the service
([each user has a cloud computer that holds no tokens](2026-10-10-each-rep-has-a-cloud-computer-that-holds-no-tokens.md)). <!-- allow-word: rep -->
So what each route is was written several times: the service's guard decided it from about 31
path checks, the engine kept its own sets (`ACTS_ON_PAGE`, `MAY_HAVE_ACTED`, the routes whose 409
still shows the Screen), and the engine's pretend cloud computer wrote its answers as dicts nothing
checked against the service's 152 Pydantic models. Of 61 contract commits in two weeks, 29
touched the pretend.

## Decision

- **One route table, on the service.** `cloud_computer/cloud_computer/routes.py` declares every
  HTTP route once: its method, its request and answer models, and its properties (served while
  asleep, passive, its lease, the task's browser, the session's turn, the browser's control and
  whether it is input on a held site, LinkedIn's pace, and the three the engine reads:
  `acts_on_page`, `may_have_acted`, `screen_on_refusal`). The HTTP guard (`guard.py`) reads only
  the request's route. A route the table leaves out reaches no guard and no handler: FastAPI
  answers it 404 or 405 after the key check. A browser route is input unless declared `reads`.
- **The table is published as data.** `python -m cloud_computer.wire` writes
  `cloud_computer/wire.json`: per route its method, properties, and request and answers as JSON
  Schema references into one `$defs` (requests in validation mode, answers in serialization
  mode), the refusals any route may answer, and full examples of the answers the engine parses by
  hand. The service's tests fail when the file is stale or an example leaves a field unset.
- **The engine reads it, never copies it.** `atlas.paths.cloud_computer_wire_file()` finds it (the
  release ships `cloud_computer`; a wheel force-includes it), and the engine's route sets come
  from `atlas.integrations.cloud_computer_wire`. The pretend cloud computer's tests fail on a
  request to a route the service doesn't declare, a body its model would refuse, or an answer its
  schemas don't allow; an engine test parses each example with the engine's own parser.
- **The file sits in the cloud computer's project**, for the tunnel frames' reason: the
  cloud-computer CI job runs only when `cloud_computer/**` changes, and the engine's tests run on
  every PR, so a change to the models, the table or the file runs both sides.

## Consequences

- Adding or changing a route or a contract means regenerating `wire.json` in the same commit; the
  engine's suite then shows every pretend answer and parser the change breaks.
- The running engine still reads answers leniently. Validation is only in tests, so an older
  cloud computer
  ([a cloud computer takes its release from the server](2026-10-10-a-cloud-computer-takes-its-release-from-the-server.md))
  keeps working: a route it lacks answers 404 (`OlderRelease`), a field it lacks reads as before.
- The engine's hand parsers (`cloud_computer_types.py` and its neighbours) stay. Generating the
  engine's dataclasses from the schema would tie them to the service's layout; the examples check
  them instead.
- The two WebSockets (`/screen`, `/tunnel`) are not in the table: the HTTP guard never sees them
  and they check the key themselves. The tunnel's frames keep their own example file.

## Considered options

- **The engine imports the service's contracts.** Rejected: it would put the service, and
  browser-use with it, in the engine's environment, and break the boundary the service's own
  import rule keeps.
- **A test that compares the engine's sets with the service's, both kept by hand.** Rejected: two
  copies still need two edits; a generated file needs one.
- **Generate the schema from FastAPI's OpenAPI.** Rejected: six routes answer a raw response and
  two read their body by hand, so OpenAPI doesn't know their shapes, and it carries none of the
  guard's properties.
