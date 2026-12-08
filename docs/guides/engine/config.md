# Config

`atlas.config`: `config/models.yaml`, the profile's `config.yaml` and every setting read from it, secrets and the test fakes that stand in for each provider, the lines the engine writes, and the cloud computer's address and key. Moved from `atlas/AGENTS.md`. A code path in it that doesn't start at the repo root (`store/vault.py`, `api/rounds.py`) is under `atlas/`.

- Config: `atlas.config` reads `config/models.yaml` (`language_model()`: model, effort per task,
  `rolodex` (side calls outside a run) among them, and the compression threshold;
  `reviewer_model()`: `llm.reviewer`, Auto Review's own model and effort;
  `subagent_models()`: `llm.subagents`, each Subagent type's own model (one on another API whose
  key isn't set runs on `llm.model`; `atlas model-ready` checks each but the video types');
  `model_api(model)`: the API `llm.apis` names for a model, `openai`, `kimi` or `deepseek`, whose address,
  key name and differences `harness/model_apis.py` holds; models.yaml names Atlas's own models
  only: a user's Own model key (Settings › Language, `store/model_keys.py`) replaces the model and
  key per call while it works, with no restart, through `harness/own_model.py` and the provider
  table `atlas/model_providers.py`
  (docs/adr/2026-11-25-a-user-can-run-atlas-on-their-own-model-key.md);
  Settings › Language's Claude or ChatGPT subscription (`store/model_keys.py`'s `model_subscription`
  row, named `claude` or `chatgpt`), or the profile's `config.yaml` saying
  `model: claude-subscription` or `model: chatgpt-subscription` (the way in without the app,
  which Settings can't undo; `harness/subscription_choice.py` reads both, config.yaml first),
  runs a Self-hosted Atlas's runs and model calls on the user's Claude login (`harness/claude_subscription.py`,
  docs/adr/2026-11-29-a-self-hosted-atlass-chat-runs-on-the-users-claude-subscription.md) or their
  own Codex signed in with ChatGPT (`harness/codex_subscription.py`, `chatgpt_model:` naming
  another model than `codex_program.MODEL`,
  docs/adr/2026-11-29-a-self-hosted-atlass-chat-runs-on-the-users-chatgpt-subscription.md);
  `speech_to_text()`) and the profile's optional `config.yaml` (`profile_name()`, `voice:`,
  `rep_timezone()`, `rolodex_settings()`: the `rolodex:` keys over
  `reading_settings.RolodexSettings`, `reading_time` (21:00 on the user's clock, HH:MM: the
  first hourly reading at or after it is the day's, which reads Slack and lints),
  `first_fill_usd` (100) and `daily_usd` (5), on a self-hosted Atlas none unless set (its user's
  own model pays), a limit that isn't a finite positive number or a time that isn't HH:MM
  raising ValueError; `prospects()`: a prospect list's most
  people, `max_per_list` 1000, and rows a page, `page` 25; `instantly()`: `stop_on_reply`, true,
  the user's setting for Atlas's campaigns, never offered to the model; `clay()`: `poll_every`, 30
  seconds, and `give_up_after`, 12 hours, each a number of seconds or `30s`, `5m`, `12h`;
  `local_folders.switched_on`, `local_folders.home`: `files:`, the folders a Self-hosted Atlas
  off a Mac reads itself (`desktop`, `documents`, `downloads`, and `mounted`, documents mounted
  where `ATLAS_DOCUMENTS` names, `/documents` in Docker, else at `<ATLAS_HOME>/documents`), each
  on unless `off`, `files: false` all off, and `home:` the home folder they are under (HOME by
  default), read on every pass
  (docs/adr/2026-12-03-the-engine-reads-files-itself-where-no-mac-app-does.md);
  `finance_switched_on(provider)`: `finance.providers`, each finance provider `on` or `off` over
  `FINANCE_SWITCHES` (each native connector's `finance_switch` and Zoho Books' `App.finance_switch`,
  in the Finance shelf's order), Brex, Mercury, Expensify, Navan, Xero and Zoho Books on, the rest
  off; read on every ask, so a
  switch needs no restart; `config_coding_agents.users_coding_agents_on()`: `coding_agents:`, the user's own Claude
  Code (`claude_code`) and Codex (`codex`), each off unless `on`, until a legal OK
  (`docs/adr/2026-11-13-the-users-own-coding-agents-are-off-until-a-legal-ok.md`), part of the
  prompt version, so a switch re-pins every session at its next run; `proactivity_settings()`: the `proactivity:` keys, `enabled` (true;
  false pauses source collection, proactive investigation and rounds, keeping receipts for
  resume; no app is checked on a timer of its own but a quiet Gmail or Google Calendar and
  mail nothing tells Atlas about, `api/quiet_sources.py`), `catchup_days` (7, 1 to 30,
  how far back a lost or new source position reads) and `rounds` (`every_minutes` 60, 5 to 1440;
  `day_start_hour` 8 and `day_end_hour` 20, 24 for midnight: a round every interval through the
  user's own day, `api/rounds.py`); `end_of_day_hour` is deprecated, accepted and ignored: a
  config that sets it still loads and nothing reads it (`check_seconds` likewise);
  `writing_first()`: the user's `writing_first:` line, which `SetWritingFirst` writes from their
  words (`config_proactivity.WritingFirst`; a part that isn't valid counts as not given, and is
  logged), with two fields: `hours`, start and end on their
  clock, outside which no notice Atlas raised without them in the turn is claimed
  (`may_write_first`, which holds nothing until their time zone is saved); and
  `notifications_a_day`, which `bringing.notifications_a_day()` reads in place of the default
  when given (docs/adr/2026-11-09-the-users-word-on-writing-first-is-a-setting.md);
  `bringing.level()` (`atlas/bringing.py`): the user's `bringing:` line, their level (`quiet`, `balanced` or `eager`;
  Balanced when absent or not a level, logged), which `SetWritingFirst` and Settings' What Atlas
  brings you write: it tells a run of Atlas's own work the bar the user set
  (`harness/lessons_note.BAR`) and is `bringing.default_notifications_a_day()` when they gave no number
  (3, `proactivity.daily_notifications`, 20); it moves no Decision model threshold;
  `price_list()`: the server's `price_list:`, each
  unit Atlas supplies (`blitz_result`, `instantly_mailbox_month`, `instantly_domain_year`) with
  dated entries of its supplier cost and user price,
  `PriceList.price(unit, on)` the one in effect in exact millionths of a dollar, None when missing
  or invalid; `blitz_share()`: the operator's `blitz_share:`, this Profile's share of Esoteria's
  one Blitz key, `requests_a_second` (a fraction for less than one) and `records_a_month`, None
  when missing or invalid, and then Atlas's own lookups aren't offered); secrets come from
  `secret(name)`, e.g.
  the configured model's key (`DEEPSEEK_API_KEY` for the default `deepseek-flash`, `OPENAI_API_KEY` for gpt-6-luna, `MOONSHOT_API_KEY` for Kimi; pictures are made on the key of the provider config.yaml's `image_model:` names, OpenAI's `OPENAI_API_KEY` when it names none: `integrations.image_providers`, whose `http_client` a test replaces, with `tests/fakes/fake_openai_images.py` for OpenAI's), and `TAVILY_API_KEY` for web search and page reads (`create_app(web=)` takes the test's
  fake Tavily, `tests/fakes/fake_tavily.py`, as it takes `providers=`), `PERPLEXITY_API_KEY`
  for web search's results (`integrations.perplexity_search`, which the fake Tavily takes as
  `searcher=`, `tests/fakes/fake_perplexity.py`'s `searcher()`) and a routine's web watch, and
  `DEEPGRAM_API_KEY`, `GROQ_API_KEY`, `ELEVENLABS_API_KEY`, `ASSEMBLYAI_API_KEY`,
  `MISTRAL_API_KEY`, and again `OPENAI_API_KEY` and `GEMINI_API_KEY`, for speech to text when the
  user chose that company's model in Settings › Speech (`speech_models.CLOUD`; each read by
  `provider_keys.value` at the moment it hears, so a key saved in Settings works at once), and
  `DEEPGRAM_API_KEY` for a voice memo's speech (`integrations.deepgram_speak`, in `speech_voice()`,
  models.yaml's `tts.voice`; a test replaces its `http_client`), `TYPESAFE_API_KEY` for the Decision model, TypeSafe's Jev (`create_app(decider=)` takes the test's fake), and `BLITZ_API_KEY` for Atlas's own lookups
  (`create_app(blitz=)` takes `tests/fakes/fake_blitz.py`). The engine writes
  `calendar_connection:` for the selected primary calendar, `timezone:` (`save_rep_timezone`, the
  user's time zone by its current IANA name from `atlas.time_zones`, written when a Device's own
  zone changes), `calendar_timezone:` (`save_calendar_timezone`, the zone the user's primary
  calendar is set to as the calendar tools last read it: shown beside the user's, never their
  clock) and `rep_name:` (`save_rep_name`), editing just that line so the rest of the file
  stays as it is.

- `voice.speech_model` names the model that hears the user in Dictate, Compose, meetings and
  the recordings and videos they send in chat, by
  its id in `speech_models.CHOICES`, which Settings › Speech writes (`speech.choose`,
  `config.save_speech_model`). On the engine's own computer: `parakeet-tdt-0.6b-v3` (the default,
  25 European languages), `parakeet-tdt-0.6b-v2` (English), `nemotron-speech-streaming-en-0.6b`
  (English) and `nemotron-3.5-asr-streaming-0.6b` (40 and more languages). Sent with the user's
  key: `deepgram-nova-3`, `openai-gpt-transcribe`, `groq-whisper-large-v3-turbo`,
  `elevenlabs-scribe-v3`, `assemblyai-universal-3-6-pro`, `mistral-voxtral-mini-transcribe-3` and
  `gemini-3.5-transcribe` (`voice.cloud_speech`). An id Atlas doesn't know is logged and listens
  locally; with none set, the older `voice.meeting_transcription: deepgram` still chooses
  Deepgram for meetings. Every press, file and meeting reads it again (`voice.chosen_speech`), so
  a change needs no restart; a chosen cloud model whose key is refused or gone says so, and nothing
  hears the audio instead. Settings › Speech saves a pasted key to `keys.env` (`provider_keys.save`)
  only after the provider heard Atlas's five-second sample with it. A local model downloads with the pinned NeMo-Speech runtime into the profile's
  `models/` (`local_models`) on a Mac or Linux engine, in the background once a desktop connects
  (a first meeting or chat recording adds Nemotron's speaker labels); after that it runs offline. Local models do
  not use `voice.keyterms`.

- A Self-hosted Atlas installed with `scripts/install.sh` keeps its code apart from the profile:
  the checkout, Atlas's own uv and Python, `settings` (the `--from`, `--ref` and `--port` it was
  last run with) and `install.log` in `~/.local/share/atlas` (`ATLAS_INSTALL_DIR`), the profile in
  `ATLAS_HOME`, made by `atlas setup` only when it has neither `client.json` nor a token. The
  profile's key file, `keys.env` (0600), gets an `ATLAS_VAULT_KEY` the first time it has none
  and is never rewritten after. On a Mac the Vault key goes in the login Keychain instead
  (generic password, service `ai.esoteria.atlas`, account `ATLAS_VAULT_KEY`, added through
  `security -i` so it is never in a process's arguments); a key already in `keys.env` moves there
  only once the Keychain reads it back the same, and one the Keychain won't take stays in
  `keys.env` (docs/adr/2026-12-04-sign-in-files-are-sealed-with-the-vault-key.md).
  An engine or worker whose profile holds anything sealed with the Vault key (a sealed file in
  `credentials/`, or what `vault.holds_sealed` reads) and that has no `ATLAS_VAULT_KEY`, or one
  that doesn't open it (the Vault's key check doesn't open with it, or, with nothing sealed in the
  Vault, no sealed sign-in does), won't start, nor one whose `ATLAS_VAULT_KEY` isn't a 32-byte
  key in URL-safe base64, whatever the profile holds: before it reads a credential (`atlas serve` before it even loads the engine's
  code) it prints one line naming the cause, the key file to put the key in (the profile's
  `keys.env`, or `/etc/atlas/keys.env` on the server) and how Atlas starts again there (in
  Atlas's image, which sets `ATLAS_IN_DOCKER`, from another container on the volume and
  `docker restart atlas`), leaves the same words in the profile's `engine-cant-start.txt` for the
  app on this computer to show when the profile's folder exists (in Docker it stays in the
  volume, which the app doesn't read: `docker logs atlas` shows it), and exits 78 (`atlas/vault_key_needed.py`). It writes nothing else, and an engine that starts
  removes the note. A profile with nothing sealed starts without a key, as a fresh one does, and
  so does one whose database can't be read without a write (a hot journal) or is locked. The
  Linux unit has `RestartPreventExitStatus=78` and the no-systemd loop stops on 78, so neither
  starts it again every 2 s; launchd and the Windows runner start it again at most every 10 s.
  The engine runs as `atlas serve --host 127.0.0.1 --port <port>`
  under a launchd agent (`~/Library/LaunchAgents/ai.esoteria.atlas.engine.plist`, which holds no
  key: its `/bin/sh` sources `keys.env`, reads the Vault key from the Keychain when `keys.env`
  has none and stops when neither has one, then `exec`s the engine; its log in
  `~/Library/Logs/Atlas/`, kept within 20 MB by the install folder's `log-writer`) or a systemd
  user unit
  (`~/.config/systemd/user/atlas.service`, whose `EnvironmentFile` is `keys.env`), with
  `ATLAS_HOME` set (docs/adr/2026-11-29-a-self-hosted-atlas-installs-with-one-command.md).
  A terminal's `atlas` is a link at `~/.local/bin/atlas` to the checkout's, made unless an
  `atlas` that isn't the link is there and removed by `--uninstall`. When the login shell's
  startup files don't put `~/.local/bin` on `PATH`, one guarded line does, in zsh's
  `~/.zprofile` or the first of bash's `~/.bash_profile`, `~/.bash_login` and `~/.profile`.
  On Windows `scripts/install.ps1` keeps the same files in `%LOCALAPPDATA%\atlas`, the code
  fetched as GitHub's zip of the ref or copied from a folder, with a git of its own (MinGit) for
  the Rolodex, and runs the engine and Atlas's Chrome as two Scheduled Tasks of the user's own
  through `scripts/windows_service.py`, which gives the program `keys.env`, Python's UTF-8 mode
  and, for the engine, that git first on its PATH, and starts it again when it ends; their
  logs are in `logs\` there
  (docs/adr/2026-12-03-a-self-hosted-atlas-installs-on-windows-with-one-command.md).
  The official Mac download's key file also holds Esoteria's built-in apps for Google,
  Microsoft and Slack, `GOOGLE_DESKTOP_CLIENT_ID`, `GOOGLE_DESKTOP_CLIENT_SECRET`,
  `MS_DESKTOP_CLIENT_ID` and `SLACK_DESKTOP_CLIENT_ID` (the last two public clients, so no
  secret), put there by the signed build, never by the source, or by the engine under
  `<name>_OFFERED` when the signed Mac app connected to it offers them (`connector.built_in.offer`,
  docs/adr/2026-12-05-the-app-hands-a-sign-ins-return-on-to-atlas-on-another-computer.md), a later
  offer replacing that line; read with `secret(name)`, else from the key file's own line, else
  from its offered line (`integrations.built_in_apps`), as `Providers` is
  made, by the names each connector entry gives (`NativeConnector.built_in`;
  docs/adr/2026-12-04-a-self-hosted-atlas-connects-google-and-microsoft-through-esoterias-built-in-app.md,
  docs/adr/2026-12-04-a-self-hosted-atlas-connects-slack-through-esoterias-built-in-app.md).
  The Windows download carries none, so `install.ps1` keeps none and a Windows Atlas connects
  through the user's own app.

- The outbound watchdog's `outbound_check:` (`integrations.outbound_watchdog.outbound_check()`,
  read as `atlas serve` and `atlas worker` start, and only under a unit with `WatchdogSec=`):
  `address` (Google's certificates, `https://www.googleapis.com/oauth2/v1/certs`), `every` (60),
  `gives_up_after` (300: only this process has failed that long, while a fresh connection reaches
  the address) and `outage_gives_up_after` (7200: nothing has reached it from here that long; each process adds
  its own random wait of up to 600, so a server's profiles don't all restart at once),
  each in seconds; a value that isn't a positive number keeps its default. The engine reads
  systemd's `NOTIFY_SOCKET`, `WATCHDOG_USEC` and `WATCHDOG_PID` for it, the only variables beside
  `ATLAS_HOME` and secrets it reads
  (`docs/adr/2026-11-25-an-atlas-that-cant-reach-out-restarts.md`).

- Cloud config: `atlas.config` also reads the computer address and capacity;
  `config/models.yaml` holds model effort and compression settings; `speech_to_text()`) and the profile's optional `config.yaml`
  (`profile_name()`, `voice:`, `rep_timezone()`, `cloud_computer_address()`); secrets come from
  `secret(name)`, e.g. `DEEPSEEK_API_KEY` (the configured model's key), and `TAVILY_API_KEY` for web search (`create_app(web=)`
  takes the test's fake Tavily, `tests/fakes/fake_tavily.py`, as it takes `providers=`). The user's cloud computer is named by `cloud_computer:`
  (its service's address); the cloud computer's key is `paths.cloud_computer_key()` in the profile's
  credentials; `atlas cloud-computer set` writes both (`save_cloud_computer`), and
  on a Self-hosted Atlas `atlas cloud-computer docker` writes them for the machine it runs in Docker.
  A Self-hosted Atlas with no cloud computer browses with Atlas's Chrome, a browser-only copy of
  the cloud computer's service on the user's own computer: `atlas_chrome: http://127.0.0.1:<port>`
  names it and `paths.atlas_chrome_key()` (`credentials/atlas-chrome.key`) holds its key. `atlas
  chrome set-up --port <n>` writes both, making the key once and keeping it on a rerun, and the
  key's SHA-256 in hex as `key.sha256` in its service's folder, `paths.atlas_chrome_dir()`
  (`<ATLAS_HOME>/atlas-chrome`, 0700); running it again ends the same. Why its Chrome can't start
  is a note beside it, `cant-start.json` (`browsing_place.chrome_cant_start`): the installer's
  `exit_chrome_failed` writes it through `atlas chrome cant-start --why --fix [--run]`, the
  engine's client writes `chrome_refused()` when the service answers 424, and it goes once a page
  opens (`CloudComputer._page`) or `atlas chrome set-up` runs; `browser.health` reads it for the
  health line, and a cloud computer wins over it.
  `atlas chrome off` writes
  `atlas_chrome: null` (`browsing_place.forget_atlas_chrome`), keeping the key and profile: the
  installer runs it as it takes away a service whose Chrome can no longer run, and on every
  `--no-browser` run. Where Atlas browses is one
  of three, `browsing_place.where_atlas_browses()`: `cloud_computer` (which wins when both are set),
  `atlas_chrome` or `none`. `has_cloud_computer()` (`cloud_computer_configured()`) still means a
  whole cloud computer; `browsing_place.has_browser()` (`browser_configured()`) means either.
  The engine writes `calendar_connection:` for the selected primary calendar,
  `timezone:` (`save_rep_timezone`), `calendar_timezone:` (`save_calendar_timezone`) and
  `rep_name:` (`save_rep_name`); each write edits just its own line, so the rest of the file
  stays as it is.
