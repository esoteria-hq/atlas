# An app's tool result reminds Atlas to load its guide

Atlas used a connected app's tools without reading that app's Connector guide. On 2026-11-15, a
real chat with Google connected ran SearchEmailThreads, SearchGoogleMethods and RunGoogleMethod
many times and never loaded `using-google`, and on `evals/skill_picking` the Google and Microsoft
guides loaded 0 of 4 times. Naming the guide in the tool lookup's answer (`usage_guide`,
`usage_guides`) and in a prompt rule was not enough. So Atlas does what Grok Bot does in code
(`runner/reminders/plugin-guide-reminder.ts`, tree 656edf6). After a step's app call works, the
newest tool result carries, for each app whose guide the context hasn't opened, "Before your next
{app} tool call, load the {app} guide with Skill (name "{skill}") and follow it."
(`atlas/harness/guide_reminders.py`). It is a reminder only. Nothing is blocked or refused.

- **Which guide.** It is the one the tool lookup already names for that call
  (`registry.call_guides`, sharing `discovery_tools._guide`'s answer), so GetDynamicTools and the
  reminder can't disagree. That covers the concrete call behind a CallDynamicTool bridge, and it
  names only guides the run can load, and none without `Skill`. A call that names an app
  (RunAppAction's `app`) hears only that app's guide. SearchAppActions naming no app hears none,
  since its result already names the guides of the apps it found. Grok Bot covers two
  connectors. Atlas covers every app whose guide the run can load.
- **Two apps.** A call whose tool reaches two apps' accounts (a mail search with Google and
  Microsoft both connected) gets a line for each, because the lookup links both and the call read
  both.
- **Opened.** A Skill load of the guide's own instructions counts, as Grok Bot counts a Read or
  Skill of the guide itself. A load of only one of its reference files (`file_path`) doesn't
  count, because the guide's rules are in SKILL.md.
- **Worked.** A call worked when its stored result is `ok`. A refused, failed or not-run call
  brings nothing.
- **Once a step, every step.** Each step's calls give at most one line per app, and the line comes
  again on each later step until the guide is loaded. It goes in every run offered `Skill`,
  chat and proactive work alike. Grok Bot's isn't limited to chats either, unlike its silence
  reminders.
- **No stored state.** It is worked out again from the stored history each step, so a retry or a
  restart ends the same. After a compaction the load is no longer in the context, so the
  reminder comes again, as Grok Bot's does. It is written as engine-owned `atlas_news` on the
  newest tool result, like the silence reminders
  (`docs/adr/2026-11-04-a-silent-turn-is-reminded-to-send-as-grok-bot-does.md`), so every later
  call still extends the same prefix.

The note tried on 2026-11-05 (`evals/skill_picking/results/2026-11-05-findings.md`, "A note after
the first lookup") was a different one. It went on the first read of the user's records in a
conversation with no skill loaded, named no guide, and asked for any listed skill that fit. It
moved nothing and was not kept. This reminder follows an app's own tool call and names that app's
guide.

Measured 2026-11-16 (`evals/skill_picking/results/2026-11-16-findings.md`). In the real app the
same Gmail request was reminded after its first mail search and again after two more, then loaded
`using-google` before its next Google call, and the Wake-up for a new Google connection loaded it
on the step after one reminder (run `2026-11-15-20-26-43-92087`). A one-read calendar question
was reminded and answered without the guide. On `evals/skill_picking`, where most app requests
already load the guide from the tool lookup, the reminder added about three guided cases a run of
68 app cases (connector guides 32.5 of 34 against 30), inside the runs' spread overall.
