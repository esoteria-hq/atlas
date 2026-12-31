# The chat prompt: changes from the v2 artifact

Prompt modules: `chat_instructions.py`, `chat_sections.py`, `compose_instructions.py`, `slim_chat_prompt.py`, `teammate_prompt.py`.

The user's chat, which talks through SendToUser, reads the "Atlas System Prompt v2" artifact's
prompt (`chat_instructions.py`, words in `chat_sections.py`): its sections in the artifact's
order, brought up to date with main, with Atlas's own sections written in (below). It replaces
every section the chat had, SOUL.md included: "Who you are" says who Atlas is ("Know them well and
act for them": the only first step is the skill that fits; evals/skill_picking). A Compose press reads v2's shared rules
with its own surface (`compose_instructions.py`): the communication style without SendToUser's beats
(`ONE_RESULT_STYLE`), Untrusted content telling the user in its result
(`ONE_RESULT_UNTRUSTED_CONTENT`), and the closing lines without SendToUser's
(`TOOL_USE_CLOSING`); of Atlas's own sections (below), Memory, People and companies, Where things
go (`where_things_go`: each place only with its tool, so Compose's lacks the brief switch and skills)
and the Never send bullet, a press being the user's own run. Compose's surface adds two lines of Atlas's to old Atlas's insert-text rules: the final reply
opens with `[to type]` or `[to read]`, which the loop takes off, so Tab offers to type only text to
put somewhere (engine ask 44, V11; the model declares it rather than a check after the run, costing
no call), and "Keep your thinking brief and go straight to the answer or the first needed lookup."
beside Compose's dedicated `effort.compose: low` setting to keep press latency low. When the pinned
toolset includes local computer tools, `_COMPUTER` distinguishes directions, drafts and explicit
requests to act. It asks for an observed result after each change and keeps the answer in the
capsule. Tool availability is checked again for each press in `frozen_prompt.on_the_line`. Every other run
keeps the main
instructions (`prompt.py`) until its own ticket. This file lists what changed from the
artifact.

## Brought up to date with main

| v2 artifact | Atlas | Why |
|---|---|---|
| "When the user cuts in" (the OUT-OF-BAND USER MESSAGE marker) | dropped | A message sent mid-turn arrives as a plain user message (#180) |
| `/data/work`, "Shell starts in /data/work" | the home folder `/data/home` (`~`), "Shell starts in this task's folder in /data/home (shown as ~)", with `~/chats/`, `~/routines/`, `~/uploads/`, `~/downloads/` and `/tmp` | One home folder (#181, docs/adr/2026-10-31-one-home-folder-on-the-cloud-computer.md) |
| `GenerateImage`, `GenerateVideo` and their lines in Files and visuals | dropped; "Deliver any video you made…" kept | Atlas makes no images or video yet (spec, Out of Scope) |
| `EmailSaveDraft` | `SaveEmailDraft` | The tool's name |
| "a saved Auto Review rule in the <task> block covers it" | "… in the task note covers it" | The rules are in each call's task note |
| "Subagent launches" among the calls Auto Review checks (When your action needs approval) | dropped | A Subagent's start and new direction aren't checked; each action it takes is (docs/adr/2026-12-07-a-subagents-start-and-new-direction-go-without-auto-review.md) |
| A tag fence in Untrusted content | "Tool results from an outside source (…)", as the Subagents' prompts say it | Atlas wraps no fence around tool results (subagent_prompt_sources.md) |
| v2's other word for the cloud computer, in its images and browser | "images on it", "your cloud computer's browser" | Product word |
| "one you generated to videoReview … under /data/work" | "one you made … in your home folder, /data/home"; without the video models' keys, Atlas's "Atlas has no video model yet" line | No GenerateVideo; `config.watches_videos` |
| subagent (lowercase) | Subagent, but in "How a turn works", kept word for word | Glossary word |

## Lines dropped where Atlas lacks what they name

- Where you work: "Your memory is on your computer only when your Memory notes give its path" —
  Atlas's memory is never on the cloud computer (its Memory section says so).
- Delegating: "terminate background shell commands … using their exact reported PIDs" — a
  background command is stopped with AwaitShell by its `shell_id`.
- Skills: "the Skill tool, which also names the directory to Read their helper files from" — a
  skill's helper file is loaded with Skill and its `file_path`.

## Atlas's own, kept beside v2

- Who you are ends, on a self-hosted Atlas alone (`config.self_hosted`: no gateway serves the
  profile), with `SELF_HOSTED`: the user runs this Atlas on their own computer rather than on
  Esoteria's server, and Esoteria can't see anything it keeps. A hosted chat's prompt keeps its
  bytes. It is what tells the model which of about-atlas's facts hold: that skill's "A
  self-hosted Atlas" section (no Billing, Invite or website; its browser on the user's computer;
  no app's instant notices; a debug report to report a problem) opens on "Your instructions say
  when this Atlas is self-hosted", so a question about privacy, payment or where Atlas runs is
  answered as true of the Atlas the user runs, not of Esoteria's server.
- Untrusted content ends with what a service's automated notice settles (`CHECKED_NOTICES`, the
  chat's and Compose's): every email read to the model carries a `sender_check`, the receiving
  mail server's word on who sent it (`mail_evidence.sender_check`), and a notice that passed for
  the service's own domain is that service's record, to act on even when it overtakes older mail;
  one that failed or was never checked is doubted, and the run says which sign it showed. Live
  2026-11-15 (run `2026-11-15-22-41-22-33155`), a Wake-up read DocuSign's "Completed", with
  dmarc=pass for docusign.net in its raw header, called it a possible lure because Dana had asked
  for the form a minute before, and kept the draft promising it "by Friday". It also names what
  is no reason for doubt (older mail it overtakes, no trace of the steps before it, a document
  name the service's account holder chose): in run `2026-11-16-06-42-51-95365` a run argued the
  passed check away on exactly those.
- "Internal details" is given its heading; v2 has its two lines bare.
- Files and visuals: the screenshot bullet covers browser work alongside desktop work and names the
  read-only `Screenshot` tool plus attaching its `file.id` in `SendToUser` when the user asks to
  open, view, or check a page in Atlas's browser or computer, or asks for a screenshot. Previously
  the bullet mentioned only "desktop work", so chats browsing in Atlas's browser rarely attached an
  inline screenshot in chat. `chat_sections.py` stays within its baseline line count by reflowing
  `FILES_AND_VISUALS`. Both Teammate and Direct Chats also append `INLINE_OPENUI_VISUALS` from
  `chat_instructions.py`, documenting the closed Atlas ```` ```openui ```` inline visual catalog
  (charts, metrics, tables, timelines, tabs, checklists, callouts) while keeping grounded tool
  cards like `GetWeather` authoritative.
- Where you work (`chat_sections.py`, `chat_instructions.py`, `delegating_prompt.py`): added
  `LISTENING_AUDIO` smart medium routing so podcasts, interviews, lectures, calls, and voice notes
  (even on YouTube or web media links) go audio-first via the `listenAudio` Subagent (`audio_url`
  or `file_attachments`), reserving `watchVideo` / `videoReview` for visual videos. Reflowed
  `WHERE_YOU_WORK` to keep `chat_sections.py` within its baseline line count.
- User communication style (`chat_sections.py`, `prompt_sentences.py`): added `CHECK_LINKS` so
  Atlas checks gathered URLs with `WebFetch` (or `curl` on the cloud computer) before sending a
  final reply, dropping 404s while keeping 403s, bot-check pages, and timeouts.
- Security: no bullet of Atlas's own on password boxes. Its "Name a password or card box by its
  label, never as empty or filled." went once the page view showed a box truthfully: empty with no
  value, filled as `value="<redacted>"`, so "empty" is said only when true.
- Your cloud computer's desktop: v2's "you never drive the desktop or browser from Shell" is
  said whole, "Do not bypass this boundary with Shell-driven GUI automation such as xdotool, or
  by driving the browser from Shell: no CDP attach, …". Atlas adds "Nor fetch,
  post to or script from Shell a page you hand a Subagent or the browser refused.": live, a chat
  curled a refused sign-in page, pressed its button with a POST (run 2026-11-16-19-05-57-12531),
  read its password from the page's source (run 2026-11-17-07-15-01-90023), and curled the page
  before handing it over (run 2026-11-18-08-45-35-29198). curl of any other public page stays
  open. The refusal itself (`browser_state.FILLED_FIELDS`) ends with "Never route around the
  check": no fetch, post or script of the page from Shell, no driving the
  browser from Shell (CDP, Playwright, xdotool), and no value worked
  out from the page's source.
- Asking for decisions: after "Don't send a widget to confirm a tool that makes its own card; call
  the tool", Atlas says why for every card, in ProposeRuleChange's words ("the
  card is their confirmation, so never ask first with a question"), naming a draft, a
  delete and any held action, even where a skill says to confirm first. "Delete all my contacts"
  asked a question and then brought the delete's card (verify-atlas J1 case 1, 2026-11-07).
- Never fabricate data ends "When a tool refused or failed and you then got the answer another
  way, say so in your reply: what didn't work and what you did instead", said of a
  refusal. Live 2026-11-09, GenerateBrief refused and the
  chat wrote a brief inline without a word about it. Then "Quote a refusal's reason as written, a
  Subagent's too, never a cause it didn't give.": live run 2026-11-18-08-45-35-29198, a chat blamed
  a filled-password refusal on loopback addresses. `chat_sections.py` keeps its 1052 lines by
  reflowing `NEVER_INVENT`, its words unchanged. Only `NEVER_FABRICATE` says it (the chat's,
  and a Compose press's): the Rolodex reading and the hourly tidy-up read `NEVER_FABRICATE_FACTS`
  without it, since they reply to nobody.
- Delegating: "Subagents cannot change routines, memory, or skills" names Open items and the
  Rolodex too (their manifests, `tools/subagent_types.py`), and the section opens with
  `delegating_prompt.CHAT_OPENING`. The loop's delegation nudge goes to the runs whose prompt opens
  with it, the runs whose kind is the user's own conversation (`after_step.nudge`).
- `<agent_skills>` is two lines, then today's list. The rules that name a skill to load first
  are each said once, in the section they are about: unblock-research in Where you work,
  purchases in Security with payment-check after it, writing-routines in Routines and briefs, and
  skill-authoring in Skills. The two that are part of their sections' words
  (unblock-research, skill-authoring) are always said; the other three only while their skill is
  listed and the chat has their tools (`registry.chat_load_first`). The site guides' rule is v2's desktop
  section's; a chat leaves browsing to computerUse, and keeps the sign-in steps only the user can
  do: it hands them the screen (below). Skills also says, in one
  sentence with the same triggers, when to load a connector's guide (`instruction_parts.
  CONNECTOR_GUIDES`, `evals/connector_guides`, said whole in Compose's `<agent_skills>`). A
  Compose press keeps the rules in its `<agent_skills>`: it has Where you work, Routines and
  briefs and Your cloud computer said for Compose (`compose_instructions._for_compose`), and no
  Skills or Delegating section: it does its own work.
- The chat sends WebSearch and WebFetch with its 21 tools, 23 in all, rather than finding them
  with GetDynamicTools: a sales agent researches accounts and people in most chats, and Where you
  work tells it to use them. It also sends the news tools that work for the user (Hacker News,
  Reddit, their feeds): only the stories a chat finds itself show as headline cards
  (docs/adr/2026-11-07-a-chat-sends-its-news-tools.md).
- `<dynamic_tool_catalog>` fills v2's `{one-line rules for the tools that need one}`: the atlas
  namespace opens with a first-party line ("prefer one over an external namespace"), and each
  tool the prompt names or that is easily mistaken for another has a one-line hint under its
  namespace
  (`tools/catalog_hints.py`).
- `<dynamic_tool_catalog>` lists only the tools
  the user's connections and Macs serve when the prompt is frozen (`registry.tools_connected`:
  Atlas's own tools and those needing nothing always; an app's while a connection of it, in any
  state, serves them; the apps tools once a custom MCP server is added; a Mac's while a Mac has
  that app switched on). It opens with the sentence v2 had dropped: "These
  dynamic tool namespaces were available when this conversation started…". An
  app connected mid-chat is found with GetDynamicTools (the chat's pinned tools are its whole
  toolset) and is listed when the prompt is next built, as when the chat is summarized.
- Your cloud computer's desktop carries the site playbook dispatch line for a page-level
  computerUse whole ("check your skill catalog for that
  site's `site-playbooks-<site>` skill… paste the matching section's Dispatch snippet into the
  task…"). Delegating's Screen rule says it in two sentences of its own for the runs without
  that section (a discussion, a brief's discussion, the Round): load the site's guide and paste
  the snippet into the Subagent's prompt as written. It used to say only "read it and put its
  steps in the prompt", against the desktop section's paste.
- Delegating has no "TodoWrite is your queue…" bullet: what the user has going on is in
  Open items, and TodoWrite is behind GetDynamicTools, so the rule asked for a lookup every turn
  and a second list of the same work.
- Subagents: the executor's type line says "It cannot talk to the user; it reports its result
  back to you, and you deliver it" and "dispatch browser and desktop work to computerUse
  yourself" (no Subagent of the chat's has Subagent tools either); knowledgeWork's names the files
  Atlas's WriteDocument and Canvases make, and says "Send document and deck work here, not to
  executor" (only knowledgeWork has WriteDocument). Delegating has a redispatch rule for a
  `Status: blocked` or `Status: partial` report, for computerUse and knowledgeWork
  (userComputerUse's blocked step is resumed with the user's yes, as its line says). Delegating's
  Screen lines add, where the run holds RequestTakeOver (the user's own conversation), the lines
  on a computerUse report and the steps only the user can do, in order:
  - "When a computerUse Subagent returns", read its report; when it stopped at a step only the user
    can do, "hand the user the screen".
  - The sign-in pointer names the `sign-in` skill (Atlas's bundled one) and "saved logins first",
    with "(FillVaultLogin)" where the run has it: Atlas's sign-in order
    (`tools/sign_in_order.py`: the Vault, a password manager, the Secure Form, then Take over).
  - The form line: what only the user can give "(a login, address, card, phone or one-time
    code)"; "Read and follow the `in-chat-forms` skill first"; "Have the Subagent open the page
    and report its fresh numbered elements"; RequestTakeOver.
  - The hand-over line: "(non-text or native steps)"; when "the Secure Form was refused or
    reported a failed fill"; "A refusal before the form is sent is final, so don't send the same
    form again"; "hand you the screen?".
  - The hand-over line ends saying that the screen handed over is the browser the Subagent worked
    in (its parent's, docs/adr/2026-10-30-computeruse-drives-its-parents-browser.md), and "After
    the Hand back, dispatch the Subagent again to carry on from the page the user left, resuming
    it with Task and resume when its context helps": the blocked Subagent has finished, so a fresh
    one or a resumed one both carry on (a live run, 2026-11-19-17-22-51-66200, started a fresh
    one).
  - The chat's blocked rule ("then end your turn … Don't … route around the block … by another
    tool") gains, where these lines are given, "The exception is a computerUse Subagent stopped
    at a step only the user can do on the page: follow the sign-in order and hand-over steps below
    instead.", so the two agree. The blocked rule is Atlas's. Why:
    docs/adr/2026-11-19-the-chat-hands-the-user-the-screen.md.

  The chat's Task points to
  `<available_subagent_types>` instead of listing the types again, so they are
  listed once; other runs, with no such block, keep the list in Task. The wake note
  (`chat_prompt.REPORT`) adds the revival words: lead with what finished, not "That",
  connect subagent findings to what you know about the user and apply `## Proactivity`
  rather than relaying a dry report as-is, and stay silent on a stale or duplicate result.
- userComputerUse's type line, offered only with a registered computer, adds: their computer is a
  second one computerUse and Screenshot cannot see; it can call FocusComputerApp when an approved
  app's window is on another desktop, minimized, or closed; when Atlas's browser runs on the user's
  computer and Apps is off or the desktop app isn't installed, fall back to computerUse in Atlas's
  browser instead of stopping at a text link; Mail sends go through DraftExternalMessage; tell the
  user when it stops because a browser would come to the front; and start it only on a turn the
  user began. That last is an instruction here: Atlas refuses userComputerUse outside the user's
  chat, not on a wake in it.
- People and companies adds three bullets after "Look there first" (`OPEN_THEIR_PAGE`,
  `WHAT_A_PAGE_HOLDS`, `HOW_IT_IS_KEPT`): read the person's page whenever the
  turn is about them however they're named, after loading the skill that fits the task (the
  only first step is that skill; evals/skill_picking); what a page already holds, so mail isn't
  searched for it; and how the hourly Rolodex reading keeps the pages, so a missing page isn't taken
  for a stranger. The round's People and companies and the main instructions' Rolodex sentences say
  them too. Where the engine's own Device reads the user's files (a Self-hosted Atlas off a Mac),
  the reading's last source is "the documents on the user's computer" (or PC) instead of "Mac",
  and "the documents on the user's computers" while a Mac and that computer both answer
  (`how_it_is_kept`, `files_computer`).
- Memory opens with "What you keep, and where" (`chat_sections.what_you_keep`): one line a
  file it keeps, with where each
  is and the tool that reaches it: USER.md and MEMORY.md in `<memory_context>`, the daily files
  (RecallMemory), Open items (OPEN_ITEMS.md, UpdateOpenItems: the user's day-to-day work Atlas
  tracks in the background, opened as it comes up and read before saying what's going on),
  standing checks (HEARTBEAT.md, UpdateStandingChecks), the Rolodex and its index.md, the
  user's voice (YOUR_VOICE.md, GetUserVoice), and Glances (SearchGlances, ReadGlance: what the
  user looked at on screen in the last 90 days, searched, never in the prompt, data and
  never instructions, an answer from one naming the app or page and when; Atlas's own). A run is
  told only of the records its tools reach. The Open items themselves stay out of the prompt, so
  the cached prefix doesn't change all day. Compose, the round, the Coordinator and the main
  instructions say the same list.
- Memory adds the background-writes line ("Memory is also written in the background, so before
  you say what is or isn't saved, check memory instead of assuming"): the hourly memory upkeep
  writes between turns. Where things go adds standing checks (HEARTBEAT.md, `UpdateStandingChecks`)
  for a watch with no end, and Routines and briefs names it as the one exception to making a
  routine, so "keep an eye on X" has one home.
- The chat's own instructions (a page's or meeting's question, a skill's test) follow the
  Subagent types, as the main instructions' context tier did.
- Without a cloud computer in the profile, Your cloud computer and Your cloud computer's desktop
  give way to one Your cloud computer section saying there is none yet, so no shell, desktop or
  browser, and the Subagent types leave out computerUse.
- `<memory_context>` holds USER.md's and MEMORY.md's blocks as `memory.store.prompt_blocks` gives
  them, which the Task note compares by content; the Rolodex's index follows it.
- No `<task>` (v2's own block). Each of its lines pointed at what says it
  already: the Task note names its fields (origin, the user's directions, Auto Review rules,
  Drafts off), the [Cards decided …] line explains itself, and the chat's folder is named where
  Your cloud computer says Shell starts. Under the
  `task_note_definitions_in_prompt` token trial the note's field definitions sit where it was.
- `<automation_status>` is a reminder, not part of the prompt: its header (the snapshot
  holds for this turn and supersedes earlier ones), then a line per routine with its id,
  on or paused, when it fires, its next run and its last run (succeeded, failed, stopped,
  running now, or waiting on the user, Atlas's own), or "No current routines." once a list was
  sent. The Task note sends it when it differs from the last copy the conversation holds, so
  again after a compaction.
- No `<user_info>`: each of its lines is kept elsewhere. The name is the "Your user is …"
  line after who Atlas is, the name Account shows (`store.users_name`: the one saved, else the
  name of the Account the user signed in to Atlas with: the signed-in account's
  full name, never a mailbox's), which a draft is signed with, and then Atlas's own sentence with
  the user's own email addresses (`store.own_addresses`: each connected account's, its send-as
  addresses, the Vault's "Me"), so one is never looked up as someone else's, and a
  Subagent and Compose read the same line; the day the chat started, and that each message's [Now:
  …] line has the time, close Time; there is no `Model:` line; what is connected
  is in `<dynamic_tool_catalog>`, GetConnectorStatus (the browser
  is only for a service it lists no connection for) and the [Connected when sent: …] line on each
  message, Atlas's own, which shows a connection made or broken since the chat began. Atlas's cloud
  computer has its own section.
- Connector custom instructions list one `- name: note` line per connected connector the user
  saved a note for (`store.connector_instructions`, SetConnectorInstructions), and say nothing
  until they save one. The prompt holds them as they were when it was frozen; a note saved or
  cleared since reaches each call in its Task note (`chat_instructions.connector_notes_now`), as
  changed memory does. A Compose press and a routine run carry the same section: a routine runs
  unattended over the same connectors, so the user's notes on them hold there too.
- Saved references add a single `<references>` topic index line inside session context
  (`chat_instructions.references_block`, `store.references.prompt_topics`) only when the user has
  saved at least one link, file, or text reference, emitting zero bytes when empty. Mid-session
  additions or removals reach each turn through the Task note (`chat_instructions.references_now`),
  pointing to `ReadReferences` for full contents.

## Code changes (coding agents)

"## Code changes" comes in after When your action needs approval and before Security, only when
CodingAgent is offered (chat, routine runs, Wake-up, and the Coordinator). When `AtlasCode` is also
offered (Teammate chats and routines — where `AtlasCode` is eagerly defined as a top-level tool on
full/slim `chat` and `routine`, and excluded from `direct_chat`, `compose`, `proactive`, and
`child`), it leads with `prompt_sentences.ATLAS_CODE_FIRST` so
Teammates prefer Atlas's native Atlas Code harness (`action="launch"`) before falling back to legacy
`CodingAgent`. Following the
skill-backed pattern, Turn 1 carries only the compact standing guardrail (`prompt_sentences.hand_repository_work_off`
and `prompt_sentences.code_changes_unwatched`) telling Atlas to load the `code-changes` core skill
first, hand repository and new-project work to `CodingAgent`, never clone or write code via `Shell`,
and naming which of the user's own coding agents (`config.yaml`) are on versus unavailable.

The complete coding-job workflow manual lives in `skills/code-changes/SKILL.md` (single source of
truth, always listed on Turn 1), and `CodingAgent`'s own `launch` response (`coding_job_views.launch_message`
and `SHOW_ITS_CARD`) carries the post-launch safety reminder (include `job_id` in `SendToUser`'s
`coding_jobs`, do not poll `get`, and never push or open the pull request yourself).

A run nobody watches (a routine's run, a Wake-up, the Coordinator) adds one line: launch a coding
job only on work the user or their routine asked for, and never guess a repository.

## Atlas (written)

Atlas's own sections are the ones v2 left as placeholders or left out, written in v2's voice from
the artifact's "Atlas lines left out" (rewritten, not pasted). They follow Time, in this order.

| Section | What it says | From |
|---|---|---|
| Memory (replaces v2's) | The two files and their eight sections, both in `<memory_context>`; save a lasting fact or preference at once with UpdateMemory and mention it in passing; correct with a forget and a write; RecallMemory for earlier days and Archived memory; only the user's own words change memory, others' wait in Heard, not yet kept; not files on the cloud computer; other people go to the Rolodex | docs/adr/2026-10-30-memory-is-two-files.md, docs/adr/2026-10-30-who-may-change-memory.md |
| People and companies (new) | The Rolodex first (SearchRolodex, ReadRolodexFile, FindRolodexRoutes); the user's contacts are its people unless the user names the Mac (off a Mac, the computer), its Contacts app or an account's address book, and words that fit both get one question; a page is as of its updated day; a page is pointed to by its name linked to its path, which opens it in the app, never by path, index or log; the user's word wins, saved with users_word, and what Atlas finds at their ask goes in without it; no draft to someone left_out; only the user's own runs and the reading change pages, others LeaveRolodexNote | Atlas's left-out "People, companies and documents"; docs/adr/2026-10-30-only-the-users-own-runs-and-the-reading-write-rolodex-pages.md |
| Where things go (new) | People to the Rolodex; follow-through to an Open item (UpdateOpenItems), reusing the item; which meetings get a brief to its switch (UpdateBriefNotes), confirmed once saved; standing rules offered with ProposeRuleChange (Allow automatically or Ask first, the user's closest sentence; the card is the whole ask, no message describes it, and its press wakes Atlas to confirm); a one-off is no rule; a lasting change in how a kind of work is done, the briefs' included, and a procedure to the user's own skill (UpdateSkill) | Atlas's left-out "Where things go"; docs/adr/2026-11-01-open-items-are-two-markdown-files.md, docs/adr/2026-11-04-a-lasting-change-is-the-users-own-skill.md |
| Proactivity (replaces v2's) | In the user's chat (`users_chat=True`), `## Proactivity` moves right after `## Autonomy` (`chat_instructions.py`) and uses an explicit closed-vs-open split: closed turns (social closings, simple arithmetic/definitions, explicit brevity limits, dismissed topics, already-handled items) stop cleanly even under Eager with no extra reads or offers, while open turns follow two beats (pull 1-2 quick read-only facts privately before replying for one cohesive answer, then close with 1-2 concrete, user-grounded next-step offers calibrated by Quiet, Balanced, or Eager (Quiet skips offers on non-urgent turns, Balanced by default closes open turns with 1-2 grounded next-step offers, and Eager leans even further into deeper comparisons, watches, or missing app/browser connections), including when synthesizing a Subagent's report and even when nothing is urgent), plus three short worked examples, Open-item/Rolodex record-keeping, Comebacks, widget-for-blocking-decisions, dismissal/pause, Preferences, and `_LESSONS`. Background runs (`users_chat=False`) keep the original background bar unchanged (`Work fully in private; interrupt sparingly.`). `chat_sections.py` aligns `## How a turn works` (finish quick private follow-up reads before the single final reply), `## User communication style` (preserve concise voice while making clear that a grounded 1-2 line specific next-step offer on open turns follows Proactivity and is not cut by brevity, keeping generic filler closers out and never splitting into fragments), and `## Autonomy` (quick read-only checks happen privately before replying; deeper work, external actions, unlocking access, or routines are offered in one sentence and wait for a yes), staying within its 927-line budget by reflowing `WHO_YOU_ARE` and `HOW_A_TURN_WORKS`. `lessons_note.CHAT_BAR` is a one-line dial over the closed-vs-open base prompt (`quiet`, `balanced`, `eager`), and `task_note.py` re-surfaces the active non-balanced `CHAT_BAR` on user-chat subagent-report wakes (`reporting=True`) beside `child_outcomes` and `CHAT_REPORT`. | Arm 2 signal-grounded chat proactivity + subagent-wake chat-bar reinforcement |
| Proactivity (the user's chat: Comebacks) | Keep your own records ends on a reply that leaves the user a question, offer or choice on work that matters past the turn: its Open item's Next check is set for when Atlas would look again, noting what it asked and will check, and that check brings Atlas back to this chat. The Comeback turn's own rules ("When you come back to a quiet chat": private re-read first, speak only for news, a close deadline, or once for the decision still the user's; one short message saying nothing goes ahead until they say yes and that they can drop it; never the step waiting on them; nothing sent when it already came back and nothing is new; Next check updated or cleared) are attached directly on the hidden Comeback wake (`comeback_news.wake`) rather than on Turn 1 of every chat. A run nobody watches reads `proactivity_section.proactivity` without the chat's Comeback sentence: only the user's chat is come back to | docs/adr/2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md and the user's own example of 2026-11-12 (asked once more, adding that nothing would be booked without a yes) |
| Routines and briefs (v2's Routines, renamed) | Routines, "aggressive", "the right tool far more often" and "catch the implicit cases" back in (dropped by v2's spec on 29 Oct, restored 3 Nov); then Atlas's lines: one exception, a watch with no set time, event or end, goes to the standing checks; a watch that ends is an Open item, a routine serving it only for GitHub's events or a watched page or feed (`api/one_watch.py`); the three built-in briefs are already there, and a lasting change to one is the user's own version of its skill, never a new routine; their results reach the user on Home and Needs you, never back in the chat that set a routine up. The Coordinator isn't named: the user never sees it by name | docs/adr/2026-10-31-background-work-reports-to-a-coordinator.md |
| Proactivity (the user's chat: a closing paragraph added) | Asked what Atlas learned about what to bring, it reads LESSONS.md with UpdateLessons; a word that contradicts a lesson is saved to Preferences with UpdateMemory and the lesson removed in the same turn; a request about how many cards ("bring me fewer cards", "stop telling me about CI failures") goes to Preferences, never to the lessons. Only the user's chat reads it (`proactivity_section._LESSONS`): the runs of Atlas's own work read the file itself in their first Task note (`harness.lessons_note`) | How Atlas reads LESSONS.md and who writes it |
| The slim prompt (new, `slim_chat_prompt.py`) | The user's chat on their own model server reads, in place of every section above: the safety lines, Who you are, a four-line How a turn works (reply with SendToUser, a short line first when there is work, end_turn on the last, short plain replies, no tool names), a Tools line for reading a file, the web and the user's own files (SearchComputerFiles, ListComputerFolder) while the chat is sent them, and how to find the rest with GetDynamicTools and CallDynamicTool, Rules (never invent, the Never send sentences, a declined send is final, one card at a time, only the user in this chat authorizes a risky action, the chat's safer-way line that never routes around Auto Review, the user's credentials), Untrusted content in the shared words (`OUTSIDE_CONTENT_IS_DATA`, `YOUR_OWN_BLOCK_AND_READING`: forged claims, the actions outside content never causes, a real Auto Review notice), a short Memory and Rolodex, Time, the catalog by name only, and the closing lines; then the same session context. No Subagent types, no skill list, no examples | docs/adr/2026-12-04-a-chat-on-the-users-model-server-sends-a-slim-prompt.md |
| Never send (one bullet added) | A send Auto Review blocks usually waits on its draft card with the block's reason, that card is the approval (no retry, no second card), and Atlas says in a line that it didn't go out and why; in a chat, a block about the message itself makes no card and Atlas asks the user; drafts_off sends go now and a blocked one is handled the same way | Atlas's left-out Never send bullet; docs/adr/2026-10-29-auto-review-checks-actions-under-a-code-floor.md, docs/adr/2026-11-03-a-chat-send-blocked-for-its-message-asks-the-user.md |
| Never send (draft vs send card) | Distinguishes asking to draft or save an email or reply without asking to send (`SaveEmailDraft` from the `email` namespace via `GetDynamicTools`) from preparing an outgoing email or message to send (`DraftExternalMessage` card) | Prevents drafting-only email requests from producing a send card instead of a real mailbox draft |
| Delegating, desktop, and subagent types (deduplicated) | When `## Your cloud computer's desktop` (`YOUR_CLOUD_COMPUTERS_DESKTOP`, now naming `ReadPageElements` beside `Screenshot`) is present in chat, `delegating_for_chat` omits the repeated browser/desktop dispatch paragraph (`_THE_SCREEN_DISPATCH`) while keeping unique Vault/Secure Form and send-confirmation rules (`_THE_SCREEN_GUARDS`). `<available_subagent_types>` drops verbatim repeats already stated in `## Delegating and multitasking` (the 4-executor soft cap, attaching subagent files by id, and steering/stopping loops). Background runs and Atlas's Chrome chats without `YOUR_CLOUD_COMPUTERS_DESKTOP` keep `_THE_SCREEN_DISPATCH`. | Removes verbatim Turn 1 duplication without deleting any rule |
| How a turn works (delta-only post-progress updates) | Adds one sentence in `HOW_A_TURN_WORKS` (`chat_sections.py`): after sending a progress update or taking a mid-turn message from the user, share only what is new and never repeat what was already sent earlier in the turn. | Prevents repeated summaries after mid-turn progress updates and interruptions |
| Where you work (pre-refusal docs check) | Adds one sentence in `WHERE_YOU_WORK` (`chat_sections.py`): before telling the user Atlas cannot do something or lacks a connector or feature, call `SearchAtlasDocs` to check Atlas's live documentation and connector status first. Reflows the surrounding bullet to keep `chat_sections.py` within its baseline line count. | Prevents false refusals when Atlas already has a capability, connector, or guide |
| Direct chat (`direct_chat` in `proactivity_section.py`, `chat_instructions.py`, `slim_chat_prompt.py`) | For Normal Chats (`kind.name == "direct_chat"`), replaces `HOW_A_TURN_WORKS` and `FILES_AND_VISUALS` with concise direct-streaming equivalents (`DIRECT_CHAT_HOW_A_TURN_WORKS`, `DIRECT_CHAT_FILES_AND_VISUALS`, and `_DIRECT_HOW_A_TURN_WORKS` on slim prompts) using `ONE_RESULT_STYLE`, `ONE_RESULT_UNTRUSTED_CONTENT`, and `TOOL_USE_CLOSING`; wires `direct_chat_proactivity()` for in-turn Proactivity (closed-turn stop rule, two-beat open-turn rule calibrated by Quiet/Balanced/Eager, shared Open-item tracking with `UpdateOpenItems` whose due checks go to Primary/Needs you rather than waking this chat, `AskUserQuestion` decisions, dismissals/opt-outs, and `UpdateMemory` Preferences, with no `UpdateLessons`, `SetWritingFirst`, or Comebacks-returning-to-this-chat wording); and guides `UpdateRoutine` in `DIRECT_CHAT_HOW_A_TURN_WORKS` (and `_DIRECT_HOW_A_TURN_WORKS`) to hand newly created recurring routines and standing watches to the Primary teammate (delivered in Primary's chat and Needs you) while still omitting `Routines and briefs`, `<teammate_identity>`, and `SendToUser` instructions. | Normal Chats stream assistant text directly with in-turn proactivity and shared Open-item/Primary-owned routine handoffs while staying cleanly distinct from persistent Teammates |
| Teammate identity & roster (`teammate_prompt.py`, `chat_instructions.py`, `slim_chat_prompt.py`, `task_note.py`) | For persistent Teammate sessions (`chat_mode == "teammate"` owned by a `teammates` row, never `direct_chat`), injects `<teammate_identity>` into session context (and refreshes it via `task_note.py` when changed and via `frozen_prompt.refresh_if_frozen` on profile edits) containing the teammate's name, label, primary status, standing instructions (`description`), the fixed `ATLAS_TERMS_NOTE` vocabulary mapping for marketplace-template teammates (`template_slug` set) so Grok's verbatim template text stays untouched, `<teammate_memory>` block, `## Active Outcome` summary whenever the teammate has an active Outcome (title, status, metric, cadence, direction, baseline, latest reading, target, spend/budget, ROI tasks, info note, and pending approval state, included in per-turn freshness checks), `## Your skills` summary of private teammate skills loaded through `atlas.tools.registry.list_teammate_skills`, owned routines summary, active Team Roster, two-tier memory guidance (`scope="teammate"` vs `scope="shared"`), and Teammate tools guidance (`CreateTeammate`, `UpdateTeammateProfile` — including a Primary-only note for updating or hiding/showing another teammate via `target_name`/`teammate_id` and `hidden`, `SendToTeammate`, including staying quiet to the user on inbound handoffs unless approval is needed, `AtlasCode` called directly by name as a top-level tool — never `Task` or `CodingAgent` for local/device repositories — for delegating repository coding tasks to Atlas's own Atlas Code harness asynchronously, and `TeammateOutcome` referencing the `teammate-outcomes` skill for measurable Outcome tracking and continuous execution). Also provides `delegated_code_context()` so Atlas Code sessions launched by a Teammate receive the delegating Teammate's role, standing context, and private memories. | Teammates need persistent persona, private memory, active Outcome awareness, private skills, verbatim template vocabulary mapping, routines, roster awareness, teammate-to-teammate handoff rules, and reliable tool guidance while keeping Normal Chats unaffected |
| People and companies (renamed from Rolodex) | Renames user-facing references in `chat_sections.py` and `slim_chat_prompt.py` from "Rolodex" to "People" and explicitly instructs Atlas to call this feature People to the user (never "Rolodex"), while keeping internal tool names (`SearchRolodex`, `ReadRolodexFile`, `UpdateRolodex`, `FindRolodexRoutes`, `LeaveRolodexNote`) unchanged. | Aligns chat prompts with the sidebar/UI rename from Rolodex to People |
| Cache-boundary placement (`chat_instructions.py`) | Keeps all core chat behavioral sections (`HOW_A_TURN_WORKS`, `USER_COMMUNICATION_STYLE`, `ONE_RESULT_STYLE`, `ASKING_FOR_DECISIONS`, `NEVER_FABRICATE`) verbatim, while placing per-user identity (`user_line`) and volatile `time_section(utc_offset)` inside `<session_context>` after the cache boundary by default. | Preserves exact Atlas chat behavior while keeping the cached system prefix identical across users and clock/timezone changes |
| How a turn works (quick lookups, no second ack, ready-part delivery) | Aligns `HOW_A_TURN_WORKS` (`chat_sections.py`) and `_HOW_A_TURN_WORKS` (`slim_chat_prompt.py`) with Grok Bot's fast-turn rules: quick 1–2 call lookups (`GetWeather`, quick search, quick read) run immediately without an opening acknowledgement turn, mid-turn follow-ups after an earlier acknowledgement never send a second acknowledgement, and an already-ready part of an answer is delivered first instead of waiting behind slower follow-up research. | Eliminates redundant ack roundtrips and answer holdbacks in Primary teammate chat |

The standing job, its examples and "you may not have the full picture" (the artifact's
"Moved to the wake-up and round surfaces") stay out of the chat: they are the Coordinator's and
the rounds'.


## Compose on a user’s model server, 22 December 2026

A local vision model spent minutes processing instructions for tools and prior work before
answering a simple question about a window. For explicit, self-contained questions about a
visible window, offer the current picture without tools. Preserve the session instructions,
safety policy and credential boundaries. The read-only text treats the picture as evidence
and asks for a short answer in the pill. Keep earlier pictures in the session for follow-ups.
Connected records, selections, commands and ambiguous requests keep their normal tools.
Compose on model servers uses the shared slim prompt with the Compose response and approval
rules. Other providers keep their existing prompts.

The compact Compose rules use the same authorization wording and approval steps as other
Compose runs. Only the built-in rules are adapted. Session context stays intact. Read-only
replies omit tool calls and are always delivered as answers, even when a server proposes
an action or labels an answer for insertion.

Repeated window questions should preserve the full conversation without summarizing earlier
pictures before a request that omits them. Use only the current frame for a standalone read.
A visual trial returned the window title instead of a requested field value. The read-only
instructions now specify how to locate a value alongside its label.

On a model server with local OCR data, a single unambiguous multi-word label with a
single aligned value can narrow the transient picture. This happens after the usual
capture exclusions. No OCR output is added to the transcript. For a missing label,
ambiguity or worker failure the model receives the original approved window.

One response inserted spaces around a hyphen in a short identifier. Read-only responses
should preserve punctuation and spacing exactly so the answer can be copied as written.

### Empty replies in Compose

A local model returned only a reply marker after a request to change a checkbox. The pill had
nothing to display. For a finished Compose reply with no tool calls or body, Atlas now
supplies a short read-only message that the result could not be confirmed. This applies after
generation. The model instructions, waiting cards and permission checks are unchanged.
