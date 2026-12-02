# The user's word on writing first is a setting

Status: accepted (2026-11-09).

When the user tells Atlas, in their chat or on a card, when and how often it may write to them
first ("you check in too much", "stop pinging me so often", "not before 9am"), the model saves it
with `SetWritingFirst` as config.yaml's `writing_first:` line: the `hours` of their day (start and
end on their clock, an end before the start running past midnight) and the most
`notifications_a_day`. A call may name only the start or only the end, keeping the other as
saved, and every call returns what is saved after it, with the default number apart
(`default_notifications_a_day`), so the model can tell the user's number from Atlas's, and plain
lines it repeats: whether the number in force is the default or the user's, that it counts only
Atlas's own work's cards, and that no hours means any hour (`about_the_number`,
`about_the_hours`). Live, the model otherwise left out whose number it was and once said
routines count. The engine holds it in code, not by the model's judgment:

- Outside the hours no Device claims a notice Atlas raised without the user in the turn, urgent
  or not, and it rings once they open (`store/notifications.claim`, the notice's `writes_first`);
  the card itself waits on Needs you. That is every notice but those for work the user asked for
  (`execution_cards.origin` `user_request` of the run that needs them: their chat or Compose
  request, their follow-up on a card, a card Atlas brought among them): a card from Atlas's own work (a Wake-up, its own follow-up), a routine's run (the morning
  brief's stuck card at 06:00 among them), an Open item check carrying on the user's own task, and
  a card Atlas posts by itself in a chat (a mailbox renewal quote).
- Until the user's time zone is saved, nothing is held: the engine's clock (UTC on the server) is
  someone else's day, and the Rounds wait for the zone the same way.
- `notifications_a_day` replaces `proactivity.daily_notifications` in `may_ring`. It counts what
  it always counted: the cards from work Atlas started itself (`unasked`), each once a day from
  midnight on the user's clock (the engine's until their time zone is saved), whether it rang or
  still waits to; one with a stated urgent reason counts and rings past the number; past it a card
  arrives quietly. 0 lets only urgent cards of Atlas's own work ring; a routine's card, or a
  check's carrying on the user's task, still notifies within the hours, so at 0 Atlas says so.
- A hand-edited `writing_first:` that isn't valid (a start equal to its end) counts as not given
  where it is wrong, and is logged: a bad value never holds every notice.

Rounds and Atlas's upkeep run at any hour, as before. A Round brings no card itself, and the
overdue Open item checks each slot starts are upkeep; what they find reaches the user through a
card whose notice the hours already hold. Skipping Rounds outside the hours would leave checks
overdue all night and, with hours ending before the Rounds' day ends ("nothing after 5pm"), no
Round would ever be told it closes the day.

What to raise or skip, and the tone, stay Preferences in MEMORY.md, which the chat, the Decision
model and every proactive run already read.

Grok Bot has two tools for this: `EditProactivityPreferences`, one free-text note replaced whole
("A complaint or an aside counts, such as "you check in too much" or "not at night"",
`~/code/atlas-studies/grokbot/updates-2026-11-09/proactivity.md:112-113`), and `SetProactiveMessaging
{ allowed, surface: all | texts | app }` (same file, line 110). Atlas copies the trigger (an aside
counts, as that note's; call it as soon as they ask, then confirm in one sentence,
`~/code/grok-re/system-prompt/tools-all/TOOLS.md:1356`) but not the shapes. Grok Bot's switch says
"Replies to them, and routines they set up, are not affected" (TOOLS.md:1356): in Atlas a routine still runs at its time and its document still
lands; only the notice of a card it needs the user for waits for their hours, since that is
Atlas writing to them unasked at that hour.

## Considered options

- **A free-text note, as Grok Bot keeps.** A note only the model reads can't stop a notification
  at 7am: the run that makes the card may follow it, but nothing holds the notice, and the
  Decision model's judgment varies run to run. MEMORY.md's Preferences already is that note.
- **An on/off switch with surfaces.** Atlas has no texting surface, and "stop messaging me first"
  is `notifications_a_day: 0` (of Atlas's own work only urgent cards ring, while routines and
  follow-ups the user set up still notify within their hours); turning proactivity off would also stop
  the work the user still wants done. A separate switch would be a third way to say the same.
- **The store.** The user's other settings that change behaviour (`timezone`, `rep_name`,
  `brief_morning_time`, the public research switches) are config.yaml lines the engine writes,
  editing only its own line. Keeping this one there keeps the invariant that behaviour comes from
  config.yaml, needs no migration, and lets a developer read or reset it beside `proactivity:`.
- **Skipping Rounds outside the hours.** Rejected above: it stops upkeep and the day's closing
  Round while holding no notice the notice hold doesn't already hold.

## Consequences

- `proactivity:` stays the developer's defaults; `writing_first:` is the user's and wins where it
  says something. Nothing moves the card expiry's working day (`proactivity.rounds.day_end_hour`).
- A Wake-up, a Round and a routine still run outside the hours: their work is done and waits for
  the user; only the notice does.
- A chat stored before `SetWritingFirst` existed gains it when its prompt is next rebuilt
  (`registry._ROOT_KEEPS`), which a new engine's prompt version does at the chat's next run.
- Amended 2026-11-19 (ESO-251): the setting has its page, Settings' What Atlas brings you, which
  saves through the same code as `SetWritingFirst` (`writing_first.write`). The same tool also
  takes the user's `level` (Quiet, Balanced or Eager), saved as config.yaml's `bringing:`: one
  tool for the user's word on how Atlas writes first. The level tells Atlas's own runs the bar
  the user set and is the default number a day when they gave none (3, 10, 20; Balanced keeps
  `proactivity.daily_notifications`). A general word on how much Atlas brings ("be quieter",
  "bring me less", "be more proactive") sets the level alone, so its default number holds; a
  number is saved only when the user names one or complains about the notifications themselves
  ("stop pinging me so often"). Live, a "be quieter" also saved half the number in force, which
  then read as the user's own and kept Quiet's default from holding, so a call naming both is
  told the level's default doesn't hold and to clear the number unless the user gave it.
