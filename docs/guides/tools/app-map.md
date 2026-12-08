# The app map

ReadUiMap and the app map. Its paragraph also holds how a busy provider is waited on and shown (`Reach.allows`, `Providers.wait`, `Reach.waited`). Moved from `atlas/tools/AGENTS.md`.

- `ReadUiMap` reads the app map (`atlas/ui_map.json`): a surface's rows, one row
  by anchor or label, the closest row (`closest: true`) for an unknown item, and the valid ids for
  an unknown surface. The `atlas-app-map` skill lists the surfaces; `tests/skills/test_ui_map.py`
  holds every row's words to what the renderer files it names draw (comments never count), every
  link to a real page or Settings
  section, and every row inside one to its own anchor, marked in the file that draws it. A row's
  `link` (`#atlas/settings/vault/add-login`) opens its place from a chat answer at that row; the
  sidebar's own rows, a row that is the whole page, one leading to another page and one inside a
  single item (`inside_an_item`: a connector's sheet, one routine) link to the page.
  `Reach.allows("Gmail")` says whether the user ticked that product. A provider that says it is
  busy (429, Gmail's quota, a 503 on a read; `errors.busy`) is tried again after as long as it
  asks, or on a 2, 10, 30, 65 s ladder that crosses a minute, waiting through `Providers.wait`
  (tests record, never sleep); still busy after that, or asking for over 2 minutes, it is given
  up on in plain words (with the minutes it asked for, then), and so is one being waited on when
  the user presses Stop (`stopped`, set by the run's Stop). A 503 on a write is never asked
  again: it can come after the provider made the change (an email that went), so a card's yes
  ends `unknown`.
  While it waits, the step shows it: `Reach` tells `waiting` (set per call by the loop, passed
  on as `Using.waiting`) the provider as the user knows it, why (`ProviderError.wait_reason`:
  "it limits how often Atlas may read" for Slack's `conversations.history` and `.replies`, else
  "it's busy") and the seconds, for as long as the wait lasts; an approved card's waits have no
  step and show nowhere. `Reach.waited` is how long, in seconds, calls through that Reach waited
  (each tool call reaches anew, so it is that call's), for a tool to say so in its result once
  the wait is over. `clock` is the run's time.
  `cloud_computer` is the user's cloud computer (None when the profile has none), `devices` the
  user's computers on the device line (which tools ask through `on_the_mac.ask_mac`), `web` web
  search (Tavily, None without its key), `blitz` Atlas's own lookups (None without its key), and
  `transcriber` hears a recording the user sent (`voice.chosen_speech.ChosenFiles`, by the speech
  model `voice.speech_model` names when the file is heard: `voice.local_meeting_stt.ParakeetFiles`
  on this computer by default, or the cloud company chosen with the user's key; a chosen one
  without its key fails with a sentence telling the user to add it in Settings › Speech;
  `create_app(transcriber=)` takes a test's fake). Like
  `providers`, each is typed as a port in `atlas/tools/services.py` (`CloudComputerAccess`,
  `DeviceLine`, `WebSearch`, `Lookups`, `Transcriber`) that the API's real client satisfies; a
  tool that needs the whole client narrows the port to it where it hands it on, as
  `cloud_computer_asks.computer_client` does for the cloud computer. `trigger` is what started the
  run (`chat`, `compose`, `job`, `event`; empty outside a run); `offered` names the tools the
  session was offered (pinned when it began), set per call by the loop, so a result never points
  at a tool the session lacks.
  Add fields here when a tool needs more of the run.
