# A new project is published only on the user's answer

Status: accepted (2026-11-12); amended 2026-11-18 (V89): a new project is published private only. Supersedes "A greenfield coding job's Repository is made on the
user's GitHub with no card"
(`docs/adr/2026-11-08-a-greenfield-coding-jobs-repository-is-made-on-the-users-github-with-no-card.md`).
Round-2 decision 3 (`.scratch/coding-agents/round-2.md`).

A coding job launched with `new_repo` ("build me an app") starts in a repository of its own on the
machine it runs on, with nothing on GitHub, as Grok Bot's new_repo starts an unpublished draft.
The run is told so and offers to publish it once its work is there. To publish, Atlas asks the user
in a question card for the Repository's name and whether it is private or public, then calls
`CodingAgent` `publish_repository` with their answer and `confirm: true`. The server makes that
Repository on the user's own GitHub account (`POST /user/repos`, empty, the GitHub connection's
user token), adds it to their picked Repositories, and pushes the job's whole history as its
`main` under the same rules as any push (never forced, nothing under `.github/`). From then on the
job is one in a picked Repository: work a later run does is pushed to its Work branch and its pull
request opened onto `main`, with no card. A job is published once; a name another Repository has
taken is asked for again, and nothing is pushed.

Why a question first: Grok Bot's `source-control` skill says "Creating, forking or deleting a
repository always needs an explicit yes first", and its `publish_repository` runs "only after the
user picked the repository name and visibility in a SendToUser widget", "never assume INTERNAL, and
never call it a second time for the same agent"
(`.scratch/coding-agents/research/grok-bot-coding.md` §1 and §3). The earlier choice made a private
Repository with no card at launch; the developer asked for Grok Bot's way, which lets the user name
it and choose public too, and keeps an empty Repository off their account when a job fails.

## Considered options

- **Keep making a private Repository at launch** (the 2026-11-08 ADR). Rejected for decision 3: it
  names the Repository for the user and leaves empty ones behind failed jobs.
- **A card with the name filled in.** Rejected: the question card already asks both things, and a
  name the user types is what they want.
- **Publish a new project on the user's Mac too.** Not offered yet: the Mac's push runs in the
  desktop app with the user's own sign-in (ticket 21's area). A new project there stays in its
  folder, and the run says so.

## Consequences

- Esoteria's GitHub App keeps the Administration permission (read and write) that `POST
  /user/repos` needs; without it, publishing tells the user what to accept and nothing is made.
- `coding_job_github.made` makes exactly the name asked for, with `auto_init` off, and finds the
  one it made for the same job by its description; `published_as_new` pushes the history as `main`.

## Amended 2026-11-18: private only

The question card asked for private or public, read as "Grok Bot's way, which lets the user …
choose public too". Grok Bot's own choices are "PRIVATE (owner only) or INTERNAL (the owner's whole
team)", never public (its study's `skills/managed/source-control/SKILL.md:27`). A Repository on the
user's own GitHub account has no team setting, so the card now asks for the name alone and
`publish_repository` makes it private; it refuses `public`, saying the user can make it public on
GitHub themselves (V89, the developer's call of 2026-11-18). Atlas already matches Grok Bot's other
rules for a job's pull request: its work goes on a Work branch with a pull request, Auto Review
blocks a push the delegated prompt directs to a public repository the user didn't name
(`atlas/harness/auto_review_prompt.txt`, the coding job paragraph), and no reviewer is ever added.

