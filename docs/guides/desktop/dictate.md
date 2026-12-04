# Voice and keys, and Dictate

The hotkeys, Voice and keys' microphone preferences and Dictate. Moved from `desktop/AGENTS.md`.

Hotkeys default to fn on Mac / Right Ctrl on Windows for Dictate, and ⌥Space / Alt+Shift+Space
for Compose. Settings → Voice and keys changes either key and Hold/Tap on both platforms. Bindings
include physical keyboard positions, modifier-only combinations, left/right modifiers and middle/
side mouse buttons (Windows: middle plus two side buttons). `src/shared/keys.ts` validates saved
bindings and refuses duplicates, overlapping gestures and reserved shortcuts. `main/key-choices.ts`
applies, saves and publishes a change, rolling back failed saves or helper replies. Starting the
picker interrupts prepared/held gestures and releases the mic; helper retirement does the same,
and a replacement helper restores picker suspension before arming. Native-only
bindings require a working helper. The picker pauses both voice actions and native interception;
configured keyboard/mouse triggers are otherwise consumed through their matching release.
Modifiers and fn still reach the OS, including its configured globe-key action.

Voice and keys also holds microphone preferences (`shared/audio-preferences.ts`, `main/audio-settings.ts`):
one Microphone row shows Automatic or the chosen name. Change opens a device picker; Done saves,
and Cancel or Escape discards its draft. Advanced audio starts collapsed and holds the
meeting override, a system fallback switch for the shared microphone order, and Manage backup
order for the full ordered lists. The backup editor also saves with Done. Choosing a primary keeps
existing backups; disconnected names stay saved and failed enumeration means unknown. The
capsule resolves fresh browser devices for each short take; native meetings receive a snapshot of
the order at start and rebuild through it on device changes. Only configured backups are tried;
an empty order uses System default. Duplicate device names are ambiguous and skipped. Short takes
abort on microphone loss, retaining recognized words for recovery, and select a backup on the next
press. Meeting rebuilds can leave gaps and keep capture warnings. Hardware, layouts and Bluetooth
switching still need a physical platform pass. See `.scratch/voice-device-preferences/spec.md`.

Dictate (`.scratch/dictate/spec.md`): `src/main/hotkeys.ts` turns helper key events into gesture
actions (`KeyGesture`, one per key), `src/main/listening.ts` runs one listening press (the mic
from key-down, bounded audio drain before finalization, the voice socket, the caps, Esc) for either key, `src/main/dictate/take.ts` types
what was heard (tested through fakes of every port it drives), `src/main/capsule.ts` is the
window, and the capsule renderer (`src/renderer/app/capsule/`) owns the microphone. It drains queued
worklet audio before flushing PCM and acknowledging close (300 ms fallback; main waits at most
500 ms). The close event carries whether the worklet confirmed draining; its 300 ms timeout
withholds recording retry while preserving recognized words. The renderer fails a take with no first samples in five seconds, a two-second gap
between samples, or an ended microphone track. Silent samples count as audio; close/cancel disarm
health deadlines; shared worklet initialization prevents late setup from replacing a new take's
capture node, and late browser results cannot affect a replacement take. These failures ask
the user to reconnect and start again, preserving recognized Dictate words without incomplete
replay. Cancellation drops audio. Delivery always settles after clipboard errors; if insertion
and copying both fail, Dictate keeps the words in the capsule with Copy/Close/Esc and releases
the take for the next recording. A connection failure, including after key release, drains and
keeps recognized words. Only an acknowledged microphone drain permits Retry; a timeout or mic
failure keeps text without replaying an incomplete prefix. The complete audio buffer is capped at 19,200,000 bytes (ten minutes) in memory only. Retry dictation
opens a fresh voice socket for the same Atlas sign-in and shows the recovered words for review,
never automatic insertion. Audio expires after five minutes or is cleared on success, Close/Esc,
sleep/lock, account-change refusal or a new take (`dictate/recovery.ts`, `take-audio.ts`).
`index.ts`
starts one helper, one capsule and one Esc (`global-key.ts`: the part that armed a key last gets
its presses) for both keys (the capsule's window made once the main window has shown, or by an
earlier press; what main sends waits until its renderer says `ready`); `keys.ts` arms the helper's tap once onboarding finished and sends
each key event to its key's gesture and a click to Compose. Its `KeyWatch` checks the tap again
every 5 s: while it can't hear fn, Dictate is on a backup chord (⌥⇧Space, then ⌃⇧Space, then ⌥⇧D,
pressed as a tap) and goes back to fn by itself once it arms; each reason is logged
(`[keys] …`), told to every window (`window.atlas.keys.health`) and named once a launch on the
capsule. Settings → Voice and keys shows why with the button that fixes it; the words live once in
`src/shared/key-health.ts` (old Atlas FnDoorNotice.tsx). Linux has no helper, so nothing there
is said of the tap's trouble, and its keys and the paste hint are named as Windows names them
(Ctrl, Alt, Win; `pcKeyNames`, `src/shared/keys.ts`); the rail's Search key reads Ctrl K. Its
Dictate hints (the ask box's `Tap Alt Shift Space to dictate`, the capsule's `… and speak`) name
the backup chord main holds there, tapped, never fn's Right Ctrl (`dictateKeysNow`,
`src/shared/key-health.ts`). Settings › Voice and keys' Dictate row, the tray's
`Start dictation (…)` and the window's key notices name that chord too (`dictateKeyWord`): it is
Alt+Shift+Space (`FN_STAND_IN`) unless another app holds that, when the row says
`Another app uses Alt+Shift+Space, so Dictate is on Ctrl+Shift+Space.` When another app holds
every backup chord, `KeyWatch` puts Dictate in the keys another app holds, so Settings and the
top bar say `Another app uses Alt+Shift+Space.` with Choose another key, as they do for Talk to
Atlas's Alt+Space; Linux offers that button as a Mac does. The refusal when Talk to Atlas is
pressed on Dictate's key names Alt+Shift+Space. No key is held there (`keysHold`): only the system's shortcuts hear a key, each press a tap
(`main/key-shortcut.ts`), so both rows say `Tap anywhere to start, and tap again to stop.` with
no Hold or Tap choice, the Keys group reads `Tap one anywhere on this computer`, and every hint
says Tap.
