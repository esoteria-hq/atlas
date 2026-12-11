# Devices, the Mac route and dictation

`WS /mac-route`, `WS /device` (a Device's line), `WS /voice/dictate`, and the reading coverage a Device reports. Moved from `atlas/api/AGENTS.md`.

- `WS /mac-route` (`mac_route_ws.py`) is a Mac's traffic line for the Mac route
  (`docs/adr/2026-10-24-a-mac-may-carry-its-cloud-computers-browsing.md`), opened by desktop main
  with the token like the other sockets while routing through that Mac is switched on. The relay
  joins it to the cloud computer's `/tunnel` (`atlas/integrations/cloud_computer_tunnel.py`, the
  cloud computer's key) and passes every binary message both ways unread; a text message closes
  the line with 1003. It never wakes the cloud computer for the route: it attaches when the line
  opens, whenever the cloud computer client is woken for work (`MachineWake.when_woken`) and every
  minute, while the machine answers. One Mac at a time: a newer line closes the older with 4409;
  that Mac dials again as `/mac-route?resume=1`, refused (closed before it opens) while another
  Mac's line is open, so it takes the route back only once no Mac carries it.
  The tunnel and the line end together: the cloud computer's end closing closes the line with 4410
  (the Mac dials again), and the line closing detaches the tunnel, so browsing falls back to the
  Cloud route. Every minute the relay writes its own `ping` frame to each end, which keeps a quiet
  route through Caddy's 300-second idle timeout, and passes their `pong`s on unread (both ends
  ignore a `pong`); an end that sends nothing within 30 seconds of a ping is gone: a silent Mac's
  line closes with 4408, a silent cloud computer's with 4410 (`MacRouteTiming`). A sign-out ends
  the line at the gateway (1008), as it ends every Device's socket. The relay tells the cloud
  computer client each change of route (`SessionUpdates.rerouted`), and `create_app` gives the
  client `mac_away`: the Mac route is switched on for some Device still signed in
  (`Devices.mac_route_on`, kept in `devices.mac_route` while it is away; a Device forgotten, or
  whose device line the gateway ended with 1008 as it signed out, counts no more until its next
  hello) but no Mac's traffic line is open. A browser page step
  then says "The user's Mac isn't connected, so browsing from the cloud." (shown as "Your Mac…"),
  and a challenged step names the route the cloud computer saw it on ("Seen while browsing from
  the cloud." or "…from the user's Mac's connection."), still pointing the model at
  `RequestTakeOver` for Take over.

- `WS /device` (`device_ws.py`) is a Device's line
  (`docs/adr/2026-10-10-the-server-asks-the-reps-mac-over-a-line-the-mac-opens.md`), not
  JSON-RPC, opened by the desktop's main process with the token like the other sockets. Its first
  frame is `hello` (the Device's id, name, platform (`macos`, `windows` or `linux`; a Linux app
  said `windows` before 2026-12-03, and Mac-only work such as coding jobs refuses both), the connectors switched on there and the
  zone its clock is in, which an older Atlas leaves out, and `mac_route`, whether the cloud
  computer's browsing goes through it, false when left out, and `files_open`, with Files on the
  folders left in that macOS lets Atlas open now, None when left out), answered with `ready`, as
  is each `connectors` (the switches or the open folders changed, with `files_open` again), each `mac_route {on}` (the Mac route switched there; not
  told to listeners) and each `timezone` (its clock moved to another zone);
  `active` marks the user using that computer; `coding_job_ended {job}` (a coding job on that Mac
  ended a turn) is handed to `add_device_routes(coding_ended=)` (`mac_coding_jobs.ended_with`,
  which takes it only from the Device the job runs on) and answered `coding_job_heard {job_id}`,
  so the Mac stops telling it
  (`docs/adr/2026-11-07-a-coding-job-on-the-mac-is-approved-once.md`). A zone is kept by its current IANA name
  (`atlas.time_zones`: `Asia/Calcutta` is `Asia/Kolkata`) and becomes the user's time zone only
  when that Device's own zone changed, its first included (`Devices.zoned`,
  `docs/adr/2026-10-12-the-reps-clock-follows-their-computer.md`); a name of no zone is logged
  and left.
  The engine sends `ask {id, method, params}` and the Device answers `answer {id, result}` or
  `refusal {id, code, message}`; the methods and their params and results are `DEVICE_METHODS` in
  `contracts/registry.py` (the generator writes `DeviceMethods` from it, and `DeviceAsk` as one
  member per method, since the engine checks an ask's params against its own method's before it
  sends it, and sends nothing when they don't fit). An answer's result is
  checked against its own ask's method: one that doesn't fit fails that ask alone as a `failed`
  refusal and the line stays open. Any other frame that isn't the line's closes it with 1003.
  Files (`mac_files`, "Files" to the user) is the user's files: anywhere on the Mac for chat
  (`atlas/api/contracts/mac_files.py`, `docs/adr/2026-10-12-files-reach-the-whole-mac-at-the-reps-request.md`:
  `files.search` with Spotlight by words in files and names, `files.list` one folder, `files.read
  {path, fingerprint, offset}` 1 MiB of any file with its fingerprint, a file only in iCloud
  downloaded first (`not_downloaded` after a minute), `files.open` on the screen, `files.change`
  (rename, move, copy, trash, make_folder; `exists` unless `replace`, then the one there to the
  Trash first; never inside a connected Obsidian vault, the home folder, its own folders or a
  drive itself), `files.write {path, upload, offset, data, end, replace}` (a new file a chunk at
  a time, in place with its last chunk under a free name, " 2" before its extension, unless
  `replace`); a path is
  `~/…` or absolute, never where passwords and sign-ins are kept, refused `off_limits` when named),
  and the folders Atlas reads on its own (Desktop, Documents, Downloads and iCloud Drive), each
  switched on or off there (a folder switched, or macOS answering for one, sends `connectors`
  again with `files_open`):
  `files.changed {since, before, cursor, most_bytes, most_pages}` lists files whose contents
  changed in a window (Unix seconds), newest first, a page at a time, each with its path from the
  user's home (`~/…`), size, time, page count when Spotlight knows and SHA-256 fingerprint, only
  documents within the most bytes and pages asked (`ListChangedComputerDocuments` asks 20 MB and 250
  pages); `files.present` (whether each listed file is `here`, `moved` or `gone`) and
  `files.fetch` (up to 1 MiB of a listed file, base64) stay in the contract, and nothing in the
  engine asks them since the LLM wiki's reading retired. `tests/api/fake_mac.py`'s `mac.serving(folders)` answers every ask
  from a `tests/api/fake_mac_files.py` `MacFolders` (its docstring is the fixture's API).
  Where no Mac app answers (a Self-hosted Atlas on Linux or in Docker), `atlas serve`'s
  `engine_files` own work puts the engine's own Device (`ENGINE_DEVICE_ID`, `engine_device.py`) on
  the line, its `Line` the engine itself (`engine_files.py`, `engine_file_reach.py`,
  `engine_file_search.py`): `files.changed` by the files' own times, `files.scope`, `files.read`,
  and `files.search` and `files.list` over a bounded walk, the folders `atlas/devices/local_folders.py`
  names for the platform and config.yaml's `files:` leaves on, for chat too; `files.present`,
  `files.fetch` and the changes are refused. A computer's files have one owner: `Devices` keeps
  Files off for an app whose platform isn't `macos`
  (docs/adr/2026-12-03-the-engine-reads-files-itself-where-no-mac-app-does.md).
  iMessage (`imessage`, contracts in `contracts/imessage.py`): `imessage.search` and
  `imessage.read` with `full` answer each `TextMessage` whole (`guid`, `mentions`, `edited_at`,
  `unsent_at`; a read also `reactions`, `reply_to` and group `event`s); without it, the shape an
  older engine knows, so a new desktop never fails an older engine's strict check.
  `imessage.attachment {message, attachment, offset}` answers 1 MiB of a text's file (both
  Messages' guids) with its `name`, `mime`, `size` and `end`, a HEIC picture as a JPEG.
  `imessage.chats {name, person, limit}` answers conversations (`ImessageChat`, `last` the newest
  row's time) newest first; `imessage.activity {after, before, limit}` each conversation's
  `count` and `sent_by_me` in the window. While `mac_contacts` is on there, a `full` read, search
  or chat list carries `names` (handle to Contacts name). Contacts (`mac_contacts`,
  `contracts/mac_contacts.py`): `contacts.find {query, limit}` answers `MacContact`s, each phone's
  `number` as written and `total`; the engine puts each number in international form itself, in
  the user's region (`atlas/phone_numbers.py`), so `e164`, which older desktops still send, is
  read by none. Mail (`apple_mail`,
  `contracts/apple_mail.py`): `mail.accounts`, `mail.search {query, mailbox, unread_only, days,
  limit}`, `mail.read {id, max_chars}` and `mail.draft {reply_to, to, cc, subject, body, sender}`
  (`saved`: found in Drafts); none marks mail read or sends.
  `imessage.read`'s `Conversation` carries its `service`
  (`ImessageService`: iMessage, SMS or RCS, the Mac saying iMessage for any other Messages names;
  an older Atlas leaves it out); `imessage.stage {card, name, offset, data, end}` writes
  a file an approved text carries a 1 MiB chunk at a time into Atlas's own folder in Messages'
  attachments (`~/Library/Messages/Attachments/Atlas/<card>/<name>`, the name made safe there),
  answering the `path`; `imessage.send {chat_id, to, text, files}` sends the words (none when
  `text` is empty) then each staged path, refusing a path anywhere else, and answers
  `confirmed` false when a file's outgoing row didn't show in chat.db (or one failed after
  something went), which the engine records as unknown.
  Commands (`mac_commands`, `contracts/mac_commands.py`): `commands.run {command, seconds}` runs
  one command with zsh in the Mac's sealed box, at most 120 seconds, answering `output` (its
  start and end with `cut` past 256 KiB), `exit_code` (null when stopped), `timed_out` and `cut`;
  refused `failed` when the box can't be set up, so nothing ran
  (`docs/adr/2026-10-23-atlas-runs-read-only-commands-on-the-mac-inside-a-box.md`).
  `commands.shell {command, seconds, background, cwd}` runs one command as the user, which may
  change the computer (zsh as a login shell on a Mac, PowerShell on Windows), in the foreground or
  as a job (`job_id`, `running`); `commands.check {job_id, seconds, pattern}` waits for a job's
  pattern or its end, `commands.stop {job_id}` stops it (`not_found` for a job the computer
  doesn't have). Each computer's Execution setting is `mac_execution.list` / `mac_execution.set`
  (`mac_execution_handlers.py`, `store/mac_execution.py`); a `RunComputerCommand` card carries
  `never_allow`, and the `never` decision (a click only) sets that computer to Never allow and
  dismisses it, as its Always allow sets Always allow
  (`docs/adr/2026-11-02-atlas-runs-commands-that-change-the-users-computer.md`).
  Apps (`mac_apps`, `contracts/mac_apps.py`): `apps.list`, `apps.resolve`, `apps.permissions`,
  `apps.state`, `apps.screenshot`, `apps.click`, `apps.drag`, `apps.move`, `apps.scroll`,
  `apps.key`, `apps.type`, `apps.set_value`, `apps.action` and `apps.wait`, each one of the
  Helper's `app-*` commands with its fields (a null field left out; a drag's `start` and `end`
  the Helper's `from` and `to`), the actions answering `via`; a missing permission is refused
  `accessibility_denied` or `screen_recording_denied`
  (`docs/adr/2026-10-30-atlas-drives-apps-on-the-users-computer-through-the-helper.md`).
  Glances (`mac_glances`, off until the user turns it on) is no ask: the desktop sends them itself
  over /ws, `desktop.glances {device_id, glances}` (`contracts/desktop_glances.py`,
  `desktop_glance_handlers.py`): each `Glance` its Mac-made `id`, `taken_at` (Unix seconds),
  `app`, `bundle_id`, `title`, `url` (null when unknown) and `text` (at most 50,000 characters),
  at most 50 a batch. Each is kept once by its id (`kept` counts the new ones, so a resend is
  answered, not kept again) with the user's day it was taken on in their time zone
  (`store.glances`, table `glances` with `glances_fts` over title, URL and text); a batch from a
  Device that didn't last say `mac_glances` on is refused whole (`-32602`)
  (`docs/adr/2026-11-05-glances-are-kept-on-the-users-server.md`). Glances taken more than 90 days
  ago are deleted by a daily prune on the recovery loop's pass (`glance_prune.GlancePrune`, once
  at start and then each day on the engine's clock, `glances.prune`); what the hourly jobs learned
  from one stays in Memory and the Rolodex. `rep.forget` deletes every Glance
  (`glances.forget_all`, the index emptied) and keeps both jobs' read-to marks, as a `seq` is
  never used again.
  `atlas.devices.devices.Devices` holds the lines (`create_app` makes one and hands it to the
  agent's runs and, from there, to tools) and records each Device in the profile
  (`store.devices`); a line closing ends the asks waiting on it. `add_device_routes(app, devices,
heard=)` tells `heard` (with `observe_sources`, `device_bootstrap.listener`, which starts a new
  connector scope's first assessment; else no one) each hello and each `connectors` that changed
  the switches or the open folders (every one from a desktop that doesn't say `files_open`) once
  its `ready` is sent, each `active`, and the line closing (`LineSaid`: `hello`, `connectors`,
  `active`, `gone`), with what was switched on before the frame, so it asks the Mac only after
  the Mac has its answer. A Rolodex reading needs no wake: the readings' tick, every pass, looks
  for a Mac with a folder of Files open (`Devices.files_open`). A read goes to the Device with
  the connector switched on that the user used last (`active`; a Device that redials keeps its
  place), and on to the next when one goes quiet or away; a card's ask goes only to its Device.

- `WS /voice/dictate` (`voice_ws.py`) is one take per socket, not JSON-RPC, and its events carry
  no sequence number (a dropped take is retaken, never replayed): a `start` frame, binary
  PCM16 audio, `stop` or `cancel`, then `transcript.final` and the desktop's `outcome`.
  `WS /voice/compose` is the same up to `transcript.final`, then closes: a Compose press reports
  no outcome and nothing of it is saved (its words go on in `compose.submit`). Contracts in
  `contracts/voice.py`. The speech model config.yaml's `voice: speech_model:` names hears both
  (`config_voice.speech_model`, `speech_models.CHOICES`), read again at each press
  (`voice.chosen_speech.ChosenSpeech`), so a choice in Settings › Speech holds from the next
  press. By default it
  is Parakeet v3 on this computer (`voice.local_stt.LocalStt`, run through the pinned runtime
  `atlas.local_models` keeps in the profile's `models/`), so a take's audio never leaves it and
  needs no key. A take keeps its audio in memory, and a voice detector (Silero VAD,
  `voice.voice_detector`, its own entry in `speech_models`) judges each 32 ms of it as it comes:
  the model hears each voice with 0.3 s around it and nothing else, so a click or a room isn't
  made into words. Until its first words the take is looked at about every second,
  up to 20 s in, each look hearing what came since the last and a second before it, and a look with
  no voice in it runs nothing; the first words go out as a `transcript.partial`, and each look that
  finds none sends an empty one with `heard_ms` and `voice_checked: true`: how far the take holds
  nothing left to make out, 0.7 s behind the detector (0 as the take opens), which stays at the
  start of a voice until the model has heard it to its end with no words, a voice going on until a
  second with none. With `voice_checked`, the desktop ends a tapped press without words once
  `heard_ms` passes 4 s after its start tone, with no loudness rule of its own. For Deepgram and
  older engines, it ends one once 4 s past its start tone were heard, by `heard_ms` when the engine
  sends it and by the clock when it doesn't; there and for every engine, 12 s after the tone
  whatever it says, with "Didn't catch that."; any word keeps it open, but filler alone ("uh", "um",
  "hmm") doesn't, and a take of filler alone types nothing. For every engine, the desktop holds the
  mic's first 1.2 s after the start tone and sends it with the tone heard back through the speakers
  taken out (`withoutToneEcho`: in its first 0.4 s, what is quieter than -51 dBFS, or a sound
  starting there whose loud part, judged with the tone's notes and their harmonics notched out,
  lasts under 80 ms, is faded out; with echo cancelling off, as the mic's `live` event says, the
  notes are notched out of its first 0.8 s too), as the detector took the tone the echo cancelling
  lets through for a voice; without `voice_checked`, a tapped press isn't ended for want of words
  while a voice is arriving (100 ms of the last 300 ms 12 dB over its quiet, or just begun). Each
  local Dictate and Compose take hears a stretch quieter than -60 dBFS for over a second as half a
  second of pause. A take longer than 20 s is heard in parts while the user speaks, each cut at the
  quietest 50 ms of its last 4 s and sent as a `transcript.partial`, so only its last part is heard
  once they let go. The part in flight, then what is left in parts (a Retry sends a whole kept take
  at once), are heard each within 30 s (`voice.stt.FINISH_WITHIN`), each sending a
  `transcript.partial`; one that stalls or fails ends the take in `stt_unavailable`, never in the
  parts before it. A `cancel` while they are heard drops the take (the desktop's Esc). The desktop
  waits 10 s longer (`FINAL_TEXT_WITHIN_MS`) from the engine's last `transcript.partial` for
  `transcript.final`. While the voice detector is missing (asked for at the press), downloading or
  won't load, a take is heard whole and its empty partials leave out `voice_checked`. While the
  model isn't on disk a press is refused with `stt_preparing` when it is missing, downloading, or
  failed and the press starts another try (the desktop's "Speech is still downloading. Try again
  soon."), `stt_download_broken` while a copy that came out wrong waits its hour after a press's one
  extra try came out wrong too ("The speech download broke. Atlas retries later."),
  `stt_download_failed` within 30 s of a failed try ("The speech download stopped. Check the
  connection."), `stt_key_refused` when a chosen cloud service refused the key or has none ("Your
  speech key didn't work." with Open Settings, to Settings › Speech, never another model instead),
  and `stt_unavailable` when this computer has no runtime (Windows); a
  refused press asks for the model, and the engine's `local_models` loop (`LocalModels.keep_ready`,
  every 5 s under `atlas serve`) downloads it then, or once a desktop is on the device line, so
  never behind the first launch's setup screen; a failed download is tried again after 30 s, twice
  as long after each failure in a row up to an hour, an hour after a copy with the wrong size or
  checksum, or at a press once 30 s have passed since the last try; a cut download goes on from its
  `.partial` file with an HTTP range when the host sends one (every local model's partial is kept
  across the others' installs, and at each start those of models nothing here hears with are
  deleted), and one the host won't range (a 4xx but 408 or 429, which keep it) or that comes out
  wrong is fetched whole at once; once the model is on disk the loop hears it once
  (`local_stt.warm_up`), so the first press doesn't pay for loading it; it downloads the speaker
  labels model for chat recordings and meetings the same way. Each engine keeps its own
  `LocalModels` (`Engine.speech_downloads`). `speech_model: deepgram-nova-3` sends both to Deepgram
  on `DEEPGRAM_API_KEY` instead, as does an engine with that key and no `speech_model`; its meetings
  stay local unless `meeting_transcription: deepgram` (`config_voice.meeting_speech_model`).
  Deepgram listens for the user's words as keyterms on every take
  (`voice.deepgram_stt.within_limits`, inside Deepgram's 100 terms and 500 tokens): `voice:`'s
  `keyterms` first, then the user's own names (`voice.vocabulary.UserVocabulary`: their connected
  accounts' names, then their Rolodex's people, last in touch first, each with their company, never
  a Left out person; names alone, no model, the Rolodex re-read only when its newest commit moved).
  Names that can't be read leave the take to the configured keyterms. Every take, a Dictate take or
  a Compose press, leaves one engine log line as it ends, written by the stream itself through
  `listened.log_listened`. A local take's reads `Parakeet dictation take <take_id> ended: <n> s of
  audio heard on this computer (<bytes> bytes), open <n> s, closed finished in <n> s after <runs>
  runs, <n> words returned` (or `compose`; `dropped by Atlas before it finished` when its socket's
  handler closed it first, `failed` at WARNING with the error when a run failed or a part stalled
  past 30 s, or `closed not ready: model downloading` for a press refused before it opened). A
  Deepgram take's (`voice.deepgram_stt.DeepgramStream`) is written however it ends: finished,
  dropped by the socket's handler (a cancel, a desktop that hung up, a cancelled task: `voice_ws`
  closes the stream on every way out), hung up by Deepgram, abandoned until Deepgram hangs up, or
  never opened (no key, refused, unreachable, any other error while reading the user's names or
  dialling, or dropped while connecting, which `DeepgramStt.open` writes). `Deepgram dictation take
  <take_id> ended` (or `compose`) at INFO, a take dropped while connecting included (`closed
  cancelled while connecting`), `failed` at WARNING when Deepgram closed with a code other than
  1000, stalled past `finish_timeout`, or never opened: seconds of audio sent, how long it was open,
  the close code and reason (or the error) and the words returned, never the audio or the words.
  Listening has no price in the engine, so its length stands in for a cost.

## Reading coverage

Device `files.changed` adds optional `incomplete_folders`, which `ListChangedComputerDocuments` gives the
model as `unreadable_folders`; `files.present` also adds optional `unknown_paths`. Missing fields
from older Devices mean no extra metadata, while their existing permission refusal still fails
the read honestly.
