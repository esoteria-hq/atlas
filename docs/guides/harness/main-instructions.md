# The main instructions and the prompt version

The main instructions' modules, the prompt version as a fingerprint, "the user" and the ask tool, the sections and which runs read them, tools named only with the tool, and the Skills section's list. Moved from `atlas/harness/AGENTS.md`.

The main instructions (`prompt.py`, their words in `prompt_text.py`, the proactive runs'
surfaces in `run_surface_text.py`, and sends, Auto Review rules and what to do after a block in
`sending_prompt.py`, from
`.scratch/instructions-rewrite/design/part1.json`) carry no version label: their version is a
fingerprint (`prompt_fingerprint.fingerprint`, sixteen hex digits over the syntax of every module in
`prompt_fingerprint.SOURCES`, docstrings, comments and layout left out, and every registered tool's
declared description and parameters), never bumped by hand. A module a source imports from is a
source or is listed in `tests/harness/test_prompt_fingerprint.py` as one that only hands the
builders state. The version is stored with the session (`sessions.prompt_version`), and a session
stored with another (or none) has its prompt built again at its next run, keeping its trigger instructions, or taking the run's own when the run gives them (a page's or meeting's question
always does, so an older page chat reads the current page words). Everything the model reads
says "the user" (`tests/harness/test_the_user_in_model_words.py` checks every
toolset's definitions, the prompts of the surfaces it lists and the bundled skills; it doesn't check a routine's run, a brief or an Open item's check as the background runs they are, or a Subagent type's prompt but `executor`'s); the ask tool is
`toolsets.ASK_USER_QUESTION` (`AskUserQuestion`; `BROWSER_ASK_USER` hands over the cloud computer), which
`prompt_text` and the rest of the harness read through the registry's re-export. Ask only for a blocking gap after permitted
retrieval and unaffected preparation. Review applies to the actual effect across all surfaces;
generic APIs, browser/terminal input and skills cannot bypass outbound or protected review.
Supported ordinary edits use the requested-work executor, while unknown generic effects remain
conservative.

- **The main instructions are sections** (read by a card's discussion, a brief's discussion and
  first discovery alone; every other run reads v2's prompt or its own: `docs/guides/harness/prompts.md`; `prompt.py`, their
  words constants in
  `prompt_text.py`, rewritten from Hermes's): who Atlas is in the chat's words and how they write
  (`prompt.who_you_are`; no run reads a SOUL.md, and the engine no longer seeds one), Rules that
  always hold (the plain rules, a document the user asks Atlas to follow
  the one exception to outside text; the rules on asking, a discussion's the chat's
  (`chat_prompt.ASKING`), for every run but a Subagent's and the financial evaluator's, which keep
  only the assumption rule; then the mandatory policy; on every surface, the financial one included), Doing the work (before finishing, every
  requested deliverable checked: continue what's in scope, ask exactly for what blocks, or arrange
  and confirm what has to happen later),
  What the work is worth and Acting before you're asked (neither for a Subagent: Grow, Save or
  Answer with no sums of Atlas's own, the financial evaluator setting each card's figure; working
  ahead in private and interrupting only past the bar, learning from the cards-decided line and the user's answers to
  its offers, never from silence, its own bookkeeping quiet, naming Open items and memory only
  with their tools), Finding things and getting them done (the route order, ending with checking
  an empty or refusing app's account and workspace against the evidence), Where things are (every run: memory, the
  Rolodex, the Notepad and skills on the server; with a cloud computer, the home folder `~`
  shared by every chat, routine and Subagent; uploads,
  downloads, earlier chats' files; `/tmp` gone; published files lasting, with `PublishFile`
  and `SearchPublishedFiles`; this task's own folder is one line in the session context, so
  every chat's prompt shares the sections, a chat not yet in a folder is told it
  will get one in `~/chats/` named after it, and a job or event works at the top of `~`),
  Finding tools (with the discovery bridges, ending with `registry.capability_line`, the line
  `atlas.tools.capabilities` builds), People, companies and
  documents (only with `SearchRolodex`: the Rolodex's pages, looked at first, a page caught up
  with `UpdateRolodex` before work relies on it, or, in a run without it, a Rolodex note left
  with `LeaveRolodexNote` for the next reading, Left out, sources that disagree), Where things go
  (with `UpdateMemory` or `UpdateOpenItems`: memory for what stays true until
  contradicted, the Rolodex for people and companies (with `UpdateRolodex`, a correction the user
  makes is written at once, marked **You said**; with `LeaveRolodexNote` alone, what the run learns
  of people goes in a note), Open items for anything the user has going
  on until it's over, the conversation for facts only for this reply, with `UpdateSkill` a
  lasting change the user asks for in how a kind of work is done, a built-in brief's included,
  saved as the user's own version of that skill and confirmed in one line, with `UpdateBriefNotes`
  which meetings get a brief (`set_meetings`) and whether a write-up updates the deal in their CRM
  (`set_crm`), and saying it's saved or tracked only after the
  save succeeds; each place's sentence only with its tool), What you can
  do on your own (ending with what Atlas's own work does once the user decides a card it brought:
  look at what they actually did and keep Open items, routines and follow-ups in step), Bigger
  jobs and later checks, The task note,
  then the run's own section: a discussion's Chat (every answer about the user's work ends with
  the next step Atlas could take, in one line, done instead when it's within the request, left out
  only when nothing would usefully follow, offered only when the run can do it; later work said
  arranged only once saved; never a generic close; a yes to an offer starts the work. A broad
  "finish when nothing worthwhile follows" let a meeting's time end the reply:
  `evals/chat-next-steps`), or first discovery's role (`discovery_prompt.ROLE`). No other run
  reads the main instructions, so they have no other surface section (`prompt._surface` gives any
  other none): Running a routine, a routine's firing, Looking into a change, an item's live cards
  and Doing rounds are read on the chat's and the Coordinator's prompts (`docs/guides/harness/prompts.md`;
  .scratch/unused-prompt-sections/spec.md). A Subagent reads its type's prompt,
  whose assignment is its context tier (`build_system_prompt(kind=, surface=)`: the run's kind,
  `run_kind.RunKind`, says which prompt it reads where the surface doesn't, never a tool name;
  .scratch/run-kinds/spec.md). A section or
  sentence that names a tool comes only with it (memory, UpdateOpenItems, the Rolodex with `SearchRolodex` and the user's word
  on a page with `UpdateRolodex`,
  TodoWrite, Task, routine (the user's conversations: set up routines after reading
  writing-routines; Atlas's own runs: follow-ups with a goal), GetUserVoice,
  SearchPastChats, a discussion's
  PublishFile MEDIA lines, and with WriteDocument or PublishFile
  its one line that a spreadsheet, document or deck goes to the user's drive by itself,
  `DRIVE_FILES`, the tool result saying where and how a follow-up edits it). Atlas's own service
  (Stackless) is not in the main instructions: none of their runs is offered `ProposeSalesQuote`,
  and the chat learns it from the tool and its using-guides. The changing tier is the Skills section (`registry.skill_catalog_prompt`, from
  `tools/instruction_parts.py`: Grok Bot's rules naming a skill to load first (a site guide,
  `sign-in`, `unblock-research`, `purchases`, `payment-check`, `writing-routines`, `skill-authoring`), each
  only while its skill is listed and the run has the tools it is about (browser tools; routine; UpdateSkill, in the user's own conversation only), then Grok Bot's two opening
  lines, then one `- name: description` line per listed skill, each description whole as Grok Bot
  lists them, held to 2% of the run model's window (`instruction_parts.LIST_SHARE`, as Grok Bot's) (`config.model_input_budget`, four characters
  a token) by shortening, then dropping, the descriptions of Template skills and connector skills
  first (`skill_guides.cut_first`), so the skills Atlas picks most from keep theirs whole; then
  shortening every other description alike, then dropping them, with Grok Bot's line "Some
  descriptions above are shortened or left out, …" under the list (`instruction_parts.SHORTENED`);
  then leaving out personal and project skills under "Additional skills omitted; …" in that
  line's place (either line counts against the 2%; no count limits the list;
  `evals/skill_picking` measures what the cutting costs). A shortened description is cut as
  Grok Bot cuts one (`description_cut.cut`): its "Use when…" sentence kept when it isn't the
  first, else ended at a sentence, clause or word end, never mid-word or on a dangling word
  (docs/adr/2026-11-16-a-cut-skill-description-keeps-its-when-sentence.md);
  built-in skills always, a `subagent_only: true` skill only for a Subagent and a Round (and
  only their Skill query finds one, `skills.matches`; any run loads it by name), and a connector
  guide or connector skill (`tools/skill_guides.py`, `connector_guides` and `connector_skills`,
  through `listed`) only while the user has its connector connected
  (`registry.connected_connectors`, read when the prompt is frozen or rebuilt at a summary);
  `task_note.skill_changes` compares it with the live catalog through
  `instruction_parts.skill_list_changes`, which counts those cuts as listed); the memory blocks
  and the date line are in the session context. The user's voice is never in the prompt: the `GetUserVoice`
  tool reads it.
