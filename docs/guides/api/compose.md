# Compose

`compose.submit` and `compose.app_act`: a press in Compose, and a press made over Atlas's own window. Moved from `atlas/api/AGENTS.md`.

- `compose.submit {instruction, screen, device_id?}` is a Compose press (`atlas.compose.compose.Composer`): it runs in
  the user's Compose session, the latest one active in the last 3 hours or a new one, with trigger
  `compose` and toolset `compose`; the model reads the screen as data before the user's words, and
  the stored message is the words alone. `screen.image`, the front window's picture, goes to the
  model on that press's calls only and is never stored; one from an unknown app, unreadable or
  over 5 MiB is dropped and the press runs from the words. `screen.unseen` is `private`,
  `never_look`, or null (also the default for older clients). A refusal keeps only the app name
  and reason, before picture preparation and task creation. `atlas.compose.blocklist` applies
  independently to password and sign-in apps and hosts, generating `CAPTURE_BLOCKLIST` for the
  desktop. The model is told why Atlas did not look
  (`docs/adr/2026-11-14-compose-carries-why-a-window-was-not-read.md`). The socket is attached to that session, so the run's
  events follow the answer, and `session.interrupt` stops it: as a chat's, they are its Status line
  (`status_line.set`/`cleared`), its cards and questions and its ending, whose `text` is the
  result, never `tool.*`, `message.delta` or `reasoning.thought` (`Run.quiet`). A press
  while that session's run still goes is refused (4009), never taken as a correction. When the
  run asks the user back (a chat's SendToUser widget, or `AskUserQuestion`), `questions.asked
  {tool_call_id, questions}` (each with the widget's `help_text`, `allow_custom` and
  `dismiss_on_move_on`; a pick is read as its option's `value`, `question_notes.picked`) follows that
  step (its `tool.complete` where clients hear steps) and the run ends; the user's answer is their
  next press. How a Compose run writes is its surface text (`harness/compose_instructions.py`
  `COMPOSE`, beside v2's shared rules): one request, one result, old Atlas's
  insert-text rules, finding the open email's thread before replying, writing is not sending;
  `evals/compose-finds-thread` and `evals/draft-quality` measure it on the real model.
  A desktop may name its own open device line with `device_id` when the front window was read.
  Only that Mac's Apps and Full-screen control switches apply. A missing id, rejected picture,
  private window, sign-in host or other desktop gives the press neither set of tools. The pin
  lasts at most ten minutes in memory and cannot follow a redial. A later press replaces it.
  App access still needs the user's usual grant. Full-screen control still needs the user to
  click a lease card. A press uses a fresh screen observation for each foreground input.
  On a card, keep listening on the same session after the empty `message.complete`.
  The decision produces `approval.update` and the resumed run can then answer in the capsule.
  Ending the task or interrupting releases the screen. See
  `docs/adr/2026-12-22-a-press-drives-only-its-own-mac.md`.
  The ending's `to_type` says whether its `text` is words to put somewhere (true, so the pill
  offers Tab) or an answer to read (false): the answer says so on its opening line, `[to type]`
  or `[to read]` (`compose_instructions.declared_kind`), which the loop takes off before the
  answer is shown or kept. It is never true with `acted` or `checked_in`, and it is null when the
  answer said neither and on every run but a press, so the pill keeps its own rule (engine ask
  44, V11).

- `compose.app_act {words, phrases?, card_lit?, question_waits?, confirm_waits?}` reads a press made over Atlas's
  own window (`harness/app_act_reading.py`, through `Agent.read_app_act`) as `phrase`
  (`phrase_ids`: one of the say phrases sent to run, or two or more that fit about equally, for
  the user to choose between), a verb on its lit card (`approve`, `not_now` to set it aside until
  the morning, `dismiss` to remove it for good, `revise` with `words`
  the change, `next`, `value` with `amount` above zero, `currency` (the ISO code only when the
  words named one: "dollars" or "$" alone is null, never assumed) and `book` grow, save or
  null, `forget_figure` to take back the user's own figure, which the client sends as
  `approval.value` with no amount) or `none`.
  `phrases` are the say phrases showing (at most 60, each `{id, words, sends}`, ids once, words at
  most 200 characters); `card_lit` defaults to true, so the words alone (main's call for the
  capsule's card) mean one lit card and no phrases. With a card lit, its plain words ("send it",
  "not now" and "later" as `not_now`, "dismiss it" and "no" as `dismiss`, "show me the next one";
  "skip" moves on, never dismisses; "forget my figure" and "use Atlas's figure" as
  `forget_figure`, which the model's reading gives only for words naming the figure,
  `names_the_figure`: "forget it" is `none`) are read without the model;
  with none lit they stay their verb (the window then says there is no card) unless a phrase fits,
  and with neither a card nor phrases no model is asked. Anything else takes one strict-JSON side
  call at low effort: the instructions are one constant, and the words, phrases and flags go in as
  one JSON document the model is told is data. A call that fails, an id not sent, or a card verb
  with no card lit reads as `none`. The send guard is code, after the model: one phrase with
  `sends` comes back only on its own words or a plain send word (send, approve, yes, go ahead)
  with no "no", "not", "don't" or "never"; two or more come back as they are, since nothing runs.
  So is the approve guard (`commits_plainly`): the model's `approve` stands only on a plain send
  word or the lit card's `yes_word` (sent to the model too), with no take-back, no not-yet
  ("wait", "hold"), no condition ("if", "until", "once"), no change joined by "but" and no
  question mark; anything else is `none`. And the currency guard (`currency_named`): the model's
  code stands only when the words name it (the code itself, a dollar with the word saying which
  dollar, or another currency's word or sign).
  `confirm_waits: true` (a spoken yes's question waits on the lit card) reads without the model:
  the plain yes words and the card's yes word are `confirm`; "no", "no thanks", "cancel", "wait",
  "stop", "don't send it", "not now" and "later" are `cancel`, even when one is the yes word; it
  never returns `approve`. Anything but `confirm` drops the question.
  It decides nothing. The main window asks it on its own socket for words said over it, runs the
  phrase or carries a verb out on its lit card, which decides with `approval.decide` `by: spoken`,
  and otherwise puts the words into its chat or page ask with `on_screen` (`docs/guides/api/sessions.md`);
  main asks it on Compose's socket for words said to the card the capsule shows; `none` runs as an
  ordinary `compose.submit` (`docs/adr/2026-10-14-inside-atlas-compose-works-the-page.md`,
  `docs/adr/2026-10-13-a-spoken-approve-sends-everyday-cards-only.md`).
