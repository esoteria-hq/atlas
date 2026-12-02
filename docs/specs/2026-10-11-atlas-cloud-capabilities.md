# Atlas cloud computer capabilities

Implements the accepted [spec](../../.scratch/cloud-computer-capabilities/spec.md) on the existing
EC2 machine per Profile. Chat, Compose, routines, events and general Atlas subagents use common
durable Tasks. Firecracker and RAM snapshots remain outside this increment.

## Files and shared Projects

Projects are dropped (`docs/adr/2026-10-31-one-home-folder-on-the-cloud-computer.md`): every
task shares one home folder, and what follows about Projects describes the earlier release.

Each Task has private work/download folders. Chats explicitly select named Projects in their
picker; routines save a separate selection copied into every scheduled/manual/event occurrence.
Children inherit only their parent's selected set. Chat deletion keeps Projects.

Selected roots are projects/<id>/. File writes (including every accepted alias), terminal
write_project and native apps acquire the same kernel writer turn. Other Tasks can read or work
privately. Stop drains processes before releasing ownership. A runner crash leaves a persisted
fence; only a new systemd generation after draining the old control group may clear it.

Publication transfers a digest-verified, immutable file into Profile-owned Server storage.
Trail previews and downloads work with EC2 stopped, even after chat deletion; explicit removal
deletes retained output. Text, image, PDF and video have direct previews. Office preview extracts
bounded text/cells/slides; download the original to inspect its formatting.

## Commands, apps and Screen

The baseline includes Git, Python, Node, LibreOffice, FFmpeg and pcmanfm. Dependencies install
in private Task or writable Project environments. Commands default to 120 seconds, cap at
3,600 seconds and obey Task runtime/Allowance. Public direct/proxy egress is allowed; destination
UID rules deny private, loopback, link-local, metadata and special addresses, including after
redirects/DNS changes. DNS exceptions name only configured resolvers.

Document, spreadsheet, files and editor apps run on task-owned Linux displays. Only admitted
native apps get that Task's X authority and accessibility bus. Fresh one-use observations bind
input to focus/geometry and control/execution epochs. Every visible window is checked before
and after root capture. AT-SPI inspects credential roles/labels without reading values.
Unsupported or unavailable accessibility surfaces fail closed. Native xterm is watchable by the
user but cannot provide verified model pixels/input; use the terminal tool.

Browser controls prefer DOM elements. Visual-only controls use `browser_observe` and
`browser_click_pixel`, with transient vision, unchanged-page validation and request-scope
checks. See [the browser fallback spec](../../.scratch/browser-pixel-fallback/spec.md).

Browser file retrieval accepts an observed numbered link or the current non-HTML HTTP(S) document when
`ref` is omitted. The service resolves the source itself and binds native document identity;
optional `name` chooses a scoped plain filename in downloads with no directory selection or
overwrite. This avoids terminal copies of browser-owned bytes. Source, privacy, task/control, same-origin, no-redirect and byte/time checks cover the new GET. Actual
downloaded bytes must be verified before publishing. See
`docs/adr/2026-10-26-browser-file-retrieval-includes-the-current-document.md`.
Opaque-origin sandboxed raw documents use a credential-free GET through the browser's guarded
proxy, with scope reporting `credentials: omit`; no Chrome cookies/auth or CSP bypass. Ordinary
links and nonopaque documents retain native session reads. Redirects, HTML, compressed public
responses and incomplete/oversized transfers refuse.
The cloud route validates all resolved addresses before racing connections to the same numeric
set. A mixed public/private answer still refuses all connections. See
`docs/adr/2026-10-26-browser-connections-race-validated-addresses.md`.

Take over drains automation and stops native app input listeners; browser sign-in continues
under protected human control. Hand back verifies browser/native/account state before resuming.
Disconnect keeps protection. Requested screenshots and silent recordings are retained results,
separate from transient vision observations. Recording defaults to 10 seconds, caps at 120 seconds/
50 MB, pauses during protection and puts the Task into a sign-in wait. Explicit safe Hand back
continues the Task; recording recovery resumes under its fresh execution claim. Stop/quiesce retains
playable guarded partials. computer_record_recover resumes a retained paused capture under fresh Task authority or
collects an interrupted partial without starting new capture. Restart restores saved disk state, never unsaved app RAM or uncertain commands.

Active commands/apps/capture keep EC2 awake. Paused login and passive Screen viewing do not.
The broker's idle grace prepares a reversible service admission hold and saves/closes browsers
before stopping EC2. Work admitted first cancels idle preparation; later requests are refused
before dispatch and safely wake/retry once. Wake/stop serialize per Profile; durable stop intent
and the service hold prevent readiness through restart or delayed AWS state. Unanswered activity
or preparation leaves the machine awake. The monthly ceiling retains its separate forced-stop
policy. Disk/sign-ins survive; RAM does not. See
[the idle sleep decision](../adr/2026-10-12-idle-sleep-closes-cloud-admission-before-ec2-stop.md).

## Storage and upgrades

Initial policy: published 50 MB per file/2 GiB total; cloud files 10 GiB; free reserve 1 GiB;
warning at 80%.
Configure cloud_capabilities in the Profile config; project_bytes must equal provisioned capacity.
A fixed ext4 loop image bounds Projects, Task files/environments and browser disk state so shell
writes cannot consume the host reserve. Root-owned /data/.project-storage keeps the image and
explicit migration backups; /data/project-capacity records the physical size.

Provision/update preserves owners and original folders; interrupted migration fails closed for
offline inspection. Capacity changes need stopped work, backup and explicit offline maintenance.
The installer never resizes/shrinks at runtime or silently evicts files. Full-storage admission
pauses growth while keeping saved data; shrinking existing text and explicit Project deletion
remain possible. Changed-release boot updates packages/network/storage/service before work;
unchanged releases keep the installed baseline.

## GitHub setup and private work

Create a GitHub App with expiring user tokens, OAuth callback <Atlas Server>/oauth/callback,
Metadata read, Contents read/write, Pull requests read/write, Issues read/write, Actions read,
Checks read, Commit statuses read and Administration read/write (only to make a greenfield coding
job's private Repository); no Workflows, Secrets or Members. Install
on allowed existing repositories. Server secret environment: GITHUB_APP_CLIENT_ID and GITHUB_APP_CLIENT_SECRET.
Connect GitHub in Settings, then explicitly select repositories. Stable numeric account identity
survives username changes; reconnect/revoke use the normal Connection lifecycle.
Authorization uses GitHub’s documented [PKCE user flow](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/generating-a-user-access-token-for-a-github-app)
and [offline_access token rotation](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/refreshing-user-access-tokens).

The Server fetches selected Git objects, validates paths/blob/tree digests, and sends a token-free
snapshot to the cloud sandbox. No reusable credentials enter command environment, files, args or
Git remotes. Private checkout belongs to its Task or selected Project. Bounds: 10,000 entries/
35 MB decoded files; submodule gitlinks stay references without automatic private fetch.

CloneGitHubRepository and PublishGitHubBranch run only when the user explicitly asks to check a
Repository out or push it, and only in chat or a routine's run: a change to code goes to a coding
job (`docs/adr/2026-11-07-atlas-hands-repository-work-to-coding-agents.md`). Only committed
HEAD exports. Atlas writes its own atlas/<original-task-id> branch with expected-tip checks,
and creates/updates a PR only when requested. A push uploads only the blobs the parent commit's
tree lacks (compared by Git blob digest) and reuses the rest, as each upload is one of the 80
content-generating requests a minute (500 an hour) GitHub allows. Default-branch overwrite,
repo administration, deletion, releases and deployment are excluded. Durable receipts survive chat/Task deletion.

The same sign-in reaches GitHub's hosted MCP server (`https://api.githubcopilot.com/mcp/`) through
`SearchAppActions` / `RunAppAction`, for the selected repositories only: reads at once; issues,
labels and `atlas/…` branches as requested changes; pull requests, comments and reviews on their
exact card; merges the user asked for once checks pass; writing files, other branches and admin
never
(`.scratch/github-mcp/spec.md`, `atlas/github_sheet.py`).
Unknown branch/PR responses pause for reconciliation. CheckGitHubWrite reads provider state
under publication's same checkout lock; unresolved effects remain blocked without blind replay.
GitHub's [rate limits](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api)
(403 or 429 with `retry-after`, `x-ratelimit-remaining: 0` until `x-ratelimit-reset`, or a
secondary limit's message: a minute) are waited out as any busy provider's, up to 2 minutes, and
past that said plainly with when to try again; only another 403 means access was removed.

## Acceptance

Public engine API tests cover sharing, subagents, routines/events, publication/Stop recovery
and GitHub selection/uncertain writes. Real desktop tests cover Project/repository pickers and
retained result previews/downloads. Cloud HTTP tests use real headless Chrome and Git.
Linux conformance includes installed apps, native password/unknown-window refusal, playable
recording pause/Stop, killed-runner drain and public redirects/DNS changes.

Run scripts/check and Linux conformance on Debian/systemd. Local conformance build is currently
blocked by Docker containerd storage I/O errors. Real AWS and configured GitHub App acceptance
are separate environment checks; deterministic fakes do not prove deployment acceptance.
