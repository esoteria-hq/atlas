# Session titles and one-off tasks

How sessions name themselves, and the one-off tasks titles run as. Moved from `atlas/harness/AGENTS.md`.

- **Sessions name themselves** (`titles.py`, Hermes's title prompt and checks), all but Compose
  sessions, which are never shown: `Run.events` hands
  the saved user message to the `Titler` as the run starts. A session has no title until the
  model's lands (the app shows a chat as "New chat"), never one cut from the message (issue 77 of
  `.scratch/verification-2026-11-03/`). While it has none (or only a `derived` placeholder: a chat
  Atlas started, or a chat's first line from before), each user message starts a one-off task
  calling the model at the `title` effort, unless one is already naming it, asking for a short title as JSON from
  the user's words so far (`store.session_titles.users_words`), in their own language and
  capitalisation, kept as `llm`. Any question or request has a topic, however small ("What's the
  time today?" is "Today's time"; live 2026-11-07 one was taken for a greeting and its chat stayed
  unnamed); only a bare greeting, thanks or a test answers "Friendly greeting" (no topic yet),
  which waits for the next message (`evals/chat-titles/` checks both on a real model); a
  failed call or an answer naming nothing (cut off, empty, one of the prompt's examples) is tried
  again after each of `titles.RETRY_WAITS`, unless its route gives a busy model one try (Gemini:
  `ModelError.most_tries`); a name over 12 words or 80 characters is shortened
  to whole words. Each try that comes to nothing counts in `sessions.title_tries`, and as the
  engine starts `Agent.name_waiting_chats` names the chats still unnamed with fewer than
  `MOST_TRIES_AT_START`. A call nobody may make now (`ModelNotSetUp`: a guest's used-up Model
  allowance, or on the own-key Plan no working key) is no try: the chat is named when its held run carries on (`Titler.chat_goes_on`). Titles rank derived < llm < user and only replace a lower one
  (`store.sessions.set_title`, one compare-and-swap statement). Each title that lands goes to
  `Agent(on_title=)`.

- **One-off tasks**: titles run as one-off tasks of kind `title` on the engine's owner
  (`Agent.one_offs`, `atlas.one_off_tasks`); they never hold up a run and handle their own
  failures; Forget everything stops them and asks again after, and the engine's stop cancels
  them (an `Agent` built without one owns its own, which `aclose()` cancels). A side call nobody watches stream uses
  `OpenAITransport.reply(request)`.
