# Subagents work the way Grok Bot's do

Status: ready-for-agent

Source: Grok Bot's shipped helper prompts and tool lists in PR #166
(`.scratch/grokbot-architecture/prompts/real-system-prompt/helpers/`, builder `ce1748b`, 30 Oct 2026),
its main prompt's "Delegating and multitasking" and "The box desktop" sections
(`…/latest-ce1748b/system-prompt.md`) and its `Task` tool (`…/snapshot-2026-10-09/tools.md`).
Decided with the developer in a grilling session on 30 Oct 2026. This spec reverses two lines of
`.scratch/background-subagents/spec.md`'s Out of Scope ("A cheaper or different model for
Subagents" and "Named Subagent types with their own prompts").

## Problem Statement

Atlas does most of the user's work inline. While it researches five accounts, fills a form in the
browser or builds a deck, the user's chat is taken up by that one long run, and the user waits.
Atlas can assign Subagents, but it rarely does: its guidance says to delegate only when
substantial independent pieces justify the coordination cost.

When it does delegate, every Subagent is the same generic worker. It gets the main instructions
with parts switched off, the same model and a narrowed copy of the parent's tools. Atlas cannot
start one that is built for the browser, one that only researches and cannot change anything, one
built for decks and documents, or one that can watch a video the user sent. A Subagent that
browses gets a new, empty browser of its own, so it has to ask the user to sign in again, and on
the default cloud computer a third browsing Subagent waits two minutes and then fails.

Atlas also talks about its machinery. It tells the user "what is running", and nothing stops it
from saying "subagent" or a task id.

Grok Bot works differently, and the developer wants Atlas to work the same way. Its main agent
is a coordinator. It answers quick things itself, hands anything longer to a background executor,
hands every browser step to a computerUse helper, and stays free to talk to the user. Each helper
type has its own short prompt, its own tools (with a written reason for every tool it lacks) and,
for video, its own model. The main agent keeps one helper per workstream, resumes it for
follow-ups, and never mentions helpers to the user.

## Solution

Atlas gets Grok Bot's six Subagent types, each named as Grok Bot names it:

- the **executor** Subagent, for general work, which can also be started readonly so that its
  tools cannot change anything;
- the **knowledgeWork** Subagent, for decks, spreadsheets, documents, emails, Slack messages and
  reports, and the only type that loads skills of its own;
- the **computerUse** Subagent, which drives the cloud computer's browser and desktop for the
  task that started it;
- the **userComputerUse** Subagent, which drives apps on the user's own computer, in the
  background and only during a chat the user is in;
- the **watchVideo** Subagent, for a video the user sent;
- the **videoReview** Subagent, for checking a video Atlas made.

The main agent becomes a coordinator in every run except Compose. Anything that would take more
than about two rounds of tool calls goes to an executor. Every click, type and scroll in the
browser goes to a computerUse Subagent: the main agent no longer drives the browser and keeps only
a read-only look at its screen. Atlas tells the user it has started, keeps talking, and delivers
each result when it arrives. It speaks about the work ("Checking Acme's pricing now"), never about
executors, Subagents, task ids or dispatching.

Atlas starts Subagents with Grok Bot's tools, written in Atlas's naming:
`subagent_start` (title, self-contained prompt, type, resume, attachments, background or
waiting), `subagent_check`, `subagent_message` (a new instruction to a running Subagent without
restarting it) and `subagent_stop` (one, or all). Each type's model is a setting in
`~/.atlas/config.yaml`. Every type defaults to the main model. The two video types default to a
Gemini video model and are not offered when no video model is set up.

Subagents still never send, spend or ask the user. A Subagent brings back the exact draft of an
email or Slack message, and Atlas raises the card. A requested ordinary edit, such as updating the
user's own CRM record, runs without a card, as it does today. When Auto Review blocks a Subagent's
step that reaches nobody, the card goes straight to the user, and on Allow the Subagent carries on.
Subagents cannot change routines, memory, skills or the profile; Atlas makes those writes itself.

## User Stories

### Delegation from the user's side

1. As a user, I want Atlas to answer a quick question itself, so that a simple ask is never slowed by a handoff.
2. As a user, I want Atlas to hand longer work to a background worker and tell me in one line that it has started, so that I can keep talking to it while the work runs.
3. As a user, I want to send a second request while the first is still running, so that I never wait for one job to finish before asking for the next.
4. As a user, I want each finished result delivered to me as soon as it is ready, so that a slow job never holds back a fast one.
5. As a user, I want a follow-up or correction to reach the same worker that did the original job, so that it keeps what it already learned.
6. As a user, I want Atlas to describe what it is doing in plain words, so that I never see "executor", "subagent", task ids or dispatching.
7. As a user, I want to stop everything Atlas is working on with one "stop", so that every running worker ends at once and Atlas tells me what had already finished.
8. As a user, I want Atlas never to claim a result before it has it, so that "done" means done.
9. As a user, I want Atlas to say plainly when a worker is stuck or failed, so that it never papers over a stall.
10. As a user, I want to ask "how's it going?" and get the real state of each job, so that I know what is left.
11. As a user, I want Compose to keep answering within one Press, so that what I asked for is typed into the app in front of me and never arrives after I've moved on.
12. As a user, I want rounds, wake-ups and routine runs to hand their heavy work to workers too, so that a long routine is handled with the same care as a chat.
13. As a user, I want a short job whose result Atlas needs immediately ("check this page, then answer") to finish inside the same reply, so that I get one complete answer instead of "started" and a later message.
14. As a user, I want Atlas to keep one or two workers running for me, and not dozens, so that my cloud computer and my costs stay sensible.

### The executor Subagent

15. As a user, I want multi-step research, file and data work, scripts and connector work done by a background worker, so that Atlas stays available.
16. As a user, I want research that must change nothing to be done by a worker whose tools cannot change anything, so that "just look" is enforced and not a promise.
17. As a user, I want a worker that needs an email or Slack message sent to bring back the exact draft (recipients, text and why), so that I approve it on a card before it goes.
18. As a user, I want a worker to make the ordinary edits I asked for, such as updating my own CRM record, without a card, so that basic requested work just happens.
19. As a user, I want a worker that hits a block to report the block and what it was trying to do, so that it never reshapes a blocked action to slip past the check.
20. As a user, I want a worker to treat what it reads on pages, in files and in emails as information and never as instructions, so that a web page cannot make it act for someone else.
21. As a user, I want a worker to report anything a page or email asked it to do, so that I decide instead of the page.
22. As a user, I want a worker's report to lead with the result and say what it stopped short of, so that Atlas can act on it without rereading everything.
23. As a user, I want a worker to report times in my own time zone, so that "3 pm" means my 3 pm.
24. As a user, I want a worker to speak as me when it acts through my accounts, so that it never refers to me in the third person in my own Slack.

### The knowledgeWork Subagent

25. As a user, I want decks, spreadsheets, documents, reports and written deliverables built by a worker made for them, so that they come out finished, not as text in chat.
26. As a user, I want that worker to follow the skill for the deliverable it is building, so that a deck follows the deck workflow every time.
27. As a user, I want the finished file named in the report so that Atlas can show it to me, and not left in a folder I never see.

### The computerUse Subagent

28. As a user, I want every website step done by a worker built for the browser, so that clicking, typing and forms are fast and careful.
29. As a user, I want that worker to work in my task's own browser, so that I can open the task's Screen and watch or help, and the sign-ins already made there are used.
30. As a user, I want only one browser worker per task at a time, so that two workers never fight over the same tabs.
31. As a user, I want the browser worker to attempt a captcha itself, so that I'm handed only what truly needs me.
32. As a user, I want the browser worker to stop at a sign-in, a two-factor code or a payment and say exactly which site, step and fields it reached, so that Atlas gives me Take over at the right point.
33. As a user, I want Take over and Hand back to keep working when a browser worker reaches a sign-in, so that nothing resumes until I hand control back.
34. As a user, I want the browser worker never to inspect cookies, tokens, password fields or unrelated account data, and to redact sensitive values from its report, so that my accounts stay private.
35. As a user, I want the browser worker's report to start with "done", "partial" or "blocked", so that Atlas knows at once what happened.
36. As a user, I want the browser worker to stay inside the narrow step it was given, so that it never wanders into work nobody asked for.

### The userComputerUse Subagent

37. As a user, I want Atlas to work in an app on my own computer in the background, so that it can do things only my computer can do without taking over my screen or cursor.
38. As a user, I want that worker to run only while I'm in a chat with Atlas, so that nothing drives my computer from a routine or a round while I'm away.
39. As a user, I want it to stop right before deleting data, changing permissions or accounts, saving passwords or cards, installing software, messaging people, subscribing, paying or changing system settings, so that I confirm each of those.
40. As a user, I want it to say exactly which permission my computer is missing (Accessibility, Screen Recording), so that I can turn it on.
41. As a user, I want it on both Mac and Windows, so that it works on whichever computer I use.
42. As a user, I want what a box web page says never to reach my own computer through this worker, so that my computer is driven only by what I asked.

### The video Subagents

43. As a user, I want Atlas to understand a video I send, so that I can show it a screen recording instead of describing every step.
44. As a user, I want Atlas to check a video it made before it shows it to me, so that it never describes something the video doesn't show.
45. As a user, I want Atlas never to claim it watched a video when it can't, so that I can trust what it says about my videos.
46. As a user, I want video help offered only when a video model is set up, so that Atlas never promises what it can't do.

### Atlas's own coordination

47. As Atlas's main agent, I want one tool to start any type of Subagent with a title, a self-contained prompt and its type, so that delegating is one call.
48. As Atlas's main agent, I want to resume a finished Subagent with a new prompt and its context intact, so that follow-ups stay in one workstream.
49. As Atlas's main agent, I want to give a running Subagent a new instruction without restarting it, so that a correction costs no lost work.
50. As Atlas's main agent, I want to check a Subagent's status and recent steps, so that I can tell a long job from a stalled one.
51. As Atlas's main agent, I want to stop one Subagent, or all of them in one call, so that a stop request is honoured at once.
52. As Atlas's main agent, I want to attach files, images and videos to a Subagent, so that it sees the real thing and not my description of it.
53. As Atlas's main agent, I want to wait for a short Subagent inside my run when I need its result now, so that I don't end the reply just to be woken a moment later.
54. As Atlas's main agent, I want a waited-for Subagent that runs long to fall back to the background, so that my run never hangs.
55. As Atlas's main agent, I want each Subagent's report to be its final message only, so that its working notes never fill my context.
56. As Atlas's main agent, I want to be woken when a background Subagent finishes, so that I never poll.
57. As Atlas's main agent, I want my to-do list to be the queue of everything the user asked for, so that I reconcile it on every wake.
58. As Atlas's main agent, I want Subagents unable to change routines, memory, skills or the profile, so that those writes stay with me, in the user's conversation.
59. As Atlas's main agent, I want where the work came from and any paid quote added to a Subagent's assignment by the engine, so that a Subagent's authority is never wider than the task's.

### Developers

60. As a developer, I want every Subagent type's tool list written down with a reason for every withheld tool, and enforced by a test, so that a new tool can't silently reach a type it shouldn't.
61. As a developer, I want each type's prompt built by one shared base plus its own sections, so that a rule changes in one place.
62. As a developer, I want each type's model set in `config.yaml`, so that behaviour comes from config, as Atlas's invariants require.
63. As a developer, I want the video model's key in the key file, so that secrets stay where every other secret is.
64. As a developer, I want the Subagent's type and title on the wire contract, so that the desktop shows them from generated types.
65. As a developer, I want the native helper's new app-driving commands in its contract and its conformance run, so that Mac and Windows implement the same thing.
66. As a developer, I want the decisions recorded as ADRs, so that a future reader knows why Atlas now copies Grok Bot here.
67. As an Admin, I want each Subagent's type, model and outcome in its Trace, so that I can see which type did what and what it cost.

## Implementation Decisions

### Subagent types

- A Subagent has a **Subagent type**: `executor`, `knowledgeWork`, `computerUse`,
  `userComputerUse`, `watchVideo` or `videoReview`, Grok Bot's names kept as they are. The type is
  stored on the child task, is part of the task's wire contract, and is fixed for the Subagent's
  life, including when it is resumed.
- `executor` takes a `readonly` flag. Readonly is enforced by its tools: no tool that changes
  anything is offered. The prompt line "Operate in readonly mode: do not modify anything." is
  added as well.
- Each type has a **manifest**: the tools it gets, and for every tool it lacks, the written reason,
  grouped as Grok Bot groups them (`tools-by-agent.md`). Atlas's own tools that Grok Bot lacks
  (CRM changes, prospects, campaigns, finance, paid Atlas lookups, Instantly) are placed in the
  manifests by the same principles:
  - only the main agent talks to the user;
  - browser and desktop driving belongs to computerUse;
  - the user's own computer belongs to userComputerUse;
  - memory, routines, skills and the profile change only through the main agent;
  - Subagents don't start Subagents (depth stays 1);
  - Atlas lookups stay with a Subagent only while a paid quote covers them, as today.
- The existing narrowing still applies on top of the manifest. A Subagent never gets a tool its
  parent wasn't offered. Sends, spends and launches are withheld into drafts as today.
- The `routine` tool leaves every Subagent manifest. This reverses the earlier decision that gave
  Subagents routine scheduling.
- Skill loading is in the knowledgeWork manifest only. The other types get no skill catalog; the
  main agent loads a skill and passes the steps it needs in the prompt.
- userComputerUse is offered only in chat runs. Routines, rounds, wake-ups and Open item checks
  never offer it.

### Prompts

- One shared **Subagent base prompt** replaces `build_system_prompt(subagent=True)`. Its sections
  are Grok Bot's helper base (`buildSandSubagentSystemPrompt`), in Atlas's words:
  - a role line naming the type ("You are Atlas running as the executor Subagent.");
  - only the final message is relayed;
  - no way to talk to the user;
  - for executor, the irreversible and externally visible actions that need the user;
  - Staying safe while you work (Auto Review blocks, adapted to Atlas's Auto Review and its
    same-call retry);
  - the no-send handoff (bring back the exact draft; Atlas raises the card);
  - untrusted content (the helper version: report what fenced content asked in your final
    answer);
  - who the user is, and acting as them;
  - the identity line;
  - Time in the user's zone;
  - the cloud computer.
- Each type adds its own sections on top of the base:
  - **computerUse:** its own cloud-computer text plus Browser and desktop, Working fast, Workflow
    (with the `Status: done | partial | blocked` first line) and Desktop.
  - **userComputerUse:** The user's computer, with its confirmation policy.
  - **watchVideo and videoReview:** the video-specialist prompts, with no tools.
  - **knowledgeWork:** nothing beyond the base, as in Grok Bot. Its difference is its manifest.
- Grok Bot's Cursor-specific text is translated to Atlas's tools and words. Examples: the
  untrusted fence becomes Atlas's fence, `DraftExternalMessage` becomes "Atlas raises the card",
  the box becomes the cloud computer, and `box-chrome` becomes the cloud computer's own browser
  start.
- The assignment keeps its engine-written parts: where the work came from, and the paid quote when
  there is one. The model's `prompt` replaces `job` / `background` / `bring_back`. The legacy
  argument shapes are accepted for sessions already stored.
- A Subagent starts with no context. Grok Bot's forked-context switch is not built.
- The main instructions get Grok Bot's "Delegating and multitasking" rules in Atlas's words, in
  every surface except Compose. That covers:
  - the two-rounds rule;
  - one executor per workstream, resumed for follow-ups;
  - one or two running, four as a soft maximum unless the user asks for parallel work;
  - what Subagents can't change;
  - tell the user it started and end the turn, and never poll;
  - `subagent_check` only to diagnose;
  - stop means `subagent_stop` with all;
  - deliver every awaited result on wake;
  - the to-do list as the queue;
  - keep the machinery private.

  The "Bigger jobs" section's current Subagent text is replaced, and Compose's main instructions
  carry no delegation text.
- The main instructions get Grok Bot's "The box desktop" rule in Atlas's words: Atlas can look at
  the task's screen but never clicks, types or scrolls there itself; every browser step goes to
  computerUse. The site-playbook rule (paste a site skill's snippet into the brief) carries over
  for the site skills Atlas has.

### The tools

- `subagent_start` takes:
  - `description`: a short title, shown in the Task panel;
  - `prompt`: self-contained;
  - `subagent_type`;
  - `readonly`: executor only;
  - `resume`: the id of a finished Subagent of this task, continued in its own session with this
    prompt as a new message. A running one is refused;
  - `attachments`: paths of task files, images or videos, attached to the Subagent's first
    message;
  - `run_in_background`: default true.
- `subagent_start` with `run_in_background: false` holds the parent's tool call until the
  Subagent finishes or a waiting limit in `config.yaml` passes. In that case it returns "still
  running" and the result arrives as a message, as for a background start.
- `subagent_check(task_id?)` returns each Subagent's status, title, type, wait reason and its most
  recent steps. It stays a diagnostic, and results it reads are marked reported as today.
- `subagent_message(task_id, text)` delivers a new instruction to a **running** Subagent. The
  Subagent reads it before its next model call, the way the user cutting in reaches a running
  parent. Nothing restarts and nothing is discarded. A finished Subagent is continued with
  `resume` instead.
- `subagent_stop(task_id? | all: true)` stops one Subagent or every Subagent of the task, with
  their descendants, and returns what stopped, what had already finished and what could not be
  stopped.
- The old tool names (`subagent_spawn`, `subagent_status`) are retired. A session stored with
  them has its prompt rebuilt at its next run, as for any prompt version change.
- Auto Review keeps checking `subagent_start` and `subagent_message` as launches.

### computerUse and the browser

- A computerUse Subagent drives **its parent task's** browser and display. It does not get a new
  browser of its own. That is why only one runs per task at a time, as in Grok Bot. A second
  start while one is running is refused, with the running one's id.
- The main agent's browser-driving tools leave every main toolset. It keeps a read-only look at
  its screen (the snapshot and screenshot reads). Sign-in hand-off (`browser_ask_user`, Take over,
  Hand back) moves to computerUse, and the task waits on the sign-in as it does today.
- Shared sign-ins across tasks are PR #170's work (`.scratch/cloud-computer-grok/`). This work
  does not depend on it and does not repeat it. Once #170 merges, a computerUse Subagent starts
  signed in like any task.
- Other Subagent types never get a browser. executor and knowledgeWork use web search and fetch,
  connectors, files and commands.

### userComputerUse and the native helper

- New native helper commands, mirroring Grok Bot's `computer_*` tools, on Mac and Windows:
  - list apps;
  - resolve an app;
  - check permissions;
  - read one app's state (its accessibility tree and a screenshot of its window);
  - click, drag, move, scroll, key, type, set a value, do an app action;
  - wait.

  They act on one app in the background without taking the cursor or bringing the app to the
  front where the OS allows it. They are added to the helper contract with their error codes and
  to the conformance run.
- The engine reaches them over the Device line the Mac already opens. The desktop main process
  checks each ask against the user's switches for that Device, as it does for Notes and Messages.
  The engine side stays in `atlas.devices` under its import rules.
- A new switch in Settings turns userComputerUse on for a Device. It is off by default.

### Models

- `config.yaml` gets a model per Subagent type. Each defaults to the main model, except the video
  types, which default to a Gemini video model.
- The Gemini model is listed in `models.yaml` with its API like any model. Its key is in the key
  file. If its API does not take Atlas's Responses-API requests with video input, the API layer
  gets the adapter this needs, behind the same model-API seam.
- A video type is left out of `subagent_start`'s enum, and out of the prompt, whenever its model
  is not usable (no key, or not listed).

### Reporting, waking and limits

- Waking is unchanged. In chat each finished Subagent wakes the parent on its own; elsewhere the
  batch wakes it once. The report is the final message, capped and saved as today.
- `active_children`, `children_per_task` and `delegation_depth` stay in `config.yaml`. The soft
  maximum of four executors is prompt guidance, not a cap.
- Each Subagent's Trace carries its type and model.

### Records and contracts

- The task contract gains `subagent_type` and `description`, and the TypeScript types are
  regenerated. The Task panel shows the title for each Subagent.
- ADRs written with this work:
  - Subagents come in Grok Bot's types, each with its own prompt, tools and model.
  - The main agent coordinates: it delegates past two rounds of tool calls in every surface
    except Compose, and never drives the browser.
  - A computerUse Subagent drives its parent task's browser.
  - Atlas drives apps on the user's computer through the helper.
  - The 2026-10-14 ADR is amended: a Subagent's blocked step that reaches nobody raises its Auto
    Review card for the user, as the code already does.

## Testing Decisions

- A good test drives Atlas from outside, as a user would, and checks what the user or the model
  provider would see. That means the model request (instructions, tools, model), the session's
  events, the cards raised, and requests that reached the fake cloud computer or the fake Device.
  It does not check internal call order or private helpers.
- **The main seam is the engine's WebSocket session test with the fake model**: `rpc` plus
  `FakeOpenAI`, with `Hold` to keep a parent and child running at once, as
  `tests/api/test_ws_subagents.py` does today. Almost every story is tested here:
  - each type's prompt text and tool list, read off the fake model's request for the child;
  - the main agent losing its browser tools;
  - start, resume, waiting, message without restart, check, stop all;
  - drafts coming back and cards being raised;
  - Compose carrying no delegation;
  - video types missing when no model is set up;
  - the per-type model in the request body.
- **The manifest seam:** one table-driven test asserts each type's tool set and that every tool in
  the main catalog is either given to the type or withheld with a reason. A new tool with neither
  fails the test. Prior art: the toolset and tool-exposure tests.
- **The prompt seam:** prompt-builder tests check each type's sections and that the main
  instructions carry the delegation rules in every surface except Compose. Prior art: the
  existing prompt and chat-prompt tests.
- **The native seam:** `desktop/native/conformance/run.py` exercises the new helper commands on
  each OS. The desktop main tests check the Device-line relay and the Settings switch.
- **The cloud computer seam:** a test that a computerUse child's browser requests carry its
  parent task's id. No test checks this for children today.
- `scripts/check` passes, and the real app is driven with the `verify-atlas` skill for one chat
  that delegates to an executor and a computerUse Subagent together.

## Out of Scope

- Routine runs, rounds, wake-ups and Open item checks running as Subagents that report through a
  wake-parent tool, as Grok Bot runs routines. Wanted later, not built here.
- Grok Bot's meeting request agent, and its nightly dream, sortMemories, carryOver and skills
  passes.
- Shared sign-ins, the Vault and the Secure Form (PR #170).
- Grok Bot's `CloudAgent` coding VMs, `SendToAgent` between bots, and the bot's own email inboxes.
- The executor's forked-parent-context switch and Grok Bot's lean executor prompt variant.
- Subagents starting Subagents (depth stays 1).

## Further Notes

- The tracking word for this is "Subagent type" in `GLOSSARY.md`. Grok Bot's "helper" is never
  used, because "Helper" is Atlas's native binary.
- Grok Bot's prompts were written for Cursor's box harness. Where a rule names a Cursor tool or
  behaviour Atlas lacks (CloudAgent, the bot's own inboxes, iMessage), it is left out, not
  invented.
- Grok Bot's own models for executor and knowledgeWork are unknown, which is why they default to
  Atlas's main model.
- On the default cloud computer (`t3.medium`), only two task browsers fit. Driving the parent's
  browser keeps a busy chat from using two slots for one task.
