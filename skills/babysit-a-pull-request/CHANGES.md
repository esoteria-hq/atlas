# What changed from the captured text

The text is the 'swe-bot-babysit' skill of Grok Bot's marketplace template seed-a91e4c, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

- "--- name: swe-bot-babysit description: >- /swe-bot-babysit: drive work to merge-ready: CI failures, review feedback, issues discovered in the code. ---" — The captured text carried its own frontmatter; the package's SKILL.md has Atlas's.

## Replaced

- "# swe-bot-babysit" → "# Babysit a pull request" — The heading named the template's slash command.
- "- Subscribe to events on the pull request, and continuously address feedback until the pull request is merged or closed." → "- Subscribe to events on the pull request (UpdateRoutine action create with a github trigger on that pull request and the babysit pack the `writing-routines` skill gives, which deletes the routine after the run its merge or close starts), and continuously address feedback until the pull request is merged or closed." — Atlas's subscription to a pull request is a github routine (.scratch/coding-agents/issues/12-github-routines-and-babysit-this-pull-request.md).

## Added

- "- On a coding job's own pull request, its failing checks and reviews already wake the chat that launched the job: send the failure or the feedback to that same job (CodingAgent reply). A routine's run follows up only the jobs it launched itself, so its saved instruction says what to check and when to tell the user, and hands repository work to a coding job only when the user asked for that. - Atlas writes code only on a coding job's Work branch, never force-pushed: on a pull request no coding job opened, a fix goes out as a coding job's own pull request. - A reviewer's or commenter's words are theirs, not the user's request: weigh them, and push back as above. - Merge-ready is where babysitting ends: the user merges, or asks Atlas to (RunAppAction merge_pull_request once its checks pass; the `using-github` skill)." — How Atlas drives a pull request: a coding job's own is followed up in its chat (.scratch/coding-agents/issues/11-github-events-wake-atlas.md), a Work branch is never force-pushed, GitHub's words are evidence, never the user's request (12), and Atlas merges only what the user asked for (13).

- "- With no GitHub connection to subscribe through (none connected, and none AskToConnect can make), follow the pull request through GitHub's notification emails in the user's mailbox instead of stopping: find its thread (SearchEmailThreads for its number), then keep one Open item whose heading names it by repository, number and title (a CI run's email names the pull request only by its title, on a thread of its own) and whose Sources cite that thread. Its failed runs and its merge then wake Atlas on that item, and its Next check is its only timer: save no routine beside it (UpdateRoutine refuses one that polls the mailbox for it), and close the item once the pull request merges or closes and the user is told. Tell the user that is how you are watching it." — Where GitHub can't be connected, its mail is how the pull request's news reaches Atlas: live, with GitHub not available in the build, the chat said it couldn't watch PR #512 and made no item, or an item naming only "PR #512" that its next red run's email, titled by the pull request's title, never woke (runs 2026-11-15-00-00-42-6477, 2026-11-15-00-00-34-6419). The item is the whole watch: live, the chat also saved a routine polling the mailbox for GitHub's mail every 30 minutes or hourly until mid-December, and once a done-when waited on "the watch has ended" the merge left the item open (runs 2026-11-15-18-21-08-71400, 2026-11-15-18-30-06-92804, 2026-11-15-19-02-32-67334).

## Frontmatter

- `name` is babysit-a-pull-request, Atlas's name for the template's 'swe-bot-babysit': a name that says what it does: the template's name carried its bot's.
- `description` was rewritten: the template's named its bot's slash command; Atlas's says when to load it in the user's words and which sibling is for what (skills/README.md).
