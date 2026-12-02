# Teaching records the screen as Grok Bot does

Replaces `docs/adr/2026-10-11-teaching-observes-only-explicit-demonstrations.md`.

Teach Atlas used to watch a demonstration through guarded screenshots: every half second it
checked every tab and the native windows for sign-in and payment fields, took one screenshot, and
stopped the demonstration when a protected page showed. That made about two frames a second, and
the draft was written from at most 40 of them, so quick clicks, menus and typed values were lost,
and any demonstration that touched a sign-in ended early.

Now it records the way Grok Bot's teach recording does (its host's `teach-recording` service):
ffmpeg grabs the task's own display while the user holds it, 15 frames a second, H.264, silent, at
most ten minutes, with no screen checks; the task's browser pages are logged with their times.
Stop publishes the video and its session file to the home folder's `teach-sessions/`, and Atlas
learns the task from it in the chat (`.scratch/teach-like-grok-bot/spec.md`). Discard deletes it.

The ten minutes running out does what Stop does, with no press, as Grok Bot's cap timer calls its
own stop-and-save (`SAND_TEACH_MAX_DURATION_MS` plus two seconds): the engine sees the recording
end, publishes it and has Atlas learn from it; a task ending under the recording does the same.
With the chat still working, the recording waits, published (`captured`), and the turn starts as
soon as the chat is free, as Grok Bot's learning message queues behind a turn; there is no Learn
from it key. The learning message is the user's next message in that chat: a task waiting on
them carries on with it and its held cards are cancelled, as with anything they write, and a task
paused on something no message resolves (a recovery, a resource) holds it back. A recording an
engine restart cut off is discarded, as Grok Bot's host discards an unsaved one when it stops.

The recording is deleted on the cloud computer once its learning turn ends, however it ends, and
once it fails: one that came out empty or won't play (it is never published, so the model never
learns from a broken capture), or one whose learning turn couldn't start. The model hears how a
recording ended when it didn't end at Stop: at its limit, cut short when its task ended, or
stopped by itself before the limit (marked partial). A Stop pressed while the recording is wrapping
up at its limit can't cut its save short. Storage at its reserve refuses Teach a task before it
takes the screen. Keystrokes are not logged.

## Considered options

- **Keep the guard and cut the video when a sign-in shows:** a password field shows dots, not the
  password, and a cut ends the very demonstrations that sign in somewhere; the developer chose
  Grok Bot's capture on 2 Nov 2026.
- **Guarded screenshots at a higher rate:** each frame costs a full tab and window audit, which
  is what held the rate at two a second.

## Consequences

- A recording can show a sign-in page, a code typed into a visible field, or anything else on the
  task's screen. The learning skill tells the video model never to write down a password, code or
  key, and the video is deleted once Atlas has learned from it. The chat keeps no copy of it when
  it is handed to the video Subagent, unlike other videos from outside the chat.
- The video goes to the watchVideo Subagent's model (Gemini), as a video the user sends does
  (`docs/adr/2026-10-29-videos-are-watched-by-a-video-subagent.md`).
- Ordinary Take over stays private: nothing records it.
- A recording that ends by itself is learned from with nobody pressing anything; Discard
  recording still deletes it while it waits for a busy chat, and clears one that failed. A restart
  during a recording loses it.
- A demonstration learned from reads as `cancelled` afterwards: its recording is gone.
