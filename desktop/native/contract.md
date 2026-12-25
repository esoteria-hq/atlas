# atlas-helper contract

One small native binary per OS — `mac/` (Swift), `windows/` (C#) and `linux/` (C++17) — implementing the
same commands. The Electron main process (`src/main/helper/`) spawns it and talks
line-delimited JSON over stdin/stdout, in UTF-8 both ways: one request object per line in, one reply object
per line out, in order. Closing stdin ends the helper.

Every reply is either `{"ok": true, ...}` or `{"ok": false, "error": "<code>"}`. Each
failure has its own code so the UI can tell the user exactly what to fix.

Key events are lines with an `event` field and no `ok`. They can arrive between replies, never
inside one.

## Commands

| `cmd`           | Mac      | Windows  | Request                                                                                                                                                     | Reply (`ok: true`)                                                                                                                 | Errors                                                                                                                                      |
| --------------- | -------- | -------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------- |
| `ping`          | **done** | **done** | —                                                                                                                                                           | `platform`: `"macos"` \| `"windows"` \| `"linux"`                                                                                  | —                                                                                                                                           |
| `audio-inputs`  | **done** | **done** | —                                                                                                                                                           | `devices`: input id, name, isDefault                                                                                               | `audio_devices_unavailable`                                                                                                                 |
| `keys-suspend`  | **done** | **done** | `on`: boolean                                                                                                                                               | —                                                                                                                                  | `bad_request`                                                                                                                               |
| `keys`          | **done** | **done** | `compose`?: the Compose chord; `dictate`?: the Dictate key (below)                                                                                          | — (then key events stream)                                                                                                         | `bad_request`, `accessibility_denied`, `input_monitoring_denied`, `tap_refused`                                                             |
| `insert-text`   | **done** | **done** | `text`: non-empty string; `target`?: Mac capture identity                                                                                                   | — (the text is in the focused field)                                                                                               | `bad_request`, `accessibility_denied`, `no_focused_field`, `not_insertable`, `not_confirmed`, `target_changed`, `elevated_window` (Windows) |
| `paste`         | **done** | **done** | `target`?: Mac capture identity                                                                                                                             | — (⌘V / Ctrl+V was sent to the front app)                                                                                          | `bad_request`, `target_changed` (Mac), `accessibility_denied`, `elevated_window` (Windows)                                                  |
| `frontmost`     | **done** | **done** | —                                                                                                                                                           | `app`: name, `pid`, `bundle_id` (Mac, when known), `window_bounds` (below)                                                         | `no_frontmost_app`                                                                                                                          |
| `clock`         | **done** | **done** | —                                                                                                                                                           | `now_ns`: the helper's monotonic clock, the one key events' `at_ns` read                                                           | —                                                                                                                                           |
| `announce`      | **done** | —        | `text`: non-empty words; `priority`?: `"low"` \| `"medium"` \| `"high"` (the default)                                                                       | — (an accessibility announcement was posted, below)                                                                                | `bad_request`                                                                                                                               |
| `secure-input`  | **done** | **done** | —                                                                                                                                                           | `enabled`: a password field owns the keyboard; on Mac, `screen_recording`: the current preflight permission observation            | —                                                                                                                                           |
| `screen-reader` | —        | **done** | —                                                                                                                                                           | `on`: a screen reader runs (below)                                                                                                 | —                                                                                                                                           |
| `permissions`   | **done** | **done** | `request`?: `"accessibility"` \| `"input_monitoring"` \| `"screen_recording"` \| `"meeting_audio"` shows that prompt first; `automation`?: bundle ids (Mac) | `accessibility`, `input_monitoring`, `screen_recording`: booleans; on a Mac also `meeting_audio`, `contacts`, `automation` (below) | `bad_request`                                                                                                                               |
| `capture`       | **done** | **done** | `blocked`?: where no picture is taken (below); `expected_app`?: Mac press-time app                                                                          | What's in front (below)                                                                                                            | `bad_request`, `no_frontmost_app`, `target_changed` (Mac)                                                                                   |
| `window-text`   | **done** | **done** | `blocked`?: as `capture`'s; `pid`?: read this app instead of the front one                                                                                  | The window's text (below)                                                                                                          | `bad_request`, `no_frontmost_app`, `app_not_running`, the refusals below                                                                    |
| `watch-focus`   | **done** | **done** | `on`: boolean                                                                                                                                               | — (then focus events stream, below)                                                                                                | `bad_request`, `accessibility_denied`                                                                                                       |
| `activate`      | **done** | —        | `pid`: a running app                                                                                                                                        | `activated`: whether macOS took the request to make that app the active one                                                        | `bad_request`, `app_not_running`                                                                                                            |

### The Mac's Contacts

Atlas's `mac_contacts` connector reads the Mac's own Contacts through these commands (Mac only;
Windows answers `unknown_command`). Nothing is written. macOS's prompt
shows only for `contacts-access` with `request`; every other command answers `contacts_denied`
until the user allows Atlas.

| `cmd`              | Mac      | Windows | Request                                               | Reply (`ok: true`)                                                                                      | Errors                           |
| ------------------ | -------- | ------- | ----------------------------------------------------- | ------------------------------------------------------------------------------------------------------- | -------------------------------- |
| `contacts-access`  | **done** | —       | `request`?: boolean, show macOS's prompt first (once) | `access`: `"granted"` \| `"denied"` \| `"restricted"` \| `"not_asked"`                                  | `bad_request`                    |
| `contacts-find`    | **done** | —       | `query`: name, number or email; `limit`?: 1–100 (10)  | `contacts`: each `{name, organization?, phones: [{number, label?}], emails}`; `total`: how many matched | `bad_request`, `contacts_denied` |
| `contacts-resolve` | **done** | —       | `handles`: numbers and emails (at most 200 read)      | `names`: each handle Contacts knows, to its person's name                                               | `bad_request`, `contacts_denied` |

### Driving one app in the background

Atlas's userComputerUse Subagent works in one app on the user's computer through these commands,
which back its `computer_*` tools (`docs/specs/2026-11-01-subagents.md`). They act
without bringing the app to the front or moving the real cursor, where the OS allows (below).
Permissions are the `permissions` command's `accessibility` and `screen_recording`.

Every command but `app-list`, `app-resolve` and `app-wait` takes `pid` (the app, from those two)
and `window`? (a window `id` from `app-state`; absent means the app's focused standard window,
else its first standard one). Points `x`, `y` are pixels on a 1280×800 **canvas**: the window is
drawn at its top-left, scaled by `scale` (canvas pixels per point) to the largest size that fits,
so canvas (x, y) is global point (`window.x` + x / `scale`, `window.y` + y / `scale`). An aim is
`element` with its `snapshot` (from the app's latest `app-state`), or `x`, `y`; never both.
A PID command carrying `expected_bundle_id` checks the running app against that identity before
reading or acting. A mismatch returns `app_changed`. App descriptions include
`checks_bundle_id: true` when the helper supports this check.
Actions answer `via`: `ax` (an Accessibility action or attribute), `ax_press`, `ax_focus`,
`ax_menu` (a click done by pressing, focusing or opening the element's menu), or `events`
(events posted to the app's process: sent, not confirmed).

| `cmd`            | Mac      | Windows  | Request                                                                                         | Reply (`ok: true`)                                                                                                 | Errors                                                                                                                                                                                                                                                                                                                                                           |
| ---------------- | -------- | -------- | ----------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `app-list`       | **done** | **done** | —                                                                                               | `apps`: each `{name, pid, bundle_id?, active, hidden}`, Dock apps only                                             | —                                                                                                                                                                                                                                                                                                                                                                |
| `app-resolve`    | **done** | **done** | `name` or `bundle_id` (exactly one, ignoring case); `launch`?: boolean                          | `app`: as `app-list`; `launched`: whether this opened it                                                           | `bad_request`, `app_not_found`, `app_not_running` (installed, `launch` not set), `launch_failed`, `automation_failed` (Windows)                                                                                                                                                                                                                                  |
| `app-state`      | **done** | **done** | `pid`, `window`?; `menus`?: boolean, the menu bar's items too                                   | `app`, `window`, `scale`, `windows` (every one on screen), `snapshot`, `elements`, `focused`?, `truncated` (below) | `bad_request`, `app_not_running`, `accessibility_denied`, `no_window`, `window_minimized`, `window_on_other_space`, `window_not_found`, `app_changed`, `elevated_window` (Windows), `automation_failed` (Windows), `app_not_responding` (Windows)                                                                                                                |
| `app-screenshot` | **done** | **done** | `pid`, `window`?                                                                                | `image`: `{media_type: "image/jpeg", data}`, 1280×800; `width`, `height`; `window`, `scale`                        | `bad_request`, `app_not_running`, `accessibility_denied`, `no_window`, `window_minimized`, `window_on_other_space`, `window_not_found`, `screen_recording_denied`, `capture_failed`, `app_changed`, `elevated_window` (Windows), `automation_failed` (Windows), `app_not_responding` (Windows)                                                                   |
| `app-focus`      | **done** | **done** | `pid`, `window`?                                                                                | `app`, `window`, `windows` (every one now on screen)                                                               | `bad_request`, `app_not_running`, `accessibility_denied`, `no_window`, `window_not_found`, `app_changed`, `elevated_window` (Windows), `automation_failed` (Windows), `app_not_responding` (Windows)                                                                                                                                                             |
| `app-click`      | **done** | **done** | `pid`, `window`?, an aim; `button`?: `left` \| `right` \| `middle`; `clicks`?: 1–3              | `via`                                                                                                              | `bad_request`, `app_not_running`, `accessibility_denied`, `snapshot_expired`, `element_not_found`, `no_window`, `window_not_found`, `element_offscreen`, `outside_window`, `input_failed`, `press_unconfirmed` (Mac), `not_confirmed`, `secure_field`, `app_changed`, `elevated_window` (Windows), `automation_failed` (Windows), `app_not_responding` (Windows) |
| `app-drag`       | **done** | **done** | `pid`, `window`?, `from` and `to`: `{x, y}`; `button`?                                          | `via`: `ax` (Windows EDIT selection) or `events`                                                                   | `bad_request`, `app_not_running`, `accessibility_denied`, `no_window`, `window_not_found`, `outside_window`, `input_failed`, `not_confirmed`, `secure_field`, `app_changed`, `elevated_window` (Windows), `automation_failed` (Windows), `app_not_responding` (Windows)                                                                                          |
| `app-move`       | **done** | **done** | `pid`, `window`?, an aim                                                                        | `via`: `events`                                                                                                    | `bad_request`, `app_not_running`, `accessibility_denied`, `no_window`, `window_not_found`, `snapshot_expired`, `element_not_found`, `element_offscreen`, `outside_window`, `app_changed`, `elevated_window` (Windows), `automation_failed` (Windows), `app_not_responding` (Windows)                                                                             |
| `app-scroll`     | **done** | **done** | `pid`, `window`?, an aim; `direction`: `up` \| `down` \| `left` \| `right`; `amount`?: 1–50 (3) | `via`: `ax` or `events`                                                                                            | `bad_request`, `app_not_running`, `accessibility_denied`, `no_window`, `window_not_found`, `snapshot_expired`, `element_not_found`, `element_offscreen`, `outside_window`, `input_failed`, `not_confirmed`, `app_changed`, `elevated_window` (Windows), `automation_failed` (Windows), `app_not_responding` (Windows)                                            |
| `app-key`        | **done** | **done** | `pid`; `key`: a key name, modifiers joined by `+` (below)                                       | `via`: `events`                                                                                                    | `bad_request`, `unknown_key`, `app_not_running`, `accessibility_denied`, `input_failed`, `app_changed`, `modifiers_unsupported` (Windows), `no_window` (Windows), `elevated_window` (Windows), `automation_failed` (Windows), `app_not_responding` (Windows)                                                                                                     |
| `app-type`       | **done** | **done** | `pid`, `text`: 1–20,000 characters; `element`? with `snapshot`                                  | `via`: `ax`                                                                                                        | `bad_request`, `app_not_running`, `accessibility_denied`, `snapshot_expired`, `element_not_found`, `no_focused_field`, `secure_field`, `not_insertable`, `not_confirmed`, `app_changed`, `elevated_window` (Windows), `automation_failed` (Windows), `app_not_responding` (Windows)                                                                              |
| `app-set-value`  | **done** | **done** | `pid`, `element`, `snapshot`; `value`: string or number                                         | `via`: `ax`                                                                                                        | `bad_request`, `app_not_running`, `accessibility_denied`, `snapshot_expired`, `element_not_found`, `secure_field`, `not_settable`, `not_confirmed`, `app_changed`, `elevated_window` (Windows), `automation_failed` (Windows), `app_not_responding` (Windows)                                                                                                    |
| `app-action`     | **done** | **done** | `pid`, `element`, `snapshot`; `action`: one the element lists, such as `AXPress`                | `via`: `ax`                                                                                                        | `bad_request`, `app_not_running`, `accessibility_denied`, `snapshot_expired`, `element_not_found`, `action_unsupported`, `action_failed`, `input_failed`, `not_confirmed`, `app_changed`, `elevated_window` (Windows), `automation_failed` (Windows), `app_not_responding` (Windows)                                                                             |
| `app-wait`       | **done** | **done** | `ms`: 1–3000                                                                                    | — (after the pause)                                                                                                | `bad_request`                                                                                                                                                                                                                                                                                                                                                    |

### Foreground full-desktop screen control

When the user enables **Full-screen control** and approves a per-task foreground lease in chat,
the desktop routes `screen.*` asks to these foreground commands. Unlike `app-*`, they capture and
drive the whole active display (Spotlight, menu bar extras, OS dialogs, cross-app drags, full
keyboard shortcuts). Every pointer/keyboard event Atlas posts is stamped with the synthetic event
tag `0x41544C53` (`"ATLS"`) — via `CGEventField.eventSourceUserData` on macOS and
`SendInput` `dwExtraInfo` on Windows — so `watch-screen-input` distinguishes synthetic Atlas input
from physical user input (`synthetic: true` vs `false`).

After the watch succeeds, `screen.input` lines carry `kind` and `synthetic`. Pointer `move` and
`click` carry global `x` and `y`, and so does a Mac `drag`: the user's movement is measured from
where Atlas last put the pointer. A `key` needs no key text. On Mac, `drag` and `scroll` also
signal takeover, including trackpad scrolling. The Mac helper sends `watch_lost` without
coordinates or a synthetic flag when the tap stops. Older Mac helpers label clicks and moves
alike as `mouse`, so the desktop yields on any physical `mouse` event.

| `cmd`                | Mac     | Windows | Request                                                                                                                                | Reply (`ok: true`)                                                                                          | Errors                                                                                                            |
| -------------------- | ------- | ------- | -------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------- |
| `watch-screen-input` | written | written | `on`: boolean                                                                                                                          | — (then `screen.input` events described below)                                                              | `bad_request`, `accessibility_denied`, `input_monitoring_denied`, `tap_refused`                                   |
| `screen-screenshot`  | —       | —       | `atlas_rects`?: `[{x, y, width, height}]` exclusion rectangles for Atlas's own windows; `atlas_pid`?: integer PID for z-order clipping | `image`: `{media_type: "image/jpeg", data}`, `width`, `height`, `screen_bounds`, `scale`, `excluded_rects`? | `bad_request`, `screen_recording_denied`, `capture_failed`                                                        |
| `screen-click`       | —       | —       | `x`, `y` (global screen coordinates); `button`?: `left` \| `right` \| `middle`; `clicks`?: 1–3                                         | `via`: `events`                                                                                             | `bad_request`, `accessibility_denied`, `input_failed`, `elevated_window` (Windows)                                |
| `screen-drag`        | —       | —       | `from`, `to`: `{x, y}`; `button`?: `left` \| `right` \| `middle`                                                                       | `via`: `events`                                                                                             | `bad_request`, `accessibility_denied`, `input_failed`, `elevated_window` (Windows)                                |
| `screen-move`        | —       | —       | `x`, `y`                                                                                                                               | `via`: `events`                                                                                             | `bad_request`, `accessibility_denied`, `input_failed`                                                             |
| `screen-scroll`      | —       | —       | `x`, `y`; `direction`: `up` \| `down` \| `left` \| `right`; `amount`?: 1–50 (3)                                                        | `via`: `events`                                                                                             | `bad_request`, `accessibility_denied`, `input_failed`                                                             |
| `screen-key`         | —       | —       | `key`: key name with optional modifiers joined by `+`                                                                                  | `via`: `events`                                                                                             | `bad_request`, `unknown_key`, `accessibility_denied`, `secure_input`, `input_failed`, `elevated_window` (Windows) |
| `screen-type`        | —       | —       | `text`: 1–20,000 characters                                                                                                            | `via`: `events`                                                                                             | `bad_request`, `accessibility_denied`, `secure_input`, `input_failed`, `elevated_window` (Windows)                |
| `screen-hit-test`    | —       | —       | `x`, `y`                                                                                                                               | `app`?, `pid`?, `bundle_id`?, `role`?, `subrole`?, `title`?, `description`?, `window_bounds`?               | `bad_request`, `accessibility_denied`                                                                             |

(Implemented in `ScreenCommands.swift`, `ScreenCommands.cs`, and `screen_commands.cpp`; columns stay `—` until foreground conformance cases are added to `conformance/run.py`.)

- `screen-screenshot`: captures the active display (`screen_bounds` in global screen points on macOS,
  physical pixels on Windows), paints opaque exclusion masks over the exposed (unoccluded) portions
  of `atlas_rects` (using `atlas_pid` z-order clipping on macOS so a foreground app in front of Atlas
  is not blacked out) so Atlas's own windows never enter the captured image, and scales the longest
  edge to at most 1400 px (`scale` is image pixels per screen unit).
- `observation_id` (Mac): `screen-screenshot` answers with one, and every later input must name the
  newest. The input is refused with `target_changed`, before it is sent, when what it would reach
  isn't what the picture showed. For `screen-key` and `screen-type` that is the front app and its
  focused window, checked again as text is typed, so some of it may already be there, and before
  the first key which panels show (Spotlight, a menu), as one takes the keys from the front app and
  gives them back as it closes. For pointer input it is the windows under the point, front to back
  down to the first ordinary one, before each click of several. Windows and Linux send none: the
  desktop takes no look unless `frontmost`'s `pid` is the same before and after it, and compares it
  again before a key or text. It doesn't compare what is under the pointer there.
  `conformance/mac_screen_input.py` checks this against stand-ins, on a Mac or on Linux.
- `screen-key` and `screen-type`: refuse with `secure_input` whenever OS secure input / password
  focus is active, and with `elevated_window` on Windows when the foreground window is elevated.
- `screen-hit-test`: queries the system-wide Accessibility / UI Automation element at `(x, y)` so
  the engine's Action Floor can inspect the target control before pointer actions run.

Request fields are checked first (`bad_request`, `unknown_key`), then that `pid` is a running app
(`app_not_running`), then Accessibility (`accessibility_denied`), then the snapshot, element and
window. **written** means in the Windows helper and its conformance but not yet compiled or run on
Windows; it becomes
**done** once CI's Windows conformance passes. Windows answers these shapes with the differences
under "On Windows" below.

- `app-state`: `window` is `{id, title?, subrole?, x, y, width, height}` in global points.
  `elements` is the window's accessibility tree in reading order, a parent before its children,
  at most 400 (and 3000 visited, depth 40, 2 s; `truncated` says it stopped short). Each is
  `{id, parent?, role, subrole?, title?, description?, placeholder?, value?, settable?,
enabled?: boolean, focused?: true, selected?: true, frame?, actions?}`: `id` is what an aim's
  `element` names, `frame` is in canvas pixels (it may fall outside the canvas), `value` is a
  string (at most 200 characters, then `…`) or a number, `settable` means `app-set-value` can
  change it, `actions` are what `app-action` takes. Layout groups with no text and no action of
  their own are left out; their children name the nearest listed ancestor. A password field's
  value is never read. `focused` is the id of the app's focused element, when listed. Each
  `app-state` replaces the app's previous snapshot: its ids then answer `snapshot_expired`.
- `app-screenshot`: the canvas outside the drawn window is black.
- `app-click`: a point is hit-tested for the app's element there. One left click presses that
  element, or the nearest of its three closest ancestors that can be pressed (a button's label is
  its own element). On Mac, an editable field is focused instead and one right click opens its
  menu; other clicks are posted as mouse events. With `front_only` (Mac), a spoken control's, one
  left click presses exactly the enabled, visible element of that front window or answers
  `not_confirmed`. On Mac `press_unconfirmed` means an element was asked to press or open its menu and
  the app failed or was too slow to say it had: it may have, so no mouse click follows. Windows native EDIT fields set their caret or
  word/line selection without focus; right and middle clicks there are refused. Repeated clicks on a Windows
  Button invoke it repeatedly. Other Windows controls retain their posted mouse events. The
  clicked or selected element is where `app-type` writes next.
- Windows native EDIT controls use bounded `EM_REPLACESEL`/`WM_SETTEXT` messages, then read
  back the value. Their point clicks, word/line selection and text drags set and verify the
  selection with `EM_SETSEL` (`via: ax`), keeping the app in the background; unsupported targets
  or unverified offsets refuse with `input_failed` or `not_confirmed`. Password fields remain
  excluded and read-only controls refuse writes. Enabled multiline native EDIT scrolling uses
  bounded `WM_VSCROLL`/`WM_HSCROLL` thumb messages in the units returned by `GetScrollInfo`,
  with position readback; unsupported scroll bars or positions past 65,535 refuse safely. A Button's repeated clicks invoke it repeatedly
  (`ax_press`), using `WM_COMMAND`/`BN_CLICKED` for native Buttons so Invoke cannot focus the app;
  dragging a Button refuses with `input_failed`, since its mouse-down activates
  the app. Native handles are checked against the requested process before messages are sent.
  Every message these send (a write and its readback, a selection, a scroll, each Button press)
  draws on one 3 s per request, counted from when the helper takes the request up (it reads
  requests one at a time), so a request to a busy app answers well inside main's 5 s whatever
  path it takes. Main's 5 s runs from when it sends, so a request queued behind a slow one can
  still answer past it. A message the app doesn't answer in that time is
  `automation_failed` and nothing more is sent: the app may still act on it, as a Button whose
  handler opens a modal dialog answers only once the dialog closes. `not_confirmed` is a readback
  that answered with something else. A UI Automation call (a lookup, a property, a pattern, the
  hit test's walk) and `PrintWindow` take no timeout and wait on an app that stops answering, so
  every request with a `pid` runs on a thread of its own once its fields, `app_not_running`,
  `elevated_window` and `app_changed` are checked: unfinished 0.25 s after its 3 s, it is
  `automation_failed` and the helper takes up the next request. Until that thread returns, every request to the same app (that
  process, not a later one given its pid) is `app_not_responding` at once and nothing is done, so
  an app that never answers again holds one thread. The thread changes nothing in the app after its
  3 s: a pattern call or message that began before then can still land, but no later one, no value
  and no posted input reaches the app. It keeps its snapshot, or the field later `app-type` and
  `app-key` use, only while the helper still waits for it, and then the helper waits for its reply,
  so a request answered `automation_failed` leaves both as they were. `app-state` reads the
  focused element before its walk, and the walk stops 0.5 s before the 3 s run out (`truncated`,
  the window itself still listed), so a large window still answers in time.
- `app-scroll`: `amount` steps, each a tenth of the scroll area's visible size. The scroll area
  at the aim (or holding it) has its scroll bar moved (`ax`), else its page actions run, a page
  per 10 steps (`ax`), else a scroll wheel of 3 lines a step is posted (`events`).
  On macOS a successful foreground `app-state` reports `front_scroll_supported` when
  the helper accepts `app-scroll-front`. The bridge only returns this field to engines
  asking for `check_scroll_support` on a foreground read. Voice scrolling requires it and sends
  that distinct command with `front_only` set for a vertical scroll. It requires an explicit
  `expected_bundle_id`, `window`, `element` and `snapshot` with a step count of 1 or 3.
  The helper checks the focused window and revalidates both the area and its vertical bar.
  It consumes the snapshot before trying one Accessibility value write. There is no page or wheel fallback. A successful
  write still needs a new state read to confirm movement in the requested direction.
- `app-key`: names ignore case, `_` and `-`: `return` (`enter`), `kpenter`, `tab`, `space`,
  `backspace` (`delete`), `forwarddelete`, `escape` (`esc`), `left`, `right`, `up`, `down`,
  `home`, `end`, `pageup`, `pagedown`, `f1`–`f12`, or one character, which is the key that types
  it in the user's layout (a capital adds Shift). Modifiers: `cmd` (`command`, `meta`,
  `super`), `shift`, `alt` (`option`, `opt`), `ctrl` (`control`), `fn`. `cmd+shift+s`, `Return`.
- `app-type`: inserts at the field's selection: the `element` given, else the field the app's
  last click or `AXPress` selected, else the app's focused element (`no_focused_field` when there
  is none: click a field first). It then reads the field back, as `insert-text` does
  (`not_insertable`, `not_confirmed`). `app-set-value` replaces the whole value and reads it back.
- `secure_field`: the element is a password field; neither `app-type` nor `app-set-value` writes
  into one, so the user types it themselves.
- `element_offscreen`: an `element` aim for a pointer action whose centre is outside the window.
  `outside_window`: a canvas point past the drawn window. `no_window`: the app shows no window
  on this Space (none open, all minimized, or on another Space). `window_not_found`: the
  `window` is not one of the app's windows on screen.
- `app-wait`: the requests wait, once those before it are answered, then it answers; key
  events keep flowing, and every request after it waits. On the Mac every app-\* command runs
  off the main thread, which delivers the key tap's events, so a slow app never holds a key. At most 3 s, under main's 5 s request
  timeout; call it again for longer.

On Windows (how it does each: "How Windows does it", below):

- Points, frames and `window`'s `x`, `y`, `width`, `height` are physical pixels, as `capture`'s
  `bounds` are; `scale` is canvas pixels per physical pixel. A window `id` is its window handle.
- An app is a process with a taskbar button. `bundle_id` is its executable's file name
  (`notepad.exe`), which `app-resolve` also takes without `.exe`; `name` is a Store app's Start
  menu name, else the executable's description ("Notepad"; `frontmost` and `capture` name the app
  the same way), and `app-resolve`'s `name` also matches the executable's name. An installed app
  is found by `name` in the Start menu's Apps folder (desktop and Store apps) and by `bundle_id`
  through App Paths and the search path; a Start menu that doesn't answer within the launch's
  10 s is `automation_failed`. `hidden`: no window on this desktop.
- `window`'s `subrole` is `standard`, or `dialog` for an owned window. `no_window` covers a
  window on another virtual desktop as a Space on the Mac.
- `elements`: `role` is the UI Automation control type (`Button`, `Edit`, `Text`, `Window`, …),
  `subrole` is `password` for a password field, `title` is its name, `description` its help
  text, and there is no `placeholder`. `actions` are `Invoke`, `Toggle`, `Select`, `Expand`,
  `Collapse` and `ScrollIntoView`, as the element supports them. The tree is UI Automation's
  control view; Pane, Group and Custom elements are the layout groups left out. The window's
  menu bars are left out unless `menus` is set.
- `via`: `ax` is a UI Automation pattern; `ax_press` is Invoke, else Toggle, else Select. There is
  no `ax_focus` or `ax_menu`: a left click on a field and any right click are posted (`events`),
  as UI Automation's SetFocus brings the window to the front and it has no menu action.
- `app-type` and `app-key` without an element use the element the app's last click, press or
  `app-type` used, else the control its thread keeps focus in. `app-type` writes the field's
  whole value with the text in place of its selection.
- `app-key` sends a key with Ctrl, the Windows key (`cmd`) or Shift (except with a character)
  nowhere: Windows can't hold them for a window in the background, so they answer
  `modifiers_unsupported` rather than the bare key. `fn` adds nothing. It also answers
  `no_window`.
- Every command with `pid` answers `elevated_window` (after `app_not_running`) for an app running
  as administrator, which drops what Atlas sends. `automation_failed`: a UI Automation provider
  threw or timed out, or the app didn't answer within its request's 3 s, where no other
  code says why: it may or may not have done it. `app_not_responding`: an earlier request to the
  app still waits on it, so nothing was done (above). `accessibility_denied` and
  `screen_recording_denied` never happen: Windows asks for neither.

Windows' commands were ported from old Atlas's helper.
There `insert-text` and `paste` also refuse with
`elevated_window` when the front window runs as administrator, which drops whatever Atlas sends
(old Atlas ADR-1419): the text then stays on the clipboard. Windows reports `click` points and
`capture`'s `bounds` in physical pixels; main turns them into Electron's points.

On Linux (how it does each: "How Linux does it", below):

- Implements `ping` (`platform: "linux"`), `permissions`, `frontmost`, `clock`, and all `app-*`
  commands (`app-list`, `app-resolve`, `app-state`, `app-screenshot`, `app-click`, `app-drag`,
  `app-move`, `app-scroll`, `app-key`, `app-type`, `app-set-value`, `app-action`, `app-wait`).
  Voice/capture/focus commands (`keys`, `insert-text`, `paste`, `capture`, `window-text`,
  `watch-focus`, `audio-inputs`, `secure-input`, `announce`, `activate`, `contacts-*`) answer
  `unknown_command`.
- Points, frames and `window`'s `x`, `y`, `width`, `height` are X11 screen pixels (top-left
  origin); `scale` is canvas pixels per X11 pixel. A window `id` is its X11 Window XID.
- `bundle_id` is the app's FreeDesktop `.desktop` entry ID (without `.desktop`) when matched via
  `StartupWMClass`, `WM_CLASS`, or executable basename, else its `WM_CLASS` class/instance name or
  executable basename. App objects set `checks_bundle_id: true`; any PID command carrying
  `expected_bundle_id` verifies the running app's identity and answers `app_changed` on mismatch.
- `app-state` walks the app's AT-SPI2 accessibility tree over D-Bus (bounded at 400 elements, 3,000
  visited, depth 40, 2 s walk cap, 200-character values, layout groups omitted, password fields
  with role `password text` / `subrole: "password"` never read and refused with `secure_field`).
  When the AT-SPI2 bus is reachable and a specific X11 app exposes no AT-SPI2 tree, `app-state`
  falls back gracefully to a single root `Window` element and pointer/key/screenshot commands use
  X11 directly.
- Linux refusal codes:
  - `display_unavailable`: `DISPLAY` is absent (with no `WAYLAND_DISPLAY`) or `XOpenDisplay` fails.
    `ping` still answers `ok: true` and `permissions` reports all booleans `false`.
  - `wayland_unsupported`: `WAYLAND_DISPLAY` is set while `DISPLAY` is absent (pure Wayland session
    without X11/XWayland).
  - `atspi_unavailable`: X11 is reachable, so `permissions` reports `accessibility: false` and
    `screen_recording: true`, and AT-SPI2-dependent commands (`app-state`, `app-type`,
    `app-set-value`, `app-action`) return `atspi_unavailable` until the AT-SPI2 bus is enabled.
- Every PID command runs on a per-`(pid, start_time)` worker thread with a 3 s internal budget and
  0.25 s grace before answering `automation_failed`, refusing follow-up requests to the same stuck
  process immediately with `app_not_responding` while other processes continue answering.

### `keys`: the Compose chord

Legacy `{keycode: int, modifiers: string[]}` bindings remain valid. The keycode is a Mac virtual
keycode or Windows VK. Windows may additionally receive `scan_code` (1–255) and `extended`
(boolean), which match the physical position instead of VK. Modifier names are `control`,
`option`, `shift`, `command`, or their `_left` / `_right` variants; mixing a generic modifier
with its sided variant is invalid. Other shapes are `{kind:"modifiers",modifiers:[...]}` (nonempty)
and `{kind:"mouse",button:2,modifiers:[...]}`. Button 2 is middle, 3/4 the two side buttons;
Mac also exposes 5–7. Left/right click cannot be bound. Invalid shapes return `bad_request`.
Absent Compose means ⌥Space on Mac, Alt+Shift+Space on Windows. Rebinding cancels a changed held
press with `clean:false`.

`keys-suspend` takes `on:boolean` and returns `{ok:true}`. It cancels held gestures and pauses
new interception while the picker listens. Releases paired with previously consumed downs are
still consumed. `audio-inputs` returns `{ok:true,devices:[{id,name,isDefault}]}` without recording,
or `audio_devices_unavailable` on a failed scan. This never updates saved preferences.

### `keys`: the Dictate key

`dictate` is `"fn"` (the default when absent: fn on Mac, Right Ctrl on Windows) or a chord in
Compose's shape, for a keyboard whose fn never reaches the computer (old Atlas ADR-1074). With a
chord, `dictate.*` follow that chord exactly as `compose.*` follow Compose's, and fn starts
nothing. Anything else is `bad_request`. Sending `keys` again re-binds it; a Dictate press in
progress then ends with `clean: false`.

### `frontmost`, `clock`, `announce` and `screen-reader`: a press's first moments

Main asks `frontmost` as a key goes down, before the microphone opens. Its `window_bounds` is the
window `capture` would picture, `{x, y, width, height}` as `capture`'s `bounds` are (global points,
top-left origin; physical pixels on Windows): the desktop opens the capsule on the display holding
it, the one the user works on, not the pointer's. It is absent when the app has no such window, on
a Mac when Accessibility is off or the app doesn't answer within 50 ms.

Key events' `at_ns` and `clock`'s `now_ns` read one monotonic clock in nanoseconds, so main finds
its own clock's offset from a `clock` round trip and starts a press's timing at the key itself.

`announce` posts an accessibility announcement: VoiceOver says the words while focus stays in the
user's app, as the capsule never takes it. The desktop sends `Listening` once a press listens.
Windows answers `unknown_command`, and the desktop never sends it there: Narrator speaks only what
the focused window raises, so a UI Automation notification from the helper, or a live region in the
capsule, goes unheard. The main window's live region says the words while that window has focus;
otherwise, while `screen-reader` (Windows) answers `on: true`, a silent Windows notification says
them, which Narrator reads with another app in front (`main/announcer.ts`). `on` is Windows's
screen reader flag, which NVDA and JAWS set, or a running Narrator, which leaves it off.

### Captured destinations (Mac)

`capture` with `expected_app` rejects a changed front app. A successful capture may include a
non-empty `target`: an opaque identity kept in this helper only until the next capture or helper
restart, never sent to the model. No target is returned for blocked/secure or unidentifiable
fields. Capturing across an app/window/tab/field change returns `target_changed` without context.

`insert-text` and `paste` with `target` validate the captured app process, window, browser URL,
focused field, field contents and selection immediately before writing. Unknown, expired or
changed targets return `target_changed`; malformed targets return `bad_request`. Without a target
the existing Dictate behavior applies. Windows currently supplies no target, so Compose copies.

`capture-selection` (Mac) requires a string `target`, and reads selection only while it still
matches, returning `ok: true` with optional non-empty `selection`, or `target_changed` /
`bad_request`. Browser Copy fallback is skipped while Command/Option/Control/Shift is held;
main can request this selection after release without reading a different destination.

### Writing into one field (Mac)

All three commands require Compose's nonempty `blocked.apps` and `blocked.hosts` lists.
The helper declines unverified destinations, private windows, blocked hosts and apps, known
terminals, secure fields, embedded web fields in other apps and browser fields outside the single
checked web page. Each insertion and undo requires the same window title and document identity
as the press, with at least one present. These commands use Accessibility directly. They take no picture, request no permission, send no keys and leave
the clipboard alone.

- `capture-writing` returns only `app`, `bundle_id`, `has_selection` and an opaque `target`. The helper
  fingerprints the field locally, keeping the range and digest. A new capture, a helper restart or
  fifteen minutes, past the longest press, invalidate the target. `selection_unsupported`: a field it
  can check holds more than one selection or over 8,000 UTF-16 units of one, so nothing may be
  typed over it.
- `check-writing` consumes a `target` and answers `ok` when the field, its contents and its selection
  are as captured, else `target_changed`. It comes just before a paste into an app known to drop a
  checked edit.
- `write-text` consumes a `target` and takes nonempty `text`. A Compose target additionally requires
  its captured selection to match the replaced text exactly. Unknown formatting, selections
  of more than one style, invalid grapheme boundaries and selections over 8,000 UTF-16 units are refused. Inserted text is
  limited to 20,000 UTF-16 units and the full field to 1,000,000. The helper returns a `receipt`
  only after reading the exact new field and collapsed caret in the same destination, reading again
  for up to 0.2 s as Chromium shows an edit late.
- `undo-writing` consumes that `receipt` within 30 seconds. It checks the field, contents, caret
  and, when the words replaced a selection, that they still look as they did when they went in,
  selects just the inserted range, checks again, restores the replaced fragment, and returns
  `restored: true` only after verifying the restored text and caret. Only that fragment is kept
  in memory for undo, discarded on use, expiry or a new writing capture.

`bad_request` means malformed input, `accessibility_denied` means no Accessibility grant,
`not_insertable` means an unsupported edit, `not_applied` that the app took the edit and after
0.2 s the field is exactly as it was, and `target_changed` means the destination could
not be confirmed before acting. `not_confirmed`, a missing reply or an ambiguous reply may
follow a mutation. Never replay the request or try paste on an uncertain outcome.

`conformance/mac_capture_context.py` runs the portable Swift edit and undo checks against
synthetic fields before checking the Mac capture paths.

### `capture`: what's in front

`blocked` is `{"apps"?: [...], "hosts"?: [...]}`, lists of strings. An `apps` entry matches when
the front app's name, lowercased, starts with it (`"1password"` matches "1Password 8") or its
bundle id equals it, ignoring case. A `hosts` entry matches the tab URL's host exactly or as a
dot-suffix (`"1password.com"` matches `my.1password.com`), ignoring the URL host's trailing DNS
root dot. Mac checks every page host its browser-control scan sees before shortening URLs for
the reply. It repeats the privacy check after selection and after photography; a newly blocked,
private or unreadable window drops all collected context. Any other shape is `bad_request`.

The reply is `ok: true` with:

| Field        | Means                                                                                                                                                                        |
| ------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `app`, `pid` | The front app, as `frontmost` gives it.                                                                                                                                      |
| `bundle_id`  | Its bundle id, when known.                                                                                                                                                   |
| `title`      | The window's title, when readable.                                                                                                                                           |
| `url`        | The tab's address, when the app is a supported browser: http or https only, at most 2000 characters.                                                                         |
| `selection`  | The highlighted text, when any; at most 8000 characters.                                                                                                                     |
| `image`      | `{"media_type": "image/jpeg", "data": <base64>}`: the window only, longest edge at most 1400 px.                                                                             |
| `bounds`     | With `image` only: the photographed window's `{x, y, width, height}`, global points, top-left origin (where the desktop rings it).                                           |
| `no_image`   | Instead of `image`, why there is no picture: `secure_input`, `blocked_app`, `private_window`, `unchecked_browser`, `no_window`, `screen_recording_denied`, `capture_failed`. |

Exactly one of `image` and `no_image` is present. Any other field absent means unknown; none is
ever an empty string. On Mac, `private_window`, `unchecked_browser`, `secure_input` and
`blocked_app` return only app identity (`app`, `pid`, `bundle_id` when known), `ok` and `no_image`:
no title, URL, selection, target, bounds or picture. Privacy is checked before selection, targets
or photography. Otherwise the name, title and URL come back even when the picture doesn't, and
so does the selection when readable, including read-only highlights without an insertion
destination. Secure input and `blocked` apps or pages are never read or copied. On Mac,
`selection_target` is an opaque app/window/tab/focused-element identity for reading the highlight
after the shortcut is released. `target` additionally proves writable contents and selection
identity and is the only token that permits guarded insertion. Both are kept on this computer;
changing the captured context invalidates them.
Lazy selection retains the capture's blocked-host policy and checks browser privacy before and
after reading; a refused or changed context invalidates its target and returns no selection.
Mac first refuses secure input or a blocked app, then checks privacy and blocked page URLs.
After those gates: no window to picture (none open, all minimized, or Accessibility is off),
Screen Recording is not granted, or the picture failed.

Compose and Glances share a bounded scan of browser controls that never reads page text.
Both first ask Chromium to expose its controls; an AX read failure makes the scan incomplete,
while a supported absent attribute or leaf with no children does not.
`private_window` means a private label/title, or a supported browser's scan could not finish;
`unchecked_browser` means a browser in `Browsers.uncheckableBrowsers`: Firefox, Firefox Developer
Edition, Firefox Nightly, Orion, Orion RC and Zen, matched by bundle id ignoring case. Keep that list current
as browsers appear. Zen's `app.zen-browser.zen` was verified from its 1.24.2b macOS app's
Info.plist and codesign identifier on 2026-11-14. A finished control
scan does not require an HTTP page URL (a new-tab page may have none). A Glance is unasked reading
and additionally refuses pages it cannot place; Compose is the user's ask and permits ordinary
non-browser windows such as terminals and ChatGPT unless their title says private.
Windows capture does not yet check private windows; V51 carries that work.

The supported browsers are Chrome, Chrome Canary, Chromium, Brave, Edge, Arc, Dia
(`company.thebrowser.dia`), Comet (`ai.perplexity.comet`), Vivaldi, Opera, Safari and Safari
Technology Preview, matched by bundle id. Dia's id was read from an installed copy; Comet's is its
published id, not checked against an installed copy.

### `window-text`: the window's text

What a Glance keeps: the text of the front app's window through Accessibility (UI Automation on
Windows), never a picture.
`pid` reads that app's window instead (the app a `focus.app` event named, or one in the
background, as the conformance fixture is); `app_not_running` when no app has it. The window is
the one `capture` pictures: the focused standard window, else the first, never a minimized one.

The reply is `ok: true` with `app`, `pid` and `bundle_id` (when known) as `frontmost` gives them;
`title` as `capture` gives it; `url`, in a web browser only (below), the page's address; `text`,
the window's text, one line per element in reading order (a parent's before its children's), a
line equal to the one before it dropped, possibly empty; and `truncated`, true when the text was
cut at **30,000 characters** or the walk stopped short (6,000 elements visited, depth 80, or
0.5 s: the helper answers one request at a time, so a Compose press waits behind a read).
An element wholly outside the window, by the frame the app reports, is skipped with its children.
A line is an element's string value, and for static text, headings and links its title too;
a control's name (a button's title, an image's description) is not text.

A password field's value is never read. Each refusal below is `ok: false` with its own `error`
and carries nothing read from the window; they are checked in this order:

| `error`                | Means                                                                                              |
| ---------------------- | -------------------------------------------------------------------------------------------------- |
| `secure_input`         | A password field owns the keyboard (checked again after the read, which is then dropped).          |
| `blocked_app`          | The app is in `blocked.apps`, matched as `capture` matches it.                                     |
| `accessibility_denied` | Accessibility isn't granted (Mac).                                                                 |
| `elevated_window`      | The app runs as administrator, and Windows keeps its window from Atlas (Windows).                  |
| `no_window`            | The app shows no window to read on this Space (none open, or all minimized).                       |
| `blocked_host`         | A page's host in a web browser is in `blocked.hosts`, matched as `capture` matches it.             |
| `unknown_page`         | A web browser's page can't be placed: an address unread, or whether the window is private unknown. |
| `private_window`       | A supported browser says the window is private or incognito (below).                               |

A **web browser** is any app Launch Services lists among the apps that open an https address
(`NSWorkspace.urlsForApplications(toOpen:)`, asked once per app bundle): a general rule, so
Firefox, Zen, Orion or a browser no list names is one too. On Windows it is any app registered to
open https addresses (`RegisteredApplications` or `StartMenuInternet`, for the user and the
machine), or one by a browser's image name (a portable copy). An Electron app (Slack, Notion,
Cursor) claims only its own scheme and reads as any app; the few others that claim https too
(iTerm, ChatGPT) are treated as browsers, leaning to refusing. A browser's window is read only
once its page is placed: its own controls are looked through, breadth-first outside every web area
(0.3 s, 2,000 elements), and each top web area must give an http(s) address (`AXURL`), none on the
blocked list; every control must be seen within those bounds; and the browser must be a supported
one, whose private windows are known. Anything less is `unknown_page`, and nothing is read: a
new-tab or settings page, a page whose tree isn't built yet, Firefox. The reply's `url` is the first
web area's.

A private window is known only where the browser says so, best effort: a control of the browser's
own (outside every web area, so never the page) whose title, description or value is "Incognito"
(Chrome, Arc, Dia, Comet), "InPrivate" (Edge), "Private", "Private Browsing" or "Private Window"
(Brave, Opera, Vivaldi, Safari), or a window title ending in one of them after " - ", " — " or in
brackets. It leans to refusing: a bookmark named "Private" refuses a normal window too. None of
this was seen in a real private window yet (Conformance); a browser that marks its private
windows some other way is read as a normal window (any other browser is never read).

On Windows a page is a UI Automation document (Chromium's `RootWebArea`; in a browser, every
document), its address the document's value; one marked off screen (Firefox keeps a preloaded new
tab's page in the window) is neither placed nor read. The supported browsers are those whose private
windows were seen saying so (Windows 11, 2026-12-03): Edge (avatar button "InPrivate
browsing", title "… - [InPrivate] - Microsoft Edge"), Chrome (avatar button "Incognito", its
frame's name "… - Google Chrome (Incognito)"; Chrome's window title does not say, and an
Incognito window opened from a normal one shares its process and command line) and Firefox
("Private browsing info" button, title "… - Mozilla Firefox Private Browsing"). A control's
name equal to one of the Mac's labels, "InPrivate browsing" or "Private browsing info", or
ending in "(Incognito)", "(InPrivate)" or "(Private)", says private; so does a title holding
"[InPrivate]" or ending as the Mac's do or in "Private Browsing". Brave, Vivaldi, Opera and the
rest are `unknown_page` until their private windows are seen.

## Key events (after `keys`)

| `event`         | Means                                                                                                               |
| --------------- | ------------------------------------------------------------------------------------------------------------------- |
| `dictate.down`  | The Dictate key went down (fn on Mac, Right Ctrl on Windows, or the Dictate chord `keys` named).                    |
| `dictate.taint` | Another key or a modifier joined while it was held: this press is not a Dictate gesture.                            |
| `dictate.up`    | It was released. `clean`: false if the press was tainted or half-seen.                                              |
| `compose.down`  | The Compose chord's key went down with exactly its modifiers held. Auto-repeat adds nothing.                        |
| `compose.taint` | Another key went down, or the modifier set changed, while it was held. Once per press.                              |
| `compose.up`    | The chord's key or one of its modifiers was released, whichever came first. `clean`: false if tainted or half-seen. |
| `click`         | A mouse button went down. `x`, `y`: global screen points, top-left origin (Electron's `screen` space).              |

`dictate.down`, `dictate.up`, `compose.down` and `compose.up` carry `at_ns`, when the key went down
or up on the clock `clock` reads; absent when the event carries no time (a release the helper
ends itself, a rebind or an interrupted tap).

Configured keyboard/mouse trigger downs and their matching ups are consumed. Modifier and fn
flags pass through; unrelated input still reaches the foreground app. Shortcut mouse presses
do not also emit `click`.

## Focus events (after `watch-focus`)

They come only between `watch-focus` with `on: true` and `on: false`, so `keys` alone streams
none; a second `on` changes nothing. Like key events, they are lines with `event` and no `ok`.

| `event`        | Means                                                                                                           |
| -------------- | --------------------------------------------------------------------------------------------------------------- |
| `focus.app`    | Another app came to the front. `app`, `pid`, `bundle_id` (when known), as `frontmost` gives them.               |
| `focus.window` | The front app's focused window changed (another window, a dialog). `pid`; `title` when it has one.              |
| `focus.title`  | The focused window's title changed: another tab, another page, another conversation. `pid`; `title` when known. |

`focus.title` comes only when the title is different from the last one seen for that window.
`click` (after `keys`) is the fourth signal that the user moved on.

## How the Mac does it

- `keys`: an active `CGEventTap` on keyboard, modifier and mouse events. Accessibility and Input
  Monitoring are required. It consumes configured keyboard/mouse triggers, retaining the paired
  release even after a modifier release or rebind. Modifier-only presses start when all required
  modifiers match, end on the first required release and are tainted by other keys. fn still passes
  through, so its emoji action is controlled by the existing globe-key setting.
- `insert-text`: sets the focused element's `AXSelectedText`, then reads `AXValue` back, since
  a Chromium or React field can accept the set and drop it. `no_focused_field` means
  Accessibility found nothing focused (Electron apps often expose nothing); `not_insertable` and
  `not_confirmed` mean paste instead.
- `paste`: posts ⌘V with the key code that types "v" in the user's ASCII-capable layout.
- `frontmost`'s `window_bounds`: `capture`'s window and frame, read on another thread and given up
  after 50 ms, so a hung app never holds a press. Measured on a loaded Mac: 0.76 ms median, 41 ms
  at worst, where `ping` takes 0.07 ms. A process's first Accessibility message to an app takes
  20 to 70 ms there, so the helper sends one itself, off the key path: to the front app before
  answering its first request (waiting 250 ms at most), and to each app as it comes to the front.
  Without it a fresh helper's first `frontmost` came back windowless (8 of 8 at load 24).
- `clock` and `at_ns`: `CLOCK_UPTIME_RAW` in nanoseconds; a tapped `CGEvent`'s timestamp is on that
  clock (measured on macOS 26: an event read 0.16 ms old). Node's `process.hrtime`, under
  `performance.now`, is the same clock (measured: `now_ns` fell between two reads of it each time),
  so the offset main finds holds while it runs.
- `announce`: `NSAccessibility.post` of `announcementRequested` on the app. AppKit is launched
  (`finishLaunching`) as the helper starts: before that no accessibility client can observe the
  process (`kAXErrorCannotComplete`), so nothing hears it. A bare executable stays activation
  policy prohibited, with no Dock icon or menu bar.
- `secure-input`: `IsSecureEventInputEnabled()` and `screen_recording` from
  `CGPreflightScreenCaptureAccess()`, piggybacked on the existing key-down request with no prompt.
  This is a process-local observation and may be cached by macOS. A false capture preflight
  returns `screen_recording_denied`. After a failed screenshot only, a bounded child process
  reads `permissions-now`: an explicit false returns `screen_recording_denied`, and true or
  unavailable remains `capture_failed`. This avoids classifying unrelated capture failures as
  permission loss and adds no child-process wait to key-down or successful captures. Window
  activation checks use the same fresh-process `permissions-now` entry point.
- `permissions` on a Mac also answers `contacts` (`CNContactStore.authorizationStatus`:
  `granted`, `denied`, `restricted`, `not_asked`) and `automation`: one entry for each app the
  request's `automation` (a list of bundle ids) names, keyed by bundle id, each
  `AEDeterminePermissionToAutomateTarget` with `askUserIfNeeded` false (`granted`, `denied`,
  `not_asked`, or `not_running`, since macOS can tell only for a running app); none prompts.
  With none named it is `{}`: macOS can take seconds to answer one, so a read asks only for the
  apps its caller shows (main names System Events and the browsers meeting detection reads, for
  calls in the browser alone). Anything but a list of strings is `bad_request`.
- `permissions`: `meeting_audio` is whether macOS lets Atlas record the Mac's own sound (a
  meeting's other side; `granted`, `denied`, `not_asked`, or `unknown` before macOS 14.2 or
  where TCC's functions are gone). macOS has no public reading or prompt for it (a process tap
  just records silence when refused), so it reads `TCCAccessPreflight` and asks with
  `TCCAccessRequest` on `kTCCServiceAudioCapture`, loaded from TCC.framework at run time. Asking
  (`request: "meeting_audio"`) shows the prompt only when never answered and returns at once,
  without waiting for the answer.
- `permissions`: `screen_recording` is `CGPreflightScreenCaptureAccess()`; asking for it is
  `CGRequestScreenCaptureAccess()`, which shows the prompt once and after that only reads.
- `capture`, the window: through Accessibility, the app's focused window when it is a standard
  window, else its first standard window, never a minimized one (old Atlas ADR-762: by index,
  Chromium apps answer with a 33 pt title strip, and a minimized window keeps its last frame). Its
  window number comes from `CGWindowListCopyWindowInfo`, matching owner and frame.
- `capture`, the picture: `/usr/sbin/screencapture -x -o -r -t png -l<window number>`, then ImageIO
  scales it to a 1400 px longest edge and encodes JPEG. The macOS 13 target rules out the
  in-process APIs: `CGWindowListCreateImage` is obsoleted in the macOS 15 SDK, and
  ScreenCaptureKit's one-shot `SCScreenshotManager` needs macOS 14 (an `SCStream` frame grab on 13
  is much more code). A capture by window id holds that window only, so the capsule floating above
  it is never in the picture, whether or not it hides from recordings (`mac_capture_context.py`
  proves it on an always-on-top window over a fixture). About 150 ms. Screen Recording is attributed to Atlas, which spawned
  the helper.
- `capture`, the URL: the `AXURL` of the first `AXWebArea` under the window, read through
  Accessibility so no Automation prompt appears (old Atlas asked each browser over AppleScript).
  Measured in Arc; the other browsers are checked by hand.
- `capture`, the selection: the focused element's `AXSelectedText`. A Chromium browser doesn't
  answer that for web content (old Atlas ADR-760), so in a supported browser, when it comes back
  empty and secure input is off, a ⌘C round trip: snapshot every pasteboard item and type, post
  ⌘C (layout-aware, as `paste`), wait up to 400 ms for `changeCount` to move, read the string, put
  the whole pasteboard back. An unmoved `changeCount` means nothing was highlighted. After that
  timeout Atlas leaves the pasteboard alone: a later change may be the user's next copy.
- `window-text`: first sets `AXManualAccessibility` on the app (Electron builds its tree only
  then) and, in a Chromium browser, `AXEnhancedUserInterface` (Chromium builds a page's tree only
  then); both stay on, so only the first read of an app waits
  (300 ms, for a Chromium browser). Then one `AXUIElementCopyMultipleAttributeValues` round trip
  per element, walking the window's children depth-first. Measured in Dia: a marketing page's
  8,300 characters in under half a second; the first read after Dia was asked caught less of the
  page than the next. It runs off the main thread, as the app-\* commands do. The tab URL and the
  private-window check read only the browser's own controls, never a page's. Measured after the
  walk's budget was cut to 0.5 s: Dia, Cursor and Obsidian each read in under 0.25 s once exposed
  (Dia's first read, with its 300 ms wait, 0.7 s).
- `watch-focus`: `NSWorkspace.didActivateApplicationNotification` for `focus.app`, and an
  `AXObserver` on the front app for `kAXFocusedWindowChangedNotification` and, on its focused
  window, `kAXTitleChangedNotification`, moved to each new front app and window. It lives on the main thread, so its reads of a
  hung app give up after 250 ms rather than hold a key event.
- `activate`: `NSRunningApplication.activate(options: [])`, which macOS honours from the helper
  in the background (about 70 ms to put TextEdit back in front, measured on macOS 26). Main uses
  it to give the front back after a click on the capsule (`src/main/capsule-front.ts`). The
  conformance suite asks only its refusals: a real activation would take the front from whoever
  runs it.
- app-\*, the window: the app's Accessibility windows (the focused one first) that aren't
  minimized, each matched to its window-server number by owner and frame, as `capture` does.
  Accessibility lists only windows on the current Space, so when none appear, the helper inspects
  minimized AX windows (`window_minimized`) and offscreen titled windows on other Spaces
  (`window_on_other_space`) before answering `no_window`. `app-focus` unhides, unminimizes,
  activates, and reopens the app's main window via `NSWorkspace.openApplication` (switching Spaces
  if needed) until a visible window appears.
- `contacts-*`: `CNContactStore`, by `predicateForContacts(matchingName:)`, and by a number
  (`matching: CNPhoneNumber`) or an email when the query looks like one; a person is their given
  and family name, else their company. Contacts access is attributed to Atlas, which spawned the
  helper; the signed app carries `NSContactsUsageDescription` and the
  `com.apple.security.personal-information.addressbook` entitlement.
- `app-state`: one `AXUIElementCopyMultipleAttributeValues` round trip per element, plus its
  action names and whether its value is settable. It first sets `AXManualAccessibility` on the
  app, which an Electron app needs before it builds its tree.
- `app-screenshot`: `screencapture -l` by window number, as `capture`, so a window behind others
  is pictured whole, without what covers it; drawn into the canvas with Core Graphics, JPEG.
- `app-click`, `app-type`, `app-set-value`, `app-action`, and `app-scroll`'s first two ways:
  Accessibility (`AXUIElementCopyElementAtPosition` for a point, `AXPress`, `AXShowMenu`,
  `AXFocused`, `AXSelectedText`, `AXValue`), which reaches a window behind others without
  activating its app.
- `app-key`: `CGEvent.postToPid` with the event's own state (never the user's held modifiers);
  the app's focused field takes the key while the app stays in the background.
- Posted mouse events (`via: "events"`: `app-drag`, `app-move`, a click Accessibility can't do,
  `app-scroll`'s last way) go to the app's process with the window number stamped on them, so
  the real cursor never moves. AppKit takes a first click on an inactive window as activation only
  and routes no posted scroll wheel to a view (measured on macOS 26), so a Cocoa app in the
  background usually ignores them; screenshot to see whether one took.
- What fronts an app anyway: a Chromium browser (Chrome, Helium, Arc, Brave, Edge) comes to the
  front when it launches or opens its first window and when it gets a ⌘ shortcut such as ⌘L,
  ⌘T or ⌘N, so `app-resolve` with `launch` and `app-key` with `cmd` can bring one forward while
  the user types elsewhere. `app-resolve` opens an app with `activates` off; an app may still
  activate itself.

## How Windows does it

- `keys`: low-level keyboard and mouse hooks (`WH_KEYBOARD_LL`, `WH_MOUSE_LL`) on a thread with its
  own message loop. Dictate is Right Ctrl alone (another key while it is held taints it, as Right
  Ctrl+C is a shortcut), or the chord `dictate` names; Compose is Alt+Shift+Space (Alt+Space opens
  every window's system menu) unless `compose` names another, its `keycode` a Windows virtual key (or physical scan code)
  and its modifiers `control`, `option` (Alt), `shift` and `command` (the Windows key). No
  permission is needed; a hook Windows refuses is `tap_refused`.
- `insert-text`: only into a focused control UI Automation says is editable (`no_focused_field`,
  `not_insertable` otherwise), never a line break or more than 4,000 characters (`not_insertable`:
  paste instead, as Enter sends in chat boxes), never into an administrator's window
  (`elevated_window`), and only into the window and control it checked: when another window took
  the front, or focus moved, while it checked, it writes nothing (`target_changed`). A rich edit
  control in focus (Notepad's included) takes the text as one undoable `EM_REPLACESEL`, answered
  `ok` once Windows has it, even while the app is still slow to take it: it then goes in when the
  app gets to it, as key events do, and any other answer would have the app paste it again.
  Windows refusing the message is `not_confirmed`. Any other field, a classic edit included, gets
  Unicode `SendInput`, which keeps the app's own rules (a numbers-only box takes only digits),
  where fewer events taken than sent is `not_confirmed`. Windows 11 Notepad turns a fast run of
  Unicode key events after a space into one character repeated.
- `paste`: Ctrl+V; `elevated_window` as above.
- `frontmost`: the foreground window's process, a Store app unwrapped from ApplicationFrameHost,
  named by its executable's description ("Google Chrome"); a frame holding no app (a minimized
  Store app's, which can stay in front) is `no_frontmost_app`; `window_bounds` is that window's frame
  as `capture` crops it, absent while it is minimized or hidden.
- `clock` and `at_ns`: `QueryPerformanceCounter` in nanoseconds, the clock Node's `performance.now`
  reads; a key's `at_ns` is read in the low-level hook as the key arrives (the hook's own `time` is
  in milliseconds on another clock).
- `secure-input`: whether UI Automation marks the focused control a password field, as Windows has
  no system-wide secure input; a provider that hangs for 1.5 s answers false.
- `permissions`: Windows asks for none of the three, so all are true.
- `capture`: the foreground window drawn by itself (`PrintWindow` with full content, so the
  capsule above it is never in it), cropped to its frame, JPEG, longest edge 1400 px; the URL of
  Chrome, Edge, Brave, Vivaldi, Opera, Arc, Firefox or Chromium from its address bar through UI
  Automation; the selection through UI Automation, else in a browser a Ctrl+C round trip that puts
  every clipboard format back once the clipboard moved, even when reading it failed.
  `screen_recording_denied` never happens there.
- app-\*, the app and window (`AppWindow.cs`, `Apps.cs`): `EnumWindows` in z-order, a Store app's
  ApplicationFrameHost frame counted as the app's, and one holding no app's window (a minimized
  Store app's frame lets go of it, the app's own window then standing for it) left out; the app's windows are those shown, not
  minimized, not cloaked (another virtual desktop) and not tool windows, framed as `capture` is,
  the frontmost first. An app is running while it has a taskbar button (an unowned, non-tool
  window, minimized or not). `app-resolve` with `launch` opens it with `ShellExecuteEx` and
  `SW_SHOWNOACTIVATE`, then waits for its taskbar window, holding `LockSetForegroundWindow`
  meanwhile: the process it started, else once that exits (a GUI launcher such as `calc.exe`, which
  starts the Store app `CalculatorApp.exe`), an app that started while the launcher ran and that
  its file description names ("Windows Calculator" names Calculator, which started 44-57 ms into
  `calc.exe`'s 200-250 ms on Windows 11); console tools such as `powercfg.exe` ("Power Settings
  Command-Line Tool") never use this fallback, and any other app is not taken, as nothing else ties
  them, so Settings opened beside `powercfg.exe` is not. Finding and opening it share 10 s, since a Store app's first launch after Windows
  starts took up to 5.6 s on an ARM PC; an app still opening then is `automation_failed`, as it may
  yet open. Windows lets a process the front app started take the
  foreground, and whatever that process starts: Atlas starts the helper, so without the lock an app
  it opened from Atlas's window, or on a desktop no person has touched, came to the front.
- `app-state`: UI Automation's control view walked with a cache request, so each element's
  properties come in the same cross-process call; a value is read only once the element is known
  not to be a password field. `focused` is UI Automation's focused element when the app is in
  front, else its thread's focus window (`GetGUIThreadInfo`).
- `app-screenshot`: `PrintWindow` with full content, as `capture`, so a window behind others is
  pictured whole, without what covers it; drawn into the canvas with GDI+, JPEG.
- `app-click`, `app-type`, `app-set-value`, `app-action`, `app-scroll`'s first way: UI Automation
  patterns (Invoke, Toggle, SelectionItem, Value, RangeValue, ExpandCollapse, ScrollItem,
  Scroll's `SetScrollPercent`), which reach a window behind others without activating it. A point
  is hit-tested by walking the window's own tree, as `AutomationElement.FromPoint` answers for
  whatever window is on top there. `app-type` takes a Win32 edit box's selection from `EM_GETSEL`
  and leaves the caret after the text with `EM_SETSEL`; another field's from its text pattern when
  that text is its value, else the end.
- Posted input (`via: "events"`: `app-drag`, `app-move`, a click UI Automation doesn't do,
  `app-scroll`'s wheel, `app-key`): `PostMessage` to the deepest child window under the point (a
  key to the window of the element last used, else the thread's focus window), with the point
  converted to that window's own DPI scaling. It never enters the system's input queue, so the real
  cursor stays put and no window is activated. Win32 controls act on posted clicks and characters
  in the background; an app that checks the live cursor, needs mouse capture or reads the keyboard
  state may ignore them: screenshot to see whether one took. A double click is sent as Windows
  sends one (down, up, double-click, up). A wheel is 120 per step (3 lines by default).
- `window-text`: the app's frontmost standard window (as app-\* finds it) walked through UI
  Automation's control view with a cache request, as `app-state` is. A line is a text's or a
  link's name, or an edit box's, combo box's or (outside a web page) document's value; a document
  with no value gives its visible text through its text pattern. A value is read only once the
  element is known not to be a password field. `secure_input` is `secure-input`'s answer before
  and after the read. Chromium builds a page's tree only once a client asks, about 310 ms after the
  first ask (measured on Chrome, Wikipedia; asking Chromium's render window through MSAA changed
  nothing), so a browser's first read waits up to 0.5 s for a page to appear. Its working set
  grew about 38 MB once it had (measured on that page). Measured on the VM's desktop: a first read
  of Edge, Chrome or Firefox took 0.3 to 0.9 s (1.8 s for Edge just after Windows started), a
  later one 0.2 to 0.35 s; a refusal of a private window after the first, under 0.1 s. An Electron app's first read may come
  back without its page's text for the same reason.
- `watch-focus`: WinEvent hooks out of context on a thread with its own message loop:
  `EVENT_SYSTEM_FOREGROUND` for `focus.app` and `focus.window` (a Store app unwrapped from
  ApplicationFrameHost; a frame that comes to the front holding no app yet, as a Store app's does
  coming back from minimized, is read again every 50 ms while it stays in front, for up to 2 s, and
  its app announced once the frame holds it), and `EVENT_OBJECT_NAMECHANGE` on the foreground window itself for
  `focus.title`, hooked only in the process that owns that window and moved with it.

## How Linux does it

- Built as a self-contained C++17 binary (`desktop/native/linux/`) that links only against glibc /
  libstdc++ and resolves `libX11.so.6`, `libXcomposite.so.1`, `libXtst.so.6`, and `libdbus-1.so.3`
  via `dlopen()` at runtime, using an embedded baseline JPEG encoder so it compiles and runs across
  Linux x64 and arm64 distributions with no `-dev` headers or GTK ABI coupling.
- Window discovery (`app-list`, `app-resolve`, `frontmost`): queries EWMH root properties
  (`_NET_CLIENT_LIST`, `_NET_ACTIVE_WINDOW`, `_NET_WM_PID`, `_NET_WM_NAME`, `WM_CLASS`,
  `_NET_WM_STATE`, `_NET_WM_WINDOW_TYPE`, `_NET_WM_DESKTOP`), with `XQueryTree` / `XGetInputFocus`
  fallback when no EWMH window manager runs (such as bare Xvfb). `app-resolve` with `launch: true`
  resolves `.desktop` entries under `$HOME/.local/share/applications` and
  `$XDG_DATA_DIRS/applications`, launches detached, and waits up to 10 s for the app's window.
- Accessibility (`app-state`, `app-click`, `app-type`, `app-set-value`, `app-action`,
  `app-scroll`): discovers the AT-SPI2 bus via `AT_SPI_BUS_ADDRESS`, X11 root `AT_SPI_BUS`, or
  `org.a11y.Bus.GetAddress` on the session bus; opens a private D-Bus connection per worker so a
  hung app never blocks another PID; maps AT-SPI2 apps by `GetConnectionUnixProcessID`; uses
  `Action.DoAction`, `EditableText.InsertText` / `SetTextContents` (with readback confirmation),
  and `Value.CurrentValue` without activating the target window.
- Off-screen window capture (`app-screenshot`): redirects the window with
  `XCompositeRedirectWindow` + `XCompositeNameWindowPixmap` + `XGetImage` (falling back to
  `XGetImage` on the window), scales onto a 1280×800 RGB canvas at top-left with black letterbox
  padding, and encodes baseline JFIF JPEG.
- Background input synthesis (`app-key`, `app-move`, `app-drag`, fallback `app-click` /
  `app-scroll`): posts `XSendEvent` (`KeyPress`/`KeyRelease`, `ButtonPress`/`ButtonRelease`,
  `MotionNotify`) directly to the target window (or deepest child at the point), keeping focus on
  the foreground app.

## Error codes (all commands)

| Code              | Meaning                                                                            |
| ----------------- | ---------------------------------------------------------------------------------- |
| `bad_request`     | The line was not a JSON object with a string `cmd`, or a field is missing or wrong |
| `unknown_command` | `cmd` is not one this binary implements                                            |

## Conformance

`conformance/run.py <path-to-binary>` runs the same checks against each binary, picking the
cases for the platform `ping` names. CI runs it on macOS, Windows, and Linux (`linux-x64`,
`linux-arm64`) runners (`.github/workflows/helpers.yml`). On Linux, `conformance/linux_app_driving.py`
compiles `conformance/linux-app-fixture.cpp` (a self-contained X11 + AT-SPI2 fixture with a
foreground anchor window and a stallable secondary window) and checks `display_unavailable`,
`wayland_unsupported`, `atspi_unavailable`, all `app-*` commands, password refusal, background
focus preservation, X11-only fallback, `.desktop` launch, and the 3 s stuck-app timeout lifecycle. A command is **done** only when it is in the conformance
suite. `insert-text` with real text and `paste` run only in CI, because both type into whatever
is in front: on Windows `insert-text` types a long line of mixed scripts into a Notepad and a
fixture's slow rich edit and numbers-only box that it brings to the front, and reads each back,
and checks it writes nothing when another window takes the front while it checks the field
(`conformance/windows_insert.py`), and never runs on a Mac; `capture` runs everywhere and checks
the reply's shape, and may send ⌘C to a browser in front (the pasteboard is put back). Real key
presses, clicks, windows and highlights need a person. Check those by hand.

`conformance/press_start.py` (run by `run.py`) asks `clock` twice and checks it moved forward, and
asks `frontmost` then `capture`: when
the capture has a picture of the same app, `window_bounds` must equal its `bounds`. On a Mac,
`conformance/mac_announce.py` (run by `run.py`) starts the helper, registers for its
`AXAnnouncementRequested` notifications as VoiceOver does, and checks `announce`'s words and
priority arrive; VoiceOver is never turned on, so whether it speaks needs a person. Observing
needs Accessibility for the process running it, else the check is skipped, saying so.
`conformance/mac_shortcut_events.py` checks a key's down and up carry their event's `at_ns`, and
`conformance/mac_capture_context.py` pictures a fixture window by id, as `capture` does, while an
always-on-top window covers half of it: the covered half is the fixture's, whether the cover is
protected from recordings or not, while a picture of the screen shows the cover only unprotected
(without Screen Recording, skipped, saying so).

On a Mac, `conformance/mac_app_driving.py` (run by `run.py`) checks the app-\* commands live: it
builds `mac-app-fixture.swift`, an app whose window sits behind every other on every Space and
never activates, then reads its tree, types, presses keys, clicks by element and by point, sets
values, scrolls, pictures it and checks each refusal it can cause, reading the fixture's state back
after each step, and checks the fixture and the front app never changed places. It also launches
and quits Calculator through `app-resolve`. Without Accessibility it checks `accessibility_denied`
and skips the rest; without Screen Recording, `screen_recording_denied` instead of the picture.
Posted mouse events are checked only for being sent. A Chromium browser's behaviour needs a person.

`window-text` is checked there too: it reads the fixture's window by `pid` (its name, title, the
label's and the long text's lines, never the password field's value), refuses it as a `blocked`
app, and cuts a text longer than 30,000 characters at the cap with `truncated`; without
Accessibility it answers `accessibility_denied`. With secure input on (a terminal's Secure
Keyboard Entry), those reads are skipped, saying so. `run.py` checks the reply's shape for
whatever window is in front, its request refusals, and `watch-focus` turning on and off. A web
browser is checked with the fixture again, built into an app bundle that claims http and https
(registered with `lsregister` in `~/Library/Caches`, since Launch Services ignores an app in a
temporary folder, and unregistered after): having no web area, it is refused `unknown_page`. Each
app that opens https addresses and is running then must answer with its page's address or a
refusal; only whether it read shows, never its text. These need a person: a Chromium or Electron
app's page text (measured once in Dia, above), a `blocked_host` refusal (a browser in front),
`unknown_page` in Firefox and on a new-tab page, a private or incognito window in each browser, and
the focus events themselves (switching apps, windows and tabs; `focus.app` and `focus.title` were
seen once while a person used Dia and Cursor).

On Windows, `conformance/windows_app_driving.py` (run by `run.py`) does the same with
`windows-app-fixture/`, a WinForms app it builds with `dotnet build`, whose window opens without
activating at the bottom of the z-order and shows the long text's first visible line in a label, so
scrolling is read from the app itself. Posted keys and clicks land after the reply, so their effects
are read back for up to 2 s. Through `conformance/windows_stuck_app.py`, a second window of the
fixture's, on a thread of its own, stops answering for 4.5 s on cue: an `app-screenshot`, an
`app-state` and an `app-click` on it each answer `automation_failed` by about 3.25 s, the app's
next request answers `app_not_responding` at once while a second copy of the fixture still answers,
and the app answers normally within 2 s of the window, the snapshot taken before the stalled
`app-state` still works, and the stalled click never lands. Stopped for 2.6 s, the window's
`app-state` answers in time, `truncated`, with a snapshot later requests use. It also checks
`modifiers_unsupported`, and through
`conformance/windows_app_launch.py` launches and closes Notepad with `app-resolve`, by the name the Start menu shows (checking that `app-resolve` and `app-list`
name it so) and by its executable. It launches Calculator by `calc.exe`, brings it to the front,
minimizes it and checks `app-list` still names it Calculator and never lists Application Frame
Host, nor does `frontmost` while the empty frame stays in front; then, with Character Map in front,
restores it and brings it forward, and checks `watch-focus` announces Calculator. It launches `calc.exe` with
Character Map opened 0.1 s before (its Calculator, the classic one on Windows Server, or a failure, never Character Map),
`rundll32.exe`, which opens no app, with Character Map opened 1 s after (a failure), and
`powercfg.exe`, which opens none though its description names Settings, with Settings opened 1 s
after (never Settings). These skip
where Calculator isn't installed. Without the .NET SDK on PATH it skips the fixture, saying so.
`elevated_window` needs an administrator's window, so a person checks it.
`conformance/windows_window_text.py` checks `window-text` there as on the Mac: the fixture read
by `pid`, its password never read, refused as a `blocked` app, cut at the cap; registered for
this user as a program that opens https addresses, the fixture is refused `unknown_page`; each
running browser answers with its page's address or a refusal. A private window in each
browser, a real page's text and the focus events need a person.

Reference in old Atlas: the Mac fn tap is `apps/desktop/src/main/fn-tap.ts`
and `packages/capture/native/`; the Windows helper is `packages/capture/native-win/` and its key
mapping is in `docs/WINDOWS-CLIENT.md`.

## Dedicated meeting processes

Main spawns another instance of the same binary with CLI arguments for a long meeting operation,
beside the persistent JSON-lines helper. These modes never accept JSON hotkey requests:

- `record <audioPath> [--microphones <json>]`: stereo AAC, system audio channel 0 and microphone
  channel 1. Mac requires macOS 14.2+ and writes 16 kHz via Core Audio process tap/private
  aggregate, at the highest bit rate up to 96 kbps that the AAC encoder reports it takes, then 64
  and 48 kbps below it if the writer still refuses; stderr names the rate each take settled on and
  why any was refused. Windows writes 48 kHz at 96 kbps through WASAPI/Media Foundation. `ready` is
  emitted only after capture and encoding start. Optional `--microphones` is a JSON array of up to
  16 names/nulls: null resolves the current system default, names must match exactly one active
  input. The order is snapshotted for this meeting; absent/empty means system default. Opening
  failures try the next listed entry.
  Device changes rebuild through that same order; a working backup is not repeatedly reopened just
  because an unavailable/busy preference ranks above it. Mac fails startup if no input can open;
  Windows records the far end with `mic_silent` and retries unavailable inputs. Gaps are possible.
  `stop` on stdin finalizes and exits; Mac SIGTERM is a clean stop too. Windows
  EOF and Mac parent-process exit finalize, so a recorder cannot outlive Atlas. Stdout may emit
  `warning mic_silent`, `warning capture_stalled`, and final
  `audible audible_ms=N total_ms=N sys_ms=N mic_ms=N` (Mac also `elapsed_ms=N stalled_ms=N`).
  Exit 0 means finalized, 1 means encoder failure, 2 means startup/usage failure; diagnostics
  go to stderr. Windows session-ending emits `session-ending` while holding shutdown to save.
- `mic-holder`: microphone owners, bundle ids on Mac or image name on Windows; no owner is an
  empty line. Parent-process resolution finds browser helper owners. This does not record audio.
- `permissions-now [bundleId…]` (Mac): one JSON line, the `permissions` reply with no `request`
  and Automation for the bundle ids named, then exit 0. A process started for the read answers
  as macOS has it now; the running helper keeps the first answer `AXIsProcessTrusted` and
  `CGPreflightScreenCaptureAccess` gave it, so a switch turned on since reads off there until it
  restarts.
- `diarize <audioPath> <modelsDir>` (Mac): reads the finished recording's channel 0 in blocks,
  uses the pinned Nemotron CoreML bundle, emits one JSON line `{turns:[{start,end,speaker}]}`
  with seconds and zero-based speaker ids. Exit 1 on missing model/invalid audio; the desktop
  keeps cloud speaker labels. It refuses audio whose rate is not 16 kHz.
- `browser-url` (Windows): HTTPS address of the foreground browser, or empty; read through UI
  Automation without changing focus. Mac detection uses fixed, named-browser AppleScripts.
- `passkey-create <keyPath>` (Mac): makes this computer's passkey for approving purchases,
  a CryptoKit P-256 key
  in the Secure Enclave whose every use needs Touch ID or the Mac's password
  (`.privateKeyUsage` + `.userPresence`), and writes the enclave's wrapped blob, useless on any
  other Mac, to `keyPath` (0600; its folder 0700). CryptoKit keeps no keychain item, so the
  helper needs no entitlement. One reply line: `{ok:true, public_key, algorithm:"es256"}` (base64
  DER SubjectPublicKeyInfo), the same for the key already at `keyPath` (never replaced while this
  enclave can open it; another Mac's blob gives way to a new key), or `passkey_unavailable` (no
  Secure Enclave), `passkey_failed`.
- `passkey-sign <keyPath> <challengeBase64> <reason>` (Mac): asks for Touch ID (or the password)
  saying "… is trying to <reason>", then signs the challenge's exact bytes: `ok: true` with
  `signature` (base64 X9.62 DER ECDSA over SHA-256), or `no_passkey`, `passkey_cancelled` (the
  user cancelled: nothing is signed), `passkey_unavailable`, `passkey_failed` (a blob this
  enclave can't open, checked before anyone is asked). Its own process, as the prompt waits on
  the user and must not hold up a key event. Windows (Windows Hello, `KeyCredentialManager`,
  rs256) is not built: its helper refuses both as an unknown command, and the desktop says
  purchases can't be approved on that computer yet.

The conformance runner verifies usage refusals without opening the mic; on-device capture and
Windows session/device changes require an interactive platform check.
On a Mac it also makes a passkey in a temporary folder (or accepts `passkey_unavailable` in a
virtual machine), answers the same key at the same place again and `no_passkey` with no key; a
signature needs a person at Touch ID.

`python3 desktop/native/conformance/mac_shortcut_events.py` also compiles the real Mac shortcut
classes and checks emitted events for modifier releases, taints, sides, mouse bindings, rebinds and
repeat without installing a global tap. Windows hooks and actual device changes need Windows.

`python3 desktop/native/conformance/mac_capture_context.py` runs production Capture, selection
and target code with controlled app, clipboard and picture ports. It checks privacy refusals
before collection, ordinary captures, identity races and fresh permission denial after a failed
picture. `mac_browser_controls.py` separately drives the production AX parser and browser scan
with explicit attribute errors, proving that incomplete reads cannot pass as empty controls.

For a real owned window, run `python3 desktop/native/conformance/mac_capture_owned.py <binary>
--evidence <folder>` on a Mac with existing grants. It activates only its disposable AppKit
fixture, proves an Incognito title yields app identity only, saves a real public-window JPEG,
and closes its own process. It requests no permission. This does not prove real browser private
indicators or live Screen Recording revocation; those need separate interactive evidence.

`python3 desktop/native/conformance/mac_selection_copy.py` compiles the real Mac selection-copy
code against a named pasteboard, without keyboard input or the global clipboard: successful
captures restore its contents, and timed-out captures leave later user copies alone.

`dotnet run --project desktop/native/conformance/windows-shortcuts/AtlasShortcutChecks.csproj`
checks the production Windows binding parser, modifier sides and physical scan-code matching on
any .NET 10 host. It does not install hooks or prove Windows input delivery.
