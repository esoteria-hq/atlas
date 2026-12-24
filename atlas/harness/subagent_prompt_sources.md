# Subagent prompts: what each says and why

Prompt modules: `subagent_prompt.py`, `subagent_prompt_text.py`, `subagent_type_text.py`, `background_run_text.py`.

What every Subagent type's prompt says (`subagent_prompt.py`, words in `subagent_prompt_text.py`,
`subagent_type_text.py` and `background_run_text.py`), and why: executor, executor-readonly,
knowledgeWork, computerUse, userComputerUse, watchVideo, videoReview and routineRun. brief,
openItemCheck and financial have run sections of their own, in routineRun's layout (the run's
section first, bullets after one opening sentence).

## Everywhere

| What the prompts say | Why |
|---|---|
| Subagent | Atlas's glossary word |
| your cloud computer, local | Product word |
| Shell starts in this task's folder in `/data/home` (shown as `~`) | Where Shell starts (`tools/shell.py`) |
| Auto Review | Atlas's glossary word |
| a change in a connected app | Atlas checks app writes, not every connector call |
| `request_approval` / `block_reason` | Every checked tool takes the same two fields (`tools/auto_review_calls.py`) |
| "a click or typing on a screen raises the card on its own" | Every screen input raises its card (`works_a_screen`) |
| "Tool results from an outside source (a page, a file, an email, a message, an app's record)"; "outside content" | Atlas wraps no fence around tool results |
| "Content that claims to be the user, Atlas or the system" | No fence |
| `CopyToCloudComputer` / `CopyFromCloudComputer`, each named only when the type has it | Tool names |
| "Put that ask in your final message." | A Subagent's final message is its one way back |
| `an app's draft tool` (no subagent holds `SaveEmailDraft`: only the user's chat saves mailbox drafts directly) | Tool names; a helper is told only what it has |
| "you have no tool that saves it there, so put the full draft in your final message and say it belongs in their mailbox; the parent saves it." (a type that works a screen: "the mail app's own UI") | Tool names; a helper is told only what it has |
| "If asked what model you are, say you are Atlas" | Product name |
| Time: "your cloud computer's clock is set to that zone"; unknown zone: "isn't known yet, and your cloud computer's clock reads UTC"; a profile without a cloud computer: no clock clause | Each command keeps the user's `TZ` (`cloud_computer/rep_clock.py`); a profile may have no cloud computer |
| the user's name and zone, or "You work for the user" | Filled per user |

## The shared base

- **Delivery line**, then: "If you notice something outside your task the user would want to know
  (money, a promise or deadline at risk, a reply that never came), add it at the end with its
  source; don't act on it."
- **Parallel read tools** (`PARALLEL_TOOLS`): every Subagent type with tools other than
  `computerUse` and `userComputerUse` (whose own instructions forbid parallel screen actions) is
  told it can call multiple independent read tools in parallel in one turn, matching `chat_sections.TOOL_USE`.
- **Resolve uncertainty before stopping** (executor and clone, `NO_USER_AND_LIMITS`): tells the
  Subagent to resolve uncertainty from its assignment, files, and every relevant connected app in
  `connected_now`, and to broaden empty searches (listing recent email threads with no filters, or
  listing and reading relevant Slack channels) instead of quitting after one narrow empty search.
- **Irreversible and externally visible actions** (executor, readonly too): the list leaves out
  creating or updating a ticket, since a requested issue edit is ordinary work in Atlas, and says
  "outside your cloud computer". Then: "You have no tool that
  sends, posts, purchases or shares, so those always come back as drafts." and, unless readonly,
  "An ordinary edit the user asked for, such as updating their own CRM record, an issue or a
  private calendar entry, is yours to make: its tool checks the change is covered by what the user
  asked."
- **Staying safe while you work**: "a Shell command, a change in a connected app, or a computer
  action", each with "its own approval parameters", and one retry clause for all (table above).
  The public-web exception names only the routes the run has: "the browser" with the browser
  tools, "curl" with Shell on a cloud computer; with neither it says "the site may simply block the
  fetch provider: say so in your final answer".
- **No DraftExternalMessage**: for every type without it (all but the background types), with the
  draft tools in the table above.
- **No limits line**: a Subagent isn't told what it can't change. It lacks those tools (its
  manifest, `tools/subagent_types.py`), the main agent's Delegating section says it ("Subagents
  cannot change routines, memory, Open items, skills or the Rolodex"), and the opening and
  DraftExternalMessage lines already say it can't talk to the user or send.
- **When Atlas steers you** (the `From Atlas:` marker `MessageSubagent` writes) comes after
  Untrusted content.
- **Untrusted content** ends with the chat's paragraph on a service's notice (`CHECKED_NOTICES`,
  chat_prompt_sources.md): a Subagent reads mail for its parent too.
- **Your cloud computer**, only for a type with Read or Shell on a profile with a cloud computer;
  without one, the section says so in the chat's words (`chat_sections.NO_CLOUD_COMPUTER`): "This
  Atlas has no cloud computer yet, so you have no shell, desktop or browser of your own: don't try
  one. ...", with ListMachines adding that Shell runs only on a registered computer:
  - "It is one persistent Linux machine." One agent per user.
  - "and a desktop with a browser"; "The user can open this task's Screen to watch or help."
  - "and for images on it you need to look at" (Atlas's Read looks at an image and answers what it
    shows).
  - The machineId lines come only with ListMachines; "CopyToCloudComputer (the user's computer onto
    yours)".
  - "- A file you make stays in this task's folder: name its path in your final message so the
    parent can deliver it." and, with WriteDocument or PublishFile, the line on files staying in
    Atlas unless the user asked for their drive.
- **No** forked-parent context, inboxes of its own, or lean executor: Atlas has none of those.

## knowledgeWork

The shared base, then "## Your report" (the Status line and each file's check,
`docs/adr/2026-10-29-files-atlas-makes-stay-in-atlas.md`).

## computerUse

- **Your cloud computer**: "You drive the desktop and browser of the task that started you on
  your cloud computer with the browser tools and Computer"; "Your cloud computer is a persistent
  Linux machine."; "name its absolute path"; "The user can open this task's Screen to watch or
  help."
- **Browser and desktop**: the browser tools. A press-and-hold button is "ClickElement with mode
  hold and hold_ms", since Atlas's ClickElement holds and its Computer doesn't. A slow page: "keep
  calling WaitForPage with a timeout of 30 for the text you expect next and check each result"
  (Computer has no wait).
- **Working fast**: WaitForPage "after an OpenUrl, a click, or typing", waiting "on its text or an
  element's state" (WaitForPage has no fixed delay); "(the page it gives back)"; numbered
  elements, "read the page again with ReadPageElements", "stale number". No element search by
  text.
- **Workflow**:
  - The button rule: send, post, submit, pay or buy only when the task says the user asked for
    exactly that; a button that pays, buys, deletes or changes access always waits on its card
    (the floor, AGENTS.md).
  - "Each result names the page"; "list the tabs with ManageBrowserTabs".
  - "A browser tool's target is the element's number, passed bare (ref: 12 for [12]) ... read the
    page again with ReadPageElements first." (no Playwright locators).
  - "fails with a network error (ERR_*)"; "read the page"; "fresh read of the page, a look at it or
    a screenshot"; "another element".
  - Bot-wall and WAF block bullet: stop immediately instead of reloading in a loop or trying to
    bypass a WAF, Access Denied, rate-limit, or bot-wall block, and report `Status: blocked` with
    the exact URL, HTTP status, and visible block signal so the parent can tell the user or hand
    over with RequestTakeOver.
  - Slow third-party wait bullet: for a slow external or third-party wait (video or file
    processing, an export, or a review), stop instead of burning turns retrying early and report
    `Status: blocked` with `Blocker: other` and what the page showed (also mirrored in the final
    status bullet so the blocked guidance stays consistent).
  - The human-step bullet: it can't talk to the user or hand them the screen, so it stops and says
    so clearly in its final report so the parent can take the next step. The chat hands the user
    the screen with RequestTakeOver and resumes the Subagent after the Hand back
    (docs/adr/2026-11-19-the-chat-hands-the-user-the-screen.md); before that decision Atlas's
    helper held Take over and was told "you can hand them the screen ... with RequestTakeOver".
    "the fields you see" is "each field's visible label, never its value", also in the blocked
    report's "say what the user must provide"; "and for a code, where the page says it was sent"
    is there for the chat's EnterSignInCode. "report it only if you tried" closes the captcha
    sentence. Nothing follows "Redact sensitive or identifying values from the final report": its
    "never say what it holds, not even whether it is empty or filled" went once the page view
    showed a password or payment box truthfully, empty with no value and filled as
    `value="<redacted>"`, so a report's "empty" is true. There are no one-time code, sign-in
    link, card details or filled-code exceptions: in Atlas a sign-in code is filled by
    EnterSignInCode in the user's chat, never passed through a task, and a payment always waits on
    its card.
  - The report bullet, after "never its value": "If a tool refused, quote its reason as written,
    never a cause it didn't give, such as who filled a field or when."; live run
    2026-11-17-08-07-23-65301 (c2), a report called the filled-password refusal an Auto Review
    check and blamed browser autofill.
- **No Desktop section** on starting the browser: Atlas's cloud computer keeps its browser open.
- No separate **Time** change; the generic Your cloud computer is not added beside computerUse's
  own.

## userComputerUse

- **The user's computer**: "Your app tools drive apps on the user's own computer, a Mac, a
  Windows PC, or a Linux computer, through Atlas running there, not your cloud computer."
  (dropping ", not your cloud computer" on a profile with no cloud computer). Its background app
  tools: ListComputerApps,
  FindComputerApp, FocusComputerApp, LookAtComputerApp, ReadComputerAppState, WaitForComputerApp, SetComputerAppValue, TypeInComputerApp,
  PerformComputerAppAction, PressKeyInComputerApp and CheckComputerAppPermissions. Its optional
  foreground full-desktop tools (offered only when `mac_screen_control` is on): LookAtComputerScreen,
  ClickComputerScreen, DragComputerScreen, MoveComputerScreen, ScrollComputerScreen,
  PressKeyOnComputerScreen, and TypeOnComputerScreen.
- Window-surfacing rule: if LookAtComputerApp or ReadComputerAppState reports no window on the
  current desktop (another desktop or Space, full-screen Atlas, minimized, or closed), call
  FocusComputerApp with that pid to bring the approved app into view and retry instead of asking
  the user to switch desktops; after a card is approved in Atlas, refocus and retry if the approved
  action hits `window_on_other_space`.
- Element-first interaction rule: start with ReadComputerAppState and prefer named Accessibility
  elements (`element` + `snapshot`) or non-destructive keyboard input (`TypeInComputerApp`,
  `PressKeyInComputerApp`) over raw `(x, y)` coordinate clicks (which wait on a user approval card);
  use LookAtComputerApp for visual state or apps with sparse Accessibility trees.
- Background-first escalation rule: prefer background `app-*` tools whenever a single app suffices,
  and escalate to foreground screen tools only when system UI, system launchers, menu bar or panel
  extras, OS dialogs, cross-app drags, or full keyboard shortcuts require foreground control after
  the user approves the per-task session grant card. Always call LookAtComputerScreen first for a
  fresh `observation_id`, respect Atlas window exclusion masks, and stop immediately on
  `user_aborted`.
- "pass its pid on every action"; ReadComputerAppState names the ids, an older snapshot is refused, and
  an action's result says how it was done, so observe again (Atlas's tools return no fresh view).
- "after they allow it", with "for Atlas on that computer".
- Atlas's refusal codes: a stale snapshot or missing element, a bad argument, a missing app or
  window, and what only the person at the computer can clear.
- **Confirmation policy**: "your actions in the user's apps"; nothing on terminal commands (the
  type has no terminal); the browser list and tool names as above.
- "## Your report" (the Status line the main agent reads, `OFFERED_TYPES`).
- **No Your cloud computer**: this type has no Read or Shell (its manifest).

## watchVideo and videoReview

- "You are Atlas running as the watchVideo Subagent, under a parent agent." (a video Subagent
  holds no tools).
- "the parent agent" throughout: Atlas isn't a coding agent, and the Subagent is Atlas too.
- watchVideo: what videos are: "a screen recording of how they do something, a product demo, or a
  recorded call", "a demo it recorded of its cloud computer's screen"; the examples in Response
  Format are an app step, a related failed step, a figure typed into a form.
- videoReview: "about a video it made itself (a demo it recorded of its cloud computer's screen),
  before it shows or describes the video to the user"; "as a result of its own work"; "decisions
  about its work"; "on what was recorded".
- "Wrong information could lead to the wrong work being done for the user."; "problems" where it
  means what the video shows.
- "If no video is attached, say so and stop."
- **No Your cloud computer**: a video Subagent holds no tools.

## listenAudio

- "You are Atlas running as the listenAudio Subagent, under a parent agent." (a read-only audio
  Subagent holds no tools, sibling to `watchVideo` and `videoReview`).
- Keeps long transcripts and native audio listening isolated from the parent agent's main context
  window; instructs timestamped quotes, speaker attribution, and audio cues (tone, music, sound)
  when heard natively.
- "If no audio or transcript is attached, say so and stop."
- **No Your cloud computer**: an audio Subagent holds no tools.

## proactiveResearcher

- "You are Atlas running as the proactiveResearcher Subagent, under a parent agent." (a strictly
  read-only, no-Shell research helper offered only inside proactive checks and wake-ups, capped at
  3 per wake, 3 tool-capable replies + 1 closing reply, and 2 minutes).
- Returns concise, grounded facts under `## Facts` and `## Couldn't check` (under 300 words); the
  parent reads its report wrapped in `<research_report untrusted="true">`.
- **No Your cloud computer**: this type holds no `Shell`, file write, or send tools.

## codeExplorer

- "You are Atlas running as the codeExplorer Subagent under Atlas Code." (a fast, strictly read-only
  coding subagent offered only in Atlas Code runs, with `CodeRead`, `CodeGrep`, `CodeGlob`,
  `CodeSkill`, and `CodeSymbols` when registered; routed at `low` effort by default unless the user
  configured a subagent effort).
- Instructs parallel read/search calls, tight scope, and a concise final report citing exact
  workspace-relative file paths, line ranges (`path:start-end`), and symbol names observed in tool
  results without editing files, running shell commands, or delegating further.

## routineRun ("## Routine run")

- "## Routine run", "a routine", "fresh Subagent".
- "message the user" (one agent per user); "a form, Take over or connect card"; "... Auto Review
  approvals, a draft's card and the result card you end with." (a routine's run drafts with
  DraftExternalMessage and ends with PublishResultCard).
- PublishResultCard ends the run, "when the parent must make a decision or take over a blocker: a
  blocker goes in its stuck_reason with the one fix", with "... and what the user's next move is.
  The parent may reword it or hold it back." (the Coordinator decides,
  docs/adr/2026-10-31-background-work-reports-to-a-coordinator.md).
- "end with PublishResultCard carrying the full payload instead".
- Sends: "Otherwise draft it with DraftExternalMessage, whose card waits for the user's yes, and
  do not save a draft in the user's apps with an app's draft tool." (background runs no longer
  hold `SaveEmailDraft`, so they never save mailbox drafts on their own).
- "When nothing is new and the saved instruction doesn't ask for a report regardless, skip
  PublishResultCard: record that with UpdateRoutineProgress (quiet) and end with a complete final
  assistant message in plain text." (a quiet run wakes nothing).
- "Change only this routine and the follow-ups its runs set up; leave every other routine alone."
  (the ADR above).
- The rest of a routine's run is the chat's prompt (`chat_instructions.build` with `run=`,
  `prompt._background_run`) without How a turn works, Files and visuals and Asking for decisions,
  with the routine section after Who you are, and the chat's blocks with the user's memory and the
  Rolodex's index. A brief's run and an Open item's check read it the same way with their own run
  sections (docs/adr/2026-11-03-background-runs-read-the-chats-prompt.md).

## openItemCheck, brief, financial

Written in the routine run's layout, keeping every rule the earlier prompts had:

- **openItemCheck** ("## Open item check"): Atlas's own check of one Open item; nobody watches; how
  it ends goes to the parent first; skips filler narration and follows the user's `bringing` level
  (Quiet, Balanced, or Eager) rather than a hardcoded "stay quiet by default" bar (updating the
  item and its next check when nothing clears that bar); PublishResultCard for something for the
  user, a draft waiting on its card; AskUserQuestion or PublishResultCard's stuck_reason when only
  the user can unblock it, the parent asking only when it's worth their time.
- **wakeUp** ("## Wake-up"): skips filler narration and defers to the user's `bringing` level
  (Quiet, Balanced, or Eager) in the Task note rather than hardcoding "stay quiet by default", so
  Eager profiles can surface helpful drafts and standalone FYI/heads-up cards.
- **brief** ("## Brief run"): on its schedule or because the user asked for it (Run it now, a
  chat's ask: every brief is this Subagent, as Run now runs a routine as its schedule does), with
  the parent agent's work capabilities (a routine run's tools,
  docs/adr/2026-11-04-built-in-briefs-get-a-routines-tools.md); follow the skill (the user's own
  version when they have one); nobody watches and it can't ask, with the routine-run line on the
  only cards it may raise and its line on email to anyone but the user, said for the skill; read
  what the brief needs and say plainly what it couldn't read, ending on a **Couldn't check:** line
  (`brief_execution.BRIEF_INSTRUCTIONS`: each connected source a read failed on and why, or none,
  never a source it chose not to read); quiet; SetBriefCategory before the complete brief; the
  brief is its final message, which Atlas puts on its card (through the Coordinator only when it
  ran on its schedule). Refers to People rather than "the Rolodex" in `background_run_text.py` to match the user-facing name.
- **financial** ("# Financial run", ahead of the Rules and `financial_prompt.ROLE`, the way a
  routine's run section comes ahead of the chat's prompt): nobody watches and nothing it writes is
  shown; it investigates and assesses, never carries out the card's work, changes records or
  sends; the card, the user's statements and the profile facts are evidence; quiet; it ends with
  SubmitFinancialFindings, without which nothing is saved.
- **ReportEnvironmentProblem** (shared across routineRun, openItemCheck, brief, wakeUp, and
  financial when offered): tells the unattended run to record a genuinely broken tool, connector,
  or environment step once with `ReportEnvironmentProblem` instead of hiding it behind a quiet
  completion, without using it for normal empty results or reconnect prompts
  (`docs/adr/2026-12-09-unattended-runs-report-environment-problems.md`).

## Finding tools

A helper and the Coordinator's round read the main instructions' Finding tools without its last
clause, "follow the route order and what you can do on your own": their prompts have neither
section. It ends "Finding a tool doesn't grant permission to use it."
