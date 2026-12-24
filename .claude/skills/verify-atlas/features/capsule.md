# The capsule

The capsule is the small floating panel the Compose key and the Dictate key open over every app: a void bar with the orb, the wave while Atlas listens (plus a `Point` button, `aria-label="Point at screen"`), one line while it works or when something went wrong, and a chalk sheet above it when there is an answer to read, a card to decide, questions to answer, a meeting offer/check-in (`meeting-offer`, `meeting-check-in`), a foreground `screen-control` `Stop` pill, or `done`. It stays non-focusable except in Point and Chat (`point-ask`), where it takes focus so the user can type into the capsule prompt, and is hidden from screen recordings by default.

## Sub-features

- `capsule-show` a view handed to the real capsule window as a press would show it (listening, the bead, working, an answer, a notice, hidden): the window sizes to what its renderer draws, its foot on the work area's foot, centred.
- `capsule-state` the window's bounds, opacity, view and its display's work area, read without changing anything.
- `capsule-picture` the capsule's own page over CDP.

## How to get to it (user POV)

- Hold the Compose key (⌥Space by default on macOS, Alt+Shift+Space on Windows) or the Dictate key (fn) over any app, or choose `Compose`, `Start dictation (fn)` / `Start dictation` (changing to `Stop Compose` / `Finishing Compose…` and `Stop dictation` / `Finishing dictation…` while active), or `Point and Chat…` in the tray, macOS Voice menu, or Dock menu (`Talk to Atlas` is only used in Settings › Voice & keys › Shortcuts and in-window UI).
- In a verify run, `$V say` hands words to Compose over Atlas's window. With `--over-app "<name>"` it captures that exact front app. The key and microphone are not driven. `$V capsule show` hands the capsule window a view. Words go straight to Compose with no Send gate: an ordinary Compose press over another app prints `press: ran as an ordinary Compose press`, and a press on a card requiring first-3 spoken confirmation prints `asked: confirming on the card; the capsule closed` (a second spoken yes acts). `$V capsule press <name>` presses a named button in the capsule's sheet (for example `Close` or `Insert in <App>`) as the user clicks it.

## Driving it with atlas-verify

Preconditions: a run from `$V up` (any fixture; nothing here calls the model), `$V doctor` clean. Unpackaged and started with `--atlas-verify`, as `up` starts it.

- **Show a view.** `$V capsule show answer` prints the window's state once its renderer drew it: `{"bounds":…,"opacity":1,"view":"answer","display":…,"settledMs":…,"footOnWorkArea":true}`. The driver's views: `listening`, `listening-bead`, `working`, `answer`, `notice`, `hidden` (the full renderer also handles `point-ask`, `meeting-offer`, `meeting-check-in`, `screen-control`, and `done`; a click-only card shows `Open in Needs you`). Driven 2026-12-24, run `2026-12-24-17-04-23-35` (Linux container, scripted productivity fixture: `answer` shown and `hidden`).
- **Hide it.** `$V capsule show hidden` prints `"opacity":0` once the exit ran and main parked the window (`settledMs` is how long that took).
- **Read it.** `$V capsule state` prints the same without changing anything. Its `press` is the last bead's timing: `sentAfterPressMs`, `paintedAfterSentMs`, and `fromKey`, true when it counts from the moment the real key went down (the helper's `at_ns`), false when from main's call (every `capsule show listening-bead`); `answer` also carries `{ paintedAfterSentMs }` when marks are enabled.
- **The window while the capsule holds the words.** `$V capsule holds on|off` tells Atlas's window what questions standing in the capsule tell it: with it on, a lit card's `[data-card-say]` and the page's say lines compute `visibility: hidden` and nothing moves.
- **Picture it.** `$V capsule screenshot capsule/<step>` saves the capsule page's own screenshot (transparent background) under `evidence/`. It is the page as its renderer draws it, not the window: content protection keeps the capsule out of the operating system's captures (unless Settings › Voice & keys › `Show capsule in recordings` — switch `aria-label="Show the capsule in recordings"` — is on), never out of CDP's, so the picture shows; a parked capsule is a blank picture because its renderer draws nothing then, whatever the window's opacity.

## To type or to read (V11)

`capsule-to-type`: Tab offers to insert an answer only when the answer is text to put somewhere
(`to_type` not false) and the press captured an insert target (`capture.targets?.insert`). In the
scripted productivity fixture (real engine and built app, no live-model judgment), on Linux:

1. `up --fixture productivity`, `doctor`. In a Linux container run, `.verify/<run>/` lives inside
   the container's volume, so write `front-app` via `infra/verify-linux/verify exec`:
   `$V exec --run <run> sh -c "echo 'Verify Notes' > .verify/<run>/front-app"`, so
   `say --over-app "Verify Notes"` is a press over another app ([press failures](./press-failures.md)).
2. For each case, `fixture press-answers '{"words":"<the press's words>","answer":"<what the model
   writes>"}'`, then `say "<words>" --over-app "Verify Notes"` (sends straight to Compose with no
   Send gate and prints `press: ran as an ordinary Compose press`), then `capsule state`
   (`"view":"answer"`) and `capsule screenshot v11/<case>`.
   - Answer view shows a top bar with `Esc to dismiss`, Copy, and Close (there is no `Hold ⌥ Space
     to ask more` footer). When `insertable` is true, the sheet shows a button labeled
     `Insert in Verify Notes` with a `Tab` keycap (`Insert` + `Tab` if no app name).
   - **Linux stand-in helper caveat:** `ComposeController.finish()` requires an insert target
     (`capture.targets?.insert !== undefined`) for `insertable` to be true, and the stand-in helper
     (`.claude/skills/verify-atlas/key-helper.mjs`) answers `capture` with
     `{"ok":false,"error":"helper_missing"}`. On Linux with the stand-in helper, `insertable` is
     therefore always `false` and no `Insert in Verify Notes` button renders; the sheet still proves
     the stripped answer text for all three cases:
     - A reply, `"[to type]\nThursday works for me."`: `Thursday works for me.` (`to_type` true;
       shows `Insert in Verify Notes` + `Tab` when a real capture supplies an insert target).
     - A lookup, `"[to read]\nThe total is **$4,200**."`: `The total is $4,200.` (`to_type` false;
       never shows the Insert button).
     - No tag, `"Friday is better for me."`: `Friday is better for me.` (`to_type` null; insertable
       when a real capture supplies an insert target).
3. The engine's side: the Compose session's id from the profile's `sessions` (`source =
   'compose'`), `rpc session.resume` for its epoch, then `rpc session.events.since` with
   `last_seen` 0: each `message.complete` carries `to_type` true, false and null. Its `messages`
   rows hold no `[to type]` or `[to read]` line.

Driven 2026-11-18, run `2026-11-18-11-29-51-5941`. A press that acted (`acted`, `to_type` false
whatever it said) is proven by `tests/api/test_ws_compose.py`, not driven.

## Dictate on Linux, by key and a virtual microphone

`capsule-dictate-linux`: Linux has no helper, so Dictate is on its backup Alt+Shift+Space, tapped.
In the Linux container, with `up --real-helper` (the stand-in helper arms the keys, and then no
backup is held):

1. `up --real-helper` with no Deepgram key: the engine hears the take on this computer with
   the default local speech model (`Nemotron multilingual`, ~741.5 MB, streaming via `nemo-speech serve`; historical 2026-12 runs below used `Parakeet` / `PARAKEET_V3` via `nemo-speech transcribe`), downloading it once the app is on the line. A press
   before it is ready shows `Speech is still downloading. Try again soon.` For the Deepgram case,
   set `speech_model: deepgram-nova-3` under `voice:` in the run's `config.yaml` and start the
   engine with the key: `verify` passes none in, so call `docker exec -e DEEPGRAM_API_KEY -e
   ATLAS_VERIFY_SHARED=/verify-shared <container> node .claude/skills/verify-atlas/atlas-verify.mjs
   up --real-helper` with the key exported in your shell only.
2. In the container (`verify exec`, root): `apt-get install pulseaudio pulseaudio-utils espeak-ng
   xdotool xclip zenity`; `pulseaudio --daemonize=yes --exit-idle-time=-1`; a null sink
   `voice_in` and `module-remap-source source_name=virtual_mic master=voice_in.monitor` as the
   default source; `espeak-ng -w sentence.wav "<sentence>"`. Start pulse before the app (or
   `restart app` after): Chromium picks its audio backend at launch.
3. A `zenity --entry` window focused (`xdotool windowfocus`), `xdotool key alt+shift+space`, `paplay
   -d voice_in sentence.wav`, `xdotool key alt+shift+space` again. The capsule reads `Speak, then
   tap again` with the wave moving while the sentence plays, then `Copied. Press Ctrl+V.`;
   `xclip -o -selection clipboard` holds the words, and `xdotool key ctrl+v` pastes them into the
   field. The engine logs `Nemotron multilingual dictation take … N words returned` (`Parakeet …` when `PARAKEET_V3` is selected; `Deepgram …` on Deepgram) and
   the profile's `takes`
   row says `left_on_clipboard`. A tap with nothing played says `Tap Alt Shift Space and speak`.

Driven 2026-12-03, runs `2026-12-03-19-23-01-35` and `2026-12-03-19-30-33-7902` (script
`.verify/linux/dictate-e2e.sh` in that checkout). espeak's "Maria" came back once as "Marie".
Heard locally 2026-12-06, run `2026-12-06-20-32-32-34` (a WAV made on the Mac with `say`, copied
into `.verify/linux/<run>/`, which the container sees as `/verify-shared/<run>/`): the words on the
clipboard 1.2 to 2.1 s after the second tap, and the still-downloading notice
(`evidence/capsule/still-downloading.png`). The first press after the app starts lost its words
there: the container's microphone gave its first samples 1.3 to 2.0 s after the key, and the take
ended with no words 4 s after the press began. Since the start tone sounds with the first samples
and the 4 s count from it, the first press after each of three app restarts kept its words (run
`2026-12-06-21-21-25-35`). In the same run twelve presses in a row kept theirs: before, a press
crossing the desktop's 30 s try at a helper Linux doesn't have was cancelled.

Text that comes late (run `2026-12-07-19-11-49-35`): with the model on disk, the runtime's
`bin/nemo-speech` moved aside behind a shell script that sleeps 6 s before a `transcribe` while
`/tmp/slow-final` exists, touch that file just before the second tap, and play the sentence right
after the first tap (in the loaded container a look for the first words took 2 to 3.6 s, so a
lead-in of silence let the tapped press end before its first words). The clipboard held the whole
sentence 9 to 10 s after the tap; with the desktop's old 4 s wait it held the first look's guess
(`Four people for the first time.`) while the `takes` row kept the whole sentence.

A slow computer, Esc and a hung last part (run `2026-12-07-21-55-33-35`): install the model in the
container (`uv run python -c "...local_models.install(PARAKEET_V3)"`; the productivity fixture runs
no download loop), then put the runtime behind a script that sleeps 1.5 s before each `transcribe`
while `/tmp/slow-all` exists and 35 s more while `/tmp/slow-final` exists. A tapped press with a
second of silence before a 4 s sentence, every look about 2.5 s, still listened 4.8 s after the tap
and left the whole sentence on the clipboard. Holding the last part, the capsule says "Still hearing
you" with the esc keycap at 3 s (`STILL_HEARING_MS = 3_000`; historically 4 s in the 2026-12-07 run), and Esc closed it with nothing copied or saved; past 30 s the engine
gave up (`stalled: no text within 30 s of finishing`) and the capsule kept the first look's guess
with "Some words may be missing", the clipboard untouched. A desktop change needs
`bun run --cwd desktop build` in the container before `restart app`. For the Deepgram key, restart
the engine from inside the container with the key in the driver's environment
(`verify exec bash -c 'cd /repo && ATLAS_VERIFY_SHARED=/verify-shared DEEPGRAM_API_KEY=… node
.claude/skills/verify-atlas/atlas-verify.mjs restart engine'`): a stand-in key's press goes to
Deepgram, which refuses it, and no `models/` folder appears.

Room noise, a long Retry and a key's meetings (run `2026-12-07-22-52-14-35`). Room noise: pink
noise scaled to 0.006 RMS (a quiet room), played into the virtual mic while a tapped press runs. A
real soft word in it ("Oh." at 0.008 RMS) counts as speech, so to drive a phantom the runtime script
answers "Oh." to every run while `/tmp/phantom` says `on`; the press then listened until 12 s after
the tap and ended with "Tap Alt Shift Space and speak". Poll `verify capsule state` for the view
over time. A long Retry: a tapped press of 121 s of speech whose last part is held 35 s is kept
with "Retry dictation"; the script then takes 0.4 s per second of audio it hears (`/tmp/pace`), and
the button is pressed through the app's DevTools port (`playwright-core`'s `connectOverCDP`, the
capsule page's `[aria-label="Retry dictation"]`), since an xdotool click doesn't take. Seven parts
of 15 to 17 s took about 9 s each and the capsule showed the recovered words. A key's meetings:
with a stand-in Deepgram key and no setting, register a recording and upload a stereo WAV as
`meeting.md` says; it was heard locally (`transcript_state` `ready`) while a Dictate press went to
Deepgram and was refused. The engine log keeps only failed takes' lines, so log each run in the
runtime script.

The start tone heard back (run `2026-12-08-00-24-21-35`). With nothing playing into the virtual
mic, the app's own start tone loops into it, so a tapped press with no recording is a tone-only
press: it should end about 5 s after the tap with "Didn't catch that." (the first in a minute says
"Tap Alt Shift Space and speak") and nothing on the clipboard. A word in the first second: a WAV
with 0.3 s of silence and then `say -o please.aiff "Please."`, played from the tap; second tap at
2 s or 12 s, and "Please" (any punctuation) is the clipboard. Under `--fixture productivity` the
engine downloads no model and logs no `dictation take` lines: install the model with
`local_models.install(PARAKEET_V3)` in the container, read outcomes from the `takes` table, and
copy what the engine hands the runtime from `/tmp/atlas-take-*/take.wav` while presses run. X key
repeat turns a held Alt+Shift+Space into several short presses (`xset r off` doesn't stop it), so
a held press isn't driven there.

## Gotchas

- The window opens on the developer's screen like the main window; a view shown stays until hidden or replaced (a notice hides itself after a few seconds).
- At launch a run without the native helper logs `Atlas's keys aren't armed: helper_missing` in `desktop.log` and updates `KeysHealth` for Settings and the tray, but it does not open a notice in the capsule on its own (`KeyWatch` never calls `capsule.show`, and `CapsuleWindow.show()` drops unprompted non-meeting notices while the capsule is hidden).
- The real key and microphone, the capsule's behaviour over other apps (focus, Tab typing into another app), VoiceOver reading it, and a second display stay a person's to check on a Mac and Windows: no verify run there presses the key or opens the microphone. On Linux, Dictate's backup key and a virtual microphone are driven (above).
- Not driven yet: the bead's key-to-paint timing, the lit card's brighten while a press is down (`capsule pressing`), the press token.
- Atlas's window taking focus while a card waits in the capsule can be driven in the Linux container. Main's focus follows the X input focus there: map another X window and `XSetInputFocus` it (Atlas's window loses focus), bring a card into the capsule, then `XSetInputFocus` Atlas's window (its `_NET_WM_NAME` ends `· Atlas`): `browser-window-focus` fires and the capsule hides with the card still pending. Read the focus in main, never with `document.hasFocus()`: Playwright turns on focus emulation in every page it attaches to, so that reads true whatever has focus. `window.atlas.clipboard.writeText(…)` answers false unless main's `isFocused()` is true. Driven 2026-11-13, run `2026-11-13-15-29-41-20`.
- On Linux (including the container), Electron does not support `setIgnoreMouseEvents(true, { forward: true })`, so `capsuleMouseMode()` (`desktop/src/main/capsule.ts`) skips `forward` on Linux and returns `accept` (`setIgnoreMouseEvents(false)`) on pressable views—real X mouse clicks on pressable views are accepted directly rather than passing through (non-pressable views use `ignore`). Because Linux does not forward pointer moves over transparent glass, the macOS/Windows behavior of clicking through the glass while the sheet captures clicks stays a macOS/Windows check (historical run `2026-11-13-15-29-41-20` predated Linux `accept` mode).
- A follow-up over an answer alone uses `say --over-app "<name>"` with that app in front. Without the option, Atlas's window takes the words and an answer alone does not hold the key. A waiting card still holds the key. Follow [Compose privacy](./compose-privacy.md) for the capture cases.
- A click on the sheet's keys (× included) proves nothing over CDP: CDP skips the window's mouse pass-through. On the Mac, post real mouse events (a CGEvent move onto the key, a pause so the forwarded move tells the page the pointer reached the sheet, then down and up) and read the front app with `lsappinfo front`. × closed the answer and the questions sheet that way on 2026-11-17 (runs `2026-11-17-12-20-36-61243`, `2026-11-17-13-13-12-73464`). macOS makes Atlas the active app at that mouse-up; main then gives the front back to the app that was in front within about 600 ms, unless the key opened Atlas's window, System Settings or a link (`desktop/src/main/capsule-front.ts`). So read the front app once that time has passed: Atlas for a moment, then the user's app again (about 60 to 85 ms after mouse-up, run `2026-11-18-11-28-50-12366`).
