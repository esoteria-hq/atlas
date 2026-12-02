# Memory, past chats and Glances

UpdateMemory and RecallMemory, a fact the user wrote handed to the memory upkeep, SearchPastChats and the Glance tools. Moved from `atlas/tools/AGENTS.md`.

- `memory.py` is Grok Bot's `UpdateMemory` and `RecallMemory` over `atlas.memory`
  (.scratch/atlas-harness-v2/spec.md, Memory tools). `UpdateMemory {action: write|forget, fact,
  section, words?, users_word?}` writes or forgets one fact, one line in the `section` named
  (USER.md: Name, What to call them, Timezone, Notes, Context; MEMORY.md: Facts, How you sell,
  Preferences; the section names the file), through `MemoryStore.add` and `.remove`: a forget
  names the fact by its recorded text (`atlas.memory.matching`, typography folded, and the
  prompt's "(you said in chat, …)" after a line copied whole dropped), active or
  archived; a correction is a forget, then a write, which the store logs as the line replaced. A
  save that breaks the layout is refused with what to do instead. Its description is Grok Bot's
  with Atlas's sections: save without asking and mention it in passing. Each file is 4,000
  characters: a save past that succeeds, the lines moved to Archived memory to make room named
  in its result's `archived` (`docs/guides/engine/memory.md`); only a line too long to fit alone is
  refused. `memory`, the old name (`atlas.tool_names`), resolves to `UpdateMemory`, which
  refuses a call still in the old shape (add, replace, remove, read, search, evidence, `target`,
  `operations`) with what to call instead, so a stored session's model learns the new tool.
  `RecallMemory {query, limit?}` (default 20, 1 to 50) is read-only: `learnings.search` over
  every daily file and Archived memory, a learning whose line was archived shown once and
  marked `archived`, one whose line memory held and no longer does (forgotten, or corrected by
  any writer: a line's `earlier` learnings are its history, not what it says) marked
  `removed`, each fact with its date, file, section, where it was learned and (for a
  learning) the words and the message's session and message ids, which answers "why do you
  think that?"; the query's distinctive words (`matching.keywords`: never the words a question is
  asked in, "where does the user …", which other lines hold too) rank, a fact's word counting when it starts
  with one or is another form of it ("pricing" for "prices", `forgotten_topics.stem`), the most matched then
  the newest, a query of one short identifier ("US", "$40") as a whole word first, else the query as a literal case-insensitive substring; never a heard learning
  the user hasn't kept or dismissed (nothing in Heard reaches the model), a line they took out with Remove that memory doesn't hold again (Undo
  brings it back), nor a fact naming what they said to forget (`rolodex_forgotten.named_in`,
  as for a write). A write (in any run, the
  background review included) naming what the
  user said to forget from the Rolodex or on What Atlas knows is refused
  (`rolodex_forgotten.named_in`: a forgotten line, handle or domain, a forgotten company's name or
  a forgotten person's full name, never a first name alone, unless a kept page goes by it, or a
  line on a "don't relearn" marker's topic), so memory is no way back, unless the call
  gives `users_word`: the user's own words in this chat, Compose or discussion of a card
  (messages they wrote, never Atlas's words carried in or a summary), checked as the Rolodex's
  writes check them (`tools.users_word`), which keeps the entry and lifts the marks it names
  (`rolodex_forgotten.unasked`: a word about anything else lifts nothing). Work the user
  didn't start (`memory_writes` other than `"full"`) has no `users_word`, even quoting the user's
  chat.

- `memory_you_said.py`: `SubmitUserFact {kind, learning, words}` and the message: an email by
  `account, thread_id, message_id`, or a Slack message by its `link`; one naming a Glance's id is
  refused first ("That is a Glance…": the upkeep reads Glances itself,
  `docs/adr/2026-11-05-both-hourly-jobs-read-glances.md`). The Rolodex reading's alone,
  it hands a lasting fact the user wrote in an email they sent or a Slack message to the memory
  upkeep (`memory.handover.hand_over`: a daily line `handed_to_upkeep`, once per message and
  words). An email is learned `email` at its date with its message id, whom it went to (`to`,
  names else addresses) and its subject: code reads the thread again and refuses ("Those words
  aren't the user's own in that message…") unless the message is one the user sent from that
  account, not a draft, and the words are in its own part (`mail_quoted.own_words`: what it newly
  says, up to anything it forwards, `>` lines left out). A Slack message is learned `slack` at
  its `ts` with its link as message id and its `channel` (`#deals`) or the `to` of its DM: code
  reads no Slack, finding the message in this reading's own `ReadSlackConversation` and `SearchSlack`
  results (`slack_read_by_the_run.read_by_the_run`, by workspace, channel and ts, the result's
  JSON fields only) and refusing one the reading never read, one not marked `by_the_user`
  (`slack_directory.Directory.by_the_user`, which both tools add to the user's own messages), or
  words outside its own text (`slack_text.unquoted`: `>` lines and all after `>>>` left out; a
  message it shares is an attachment Atlas never reads). Slack lets an app outside its Marketplace
  read history about once a minute, which the day's reading already spends
  (`docs/adr/2026-10-31-each-source-is-read-by-one-job.md`). What the user said to forget is
  refused too. It never writes USER.md or MEMORY.md.

- `session_search.py` is Hermes's `SearchPastChats` over `atlas.store.session_search`, with no
  model call: a `query` finds matching sessions (the best with the messages around its match and
  its bookends, the rest with the match only), a `session_id` reads one (first 20 + last 10), a
  `session_id` with `around_message_id` scrolls around that message, no arguments browses recent
  sessions. Every source is searched (job sessions ranked last); of the current session only
  its compacted messages (out of its live context, as in Hermes), which a scroll may also read
  around. Compression's summaries are never returned.
  The query keeps the model's OR, NOT and AND (`store.search.match_expression`).

- `glances.py` is `SearchGlances` and `ReadGlance` over `atlas.store.glances`, with no model
  call: a search finds Glances by words in their title, URL and text (`match_expression`, best
  first), or with no words lists the newest, narrowed to a `day` or `from_day`–`to_day` on the
  user's calendar and to an `app` (part of its name, or its bundle id), each match its id, app,
  title, URL, time on the user's clock and a snippet; a read gives one Glance whole. Both carry
  `untrusted.FROM_OTHERS` and are in every toolset built from chat's (`_CHAT`), found through
  the dynamic catalog.
