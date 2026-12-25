# A press that fails says why

When a Compose press's model call fails, the capsule says why at once and the press ends
(`docs/adr/2026-10-25-a-model-nobody-can-call-holds-the-work.md`,
amended 2026-11-15). Chat and background work keep holding and retrying.

## Cases

- `press-model-off` the model out of credit (402): the capsule says `Atlas's model is off.` with
  `Open Atlas`; the press's task is `failed`, never waiting on `model`; `model.health` names the
  problem, and for the next minute Home shows an inline banner (`status "Atlas's health"`,
  `data-model-banner`) under the greeting with `Atlas can't reach its AI model.` and the detail
  text, while non-Home sections show `Atlas can't reach its AI model.` in the top bar
  (`data-bar-line`).
- `press-model-busy` 429: `Atlas's model is busy. Try again in a moment.`, one model request.
- `press-too-slow` 504: `Atlas's model took too long. Try again.`, one model request.
- `press-other` 400: `Atlas couldn't finish that.`, one model request.
- `chat-still-holds` words said into a new chat with the model off: its task waits on `model`.

## Drive

In the Linux runner, on scripted providers (real engine and built app, no live-model judgment):

1. `up --fixture productivity`, `doctor`.
2. `exec --run <run> sh -c "echo 'Verify Notes' > .verify/<run>/front-app"`: the stand-in helper
   then names `Verify Notes` as the front app, so `say --over-app "Verify Notes"` is a press over
   another app, its answer in the capsule (`key-helper.mjs`).
3. For each case: `fixture model-fails '{"status":<402|429|504|400>,"words":"<the press's words>"}'`,
   then `say "<the press's words>" --over-app "Verify Notes"` (prints `press: ran as an ordinary
   Compose press`), `capsule state` (`"view":"notice"`) and `capsule screenshot v13/<case>`.
4. `exec sqlite3 -readonly .verify/linux/<run>/home/atlas.db "select status, wait_reason from tasks
   where trigger='compose'"`; `fixture evidence` counts the model requests carrying each press.
5. Within a minute of the model-off press, `reload` and `screenshot`: on Home (the default section
   on `up --fixture productivity`, preserved across `reload`), the inline banner under the greeting
   (`status "Atlas's health"`, `data-model-banner`) shows `Atlas can't reach its AI model.` and the
   detail text because Home suppresses the top bar's model health line. Navigate to a non-Home,
   non-chat section (for example `Needs you`, or `account and settings` › `Settings`, or ⌘K ›
   `Routines`) and `screenshot` to see the top bar's line (`data-bar-line`). Do not stay inside an
   open chat before step 6, or `say` routes into the open chat instead of a new chat.
6. `fixture model-fails '{"status":402,"words":"<words>"}'`, then `say "<words>"` with no
   `--over-app` (`sent: into a new chat; the capsule closed`); the chat's task waits on `model`.

## Gotchas

- `model-fails` matches only a run's model call (one with tools): the said-words classifier and a
  chat's title call carry the words too and would take the scripted failure otherwise.
- A `say` straight after `reload` is not a press over another app: the window may take the words,
  and a press handed to a window that reloads meanwhile left the capsule on `working` for over a
  minute (run `2026-11-15-07-49-28-20`). Use `front-app` and `--over-app` instead.
- `capsule screenshot` sometimes times out while a notice fades; take it again with a fresh press.
- `TopBar` suppresses the model health line on Home (`section === "home"`), and `reload` keeps the
  current section: Home renders the inline `data-model-banner` under the greeting, while the top
  bar's `data-bar-line` only appears after navigating to a non-Home section.
