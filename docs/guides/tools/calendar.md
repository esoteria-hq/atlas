# Calendar and meetings

The calendar tools and their time zones, and reading a meeting's transcript. Moved from `atlas/tools/AGENTS.md`.

- `calendar.py`: every calendar tool takes an IANA `timezone` for the times it is given (a time
  without an offset is read in it, else in the user's timezone, `config.rep_timezone()`), so the
  model never converts a time itself, and shows the times it answers in that zone
  (`"times_in"`). `ListCalendarEvents` (every connected calendar; at Google the user's own
  calendars, every page of their list: the
  primary and those they own or write to, never a coworker's, a room's or a feed they only read,
  and one that fails is named under `"problems"` while the others answer; each event keeps its
  own zone, else its calendar's (Google's `start.timeZone`, `calendarList.timeZone`; Graph's
  `originalStartTimeZone`, a Windows name read through `integrations.windows_zones`), and one
  set in a zone keeping another clock carries its times there too, `"in_its_zone"`; each of
  those zones whose clock changes (summer time) is in `"clock_changes"`: its offset now and the
  dated day it last changed and next will (`time_zones.clock_change_facts`), so the model never
  works out from memory whether a change is past or to come (issue 31 of 2026-11-03); the primary
  calendar's zone a read finds is kept as `config.calendar_timezone()` for the `[Now: …]` line;
  each event's description, secrets hidden and cut to `_DESCRIPTION_CHARS`, and each guest's name
  where the calendar gives one (Google's `displayName`, Graph's `emailAddress.name` unless it is
  the address), with `"untrusted"` on the result when any description is in it, as a mail tool's
  is: a reading tells who someone it only met is from the invitation),
  `FindFreeTime` (the user's and visible guests' busy times taken
  out, within the working hours the user's calendar gives (Outlook's getSchedule
  `workingHours`, on their own clock, shown as `"working_hours"`) unless `working_hours` is
  false; Google gives none, so there the whole window counts and a `"note"` says so: no fixed
  working day is guessed; Outlook's asked of
  getSchedule 20 people and under 62 days at a time, working elsewhere counted as free; a guest
  whose schedule fails for any part of the window is `not_visible`, and one of the user's own
  calendars that can't say is named under `"problems"`, never taken as free) and
  `EditCalendarEvent`
  (create, update, cancel, respond; its card names the zone of every time: the payload's
  `zone`, the user's, and `other_zone`, the zone the time was stated in, else the event's own,
  else the user's calendar's, when that keeps another clock: "Move Welcome to Mon Oct 12, 9:15
  AM EDT (6:15 AM PDT)"; an Outlook event's times are sent in the zone of Graph's
  list that keeps the user's clock (`integrations.outlook_zones`), else UTC;
  cancelling a meeting someone else organized declines it,
  as only its organizer may cancel it: Outlook's `decline`, and at Google, whose event says so
  by `organizer.self`, the guest marked as the user set to declined, the others sent back as
  held, the organizer told). Requested private creation/update with `notify=false` executes
  within checked scope through a hidden durable receipt. Changes that notify other people,
  other protected effects and Needs approval retain the exact calendar card.
  Changes go through `atlas.connections.calendar.change_calendar`, which sends
  an update's changed fields only, so guests' answers are kept. An event moved by its start
  alone keeps its length (its end moves as much, Google and Outlook alike); Google is sent a
  new time with its `date` cleared, so an all-day event moved to a time holds one form, not both.
  A Google patch replaces the guest list whole, so a new list sends each guest kept back as
  Google holds them (answer, optional, comment, guests they bring), and an answer goes through
  the guest Google marks as the calendar's own (`self`), the user invited through a group or
  under another address included.

`ReadMeetingTranscript` reads a permitted recording's retained transcript in character pages from
chat, Compose and proactive work. It names recording/meeting identity and recording digest;
pending/failed extraction remains explicit. Account selection and authenticated scope restrict
reads. Source text grants no permission. `PublishResultCard` is how Atlas writes its card
(`.scratch/card-system/spec.md` decision 6): `title` its heading, `text` what happened,
`your_move` what Atlas suggests the user do next on a result (never a wait; refused beside a
`stuck_reason`, and on any card of a Wake-up or an Open item's check, whose words are also
refused when they ask to connect an app: that is the Connect card), detail in `evidence` (folded under Why), Grow/Save/Answer with its reason (kept,
not shown), an optional `estimate` ({amount, currency, basis, how, source}: Atlas's own guess of
the worth, what it is for, its arithmetic from figures the sources show and where they came from,
kept in `store/card_estimates.py`, never in `card_worth`), `intent` (`result`: nothing of this work
waits on the user; `prepared_action`: an approval card or question it prepared does) and, for
optional opportunities only, a stable key plus short supporting facts. A `stuck_reason` makes the
card stuck with those words and its `stuck_fix` (`connect` with its `connector`, `take_over`,
`try_again` or `apply`; `store/stuck_cards.py`): the run then waits as `blocked`, never completed.
The reason is the card's need line, its first line under the heading: one plain sentence of at
most 140 characters saying what Atlas needs and why, naming the app for `connect`, else refused
(`store/stuck_needs.py`); `ExecutionCard.stuck_need` carries it, or for a card the engine raised
the fix's own line, and the desktop folds the reason and `text` under Details. A `take_over` on a
site of an app the user can connect and hasn't is refused for its `connect`, as are chat's
`RequestTakeOver` (for AskToConnect) and `LeaveLoginCard`: one rule, `tools/connect_first.py`,
reading the work's last page (`reviewed_calls.last_url`) against `atlas/app_sites.py` (live
2026-11-07 a check met GitHub's "Page not found" signed out and asked the user to Take over).
`useful_until` with `useful_until_why` (AskUserQuestion takes them too; `tools/useful_until.py`)
is the card's own moment, on a card of Atlas's own work only: the card ends at the earliest of
it, its item's deadline and the end of the user's working day (`store/card_expiry.py`), so a later
one is cut back there, never refused, and a card written again without one loses it.
The engine refuses, for the model to write again: a `useful_until` already past or on a card that
isn't Atlas's own work, a fix it can't carry out
(`stuck_cards.refusal`: a connector the Connectors page doesn't have or that is switched off,
Take over with no cloud computer, Apply with no pending routine change this work proposed to its
own routine), a stuck reason with no fix, an estimate on work whose approval card reaches an
open deal (its worth is the deal's), `intent: result` while an approval card or question of
the work waits (`execution_cards.waits_on_rep`), text naming a dollar figure no evidence in the
work writes (the estimate's own figure aside), and a heading the heading check
(`card_headings.checked`) refuses. An unchanged dismissed
opportunity stays quiet, and the tool's answer says the card is held and why, so the model never
believes the user was told; materially new evidence may be communicated without claiming earned
value. How each run Atlas started came out for the user, a card shown or held or refused or a quiet
finish, is its Run outcome (`store/run_outcomes.py`), kept as the run ends.
It may link up to eight published files (`prepared_files`) the card's own work prepared: its
occurrence, follow-ups and their helpers (`execution_cards.owned_files`, by file task). Any other
id refuses the whole call. The ids are kept with the communication
(`execution_cards.communication_refs`, replaced by the next one). It links no approval cards: the
engine attaches every review card the card's work prepared itself (`execution_cards.reviews`, by
the task each card is bound to in `action_reviews`), so the model can neither forget a draft nor
name another conversation's.
