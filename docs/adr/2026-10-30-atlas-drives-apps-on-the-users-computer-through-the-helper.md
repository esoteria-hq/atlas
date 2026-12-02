# Atlas drives apps on the user's computer through the Helper

The userComputerUse Subagent works in one app on the user's own computer (Notes, Finder, Keynote,
any app with a Dock icon) the way Grok Bot's does: in the background, without taking the screen or
the cursor, one Helper command per step. The engine asks over the device line the computer already
opens (`docs/adr/2026-10-10-the-server-asks-the-reps-mac-over-a-line-the-mac-opens.md`): each
`mac_app_*` tool is one `apps.*` ask, and the desktop's main process answers it with the Helper's
matching `app-*` command (`desktop/native/contract.md`). The desktop checks each ask against a new
per-Device switch, Apps (`mac_apps`), off by default and switched on with the other apps on the
Connectors page, and refuses it while Apps is off there. A missing Accessibility or Screen
Recording comes back as its own refusal code (`accessibility_denied`, `screen_recording_denied`)
whose words name the permission, so the Subagent can say exactly what the user must turn on.

The type is started only from the user's own chat, and only while a computer with Apps switched on
is on the line: `Task` (first named `subagent_start`) offers it in the chat toolset alone, and the engine refuses it
from any run whose root isn't a chat (a routine, a round, a Wake-up, an Open item's check). The
`mac_app_*` tools are never the main agent's, as Grok Bot withholds its `computer_*` tools from
its main agent; the Subagent gets them even though its parent lacks them, as computerUse gets the
browser. A task's first step goes to the computer the user used last and every later step to the
computer that answered it, since an app's `pid` names it there alone. Clicks, typing, keys, drags,
set values and element actions are checked by Auto Review as they run, and a blocked one raises
its card on its own, as a cloud computer input does; an Allow once never lets another app input
go, since nothing on the user's computer scopes it the way a site scopes a page. App inputs are
under the floor too (`floor.app_input_clear`): a key that deletes for good (Finder's Delete
Immediately or Empty Trash, Windows's Shift+ForwardDelete), and a click, action or value change on an element
the app's latest state names with a send, pay, delete or access word, keep their card with no
review, whatever the level, a rule or the reviewer says. A click, action or value change whose target
is unknown or unnamed also keeps its card, as does a coordinate-only drag whose effect isn't
established. Atlas's own window is never one of the apps: the desktop leaves its
own pid out of the list and refuses any ask naming it, so nothing driving apps can press
Atlas's own cards. A screenshot is looked at in a side call, so only the answer enters the
conversation. The type's prompt carries Grok Bot's confirmation policy: it stops right before
deleting data, changing accounts, permissions or settings, saving passwords or cards, installing
software, messaging people, subscribing or paying, and reports `Status: blocked` so Atlas asks the
user.

## Considered options

- **Commands or AppleScript per app.** Rejected: each app needs its own script, most apps have no
  scripting dictionary, and Automation prompts per app. The accessibility tree reaches every app
  through one permission the user has already granted for Dictate and Compose.
- **Screenshots and coordinates alone, as on the cloud computer.** Rejected as the default: posting
  events at a point moves nothing visible but is unconfirmed, while pressing an element through
  Accessibility is confirmed. Points remain the fallback aim.
- **Offering the tools to the main agent in chat.** Rejected: Grok Bot keeps the user's computer
  with one Subagent, which works one app at a time and stops at the confirmation policy; the main
  agent stays free to talk to the user.
- **A new line from the desktop for Apps.** Rejected: the device line already carries asks, their
  switches and their refusals, and a second line would need its own sign-in and its own redial.

## Consequences

Windows is wired the same way, but its Helper answers `unknown_command` until
`.scratch/grokbot-subagents/issues/13-windows-helper-drives-apps.md` builds the commands, and the
Apps switch shows on a Mac only until then. The Helper's 5 s request timeout caps every step,
which is why a wait is three seconds at most. A routine that needs an app on the user's computer
reports it as blocked rather than driving the computer while the user is away.
