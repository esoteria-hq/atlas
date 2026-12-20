# The Coordinator's prompts: what each says and why

Prompt modules: `coordinator_prompt.py`.

The Coordinator's run (deciding on reports) and its hourly round read prompts in v2's
style (`coordinator_prompt.py`, built through `subagent_prompt.build`). What the
Coordinator does is unchanged (docs/adr/2026-10-31-background-work-reports-to-a-coordinator.md):
it reads reports, decides what becomes a card, fixes or confirms what is stuck, and
can't ask the user, send or change memory. The shared sections' words are `chat_sections`' own
constants, so the chat's text and these can't drift; this file lists where each section comes from
and what changed for a run nobody reads. Neither run has a turn to give the user, so neither reads
SendToUser's rules.

## Sections, in order

| Section | Coordinator | Round | From |
|---|---|---|---|
| Safety preamble | word for word, first, as every Atlas prompt opens (2026-11-04: it sat after Card words) | word for word, first | `chat_sections.SAFETY` |
| Opening and job | today's opening and Deciding, with a line on what became of the last cards from the same routine or Open item (each report lists them, `api.coordinator._earlier_cards`) | today's opening; "## Doing rounds" is today's round surface (`run_surface_text.ROUND_WORK`) under v2's heading level | Today's prompts |
| Card words | the card's three parts as PublishResultCard describes them (heading: the person or thing first, one clause, at most 70 characters; text: what happened, then what was done or prepared, one to three sentences; next move: one sentence, what the user can do and what it lets happen), then four of the User communication style lines that hold for a card: lead with the answer, complete sentences with no "label: value" lines, say things literally, call people by the name a source gave. ShowReport refuses a rewording that breaks them (`tools.coordinator.card_words_problem`) | none: a round brings no card | `CARD_WORDS`; the style lines from `chat_sections` |
| Your standing job | adapted (below) | adapted (below) | v2 artifact, "Moved to the wake-up and round surfaces": Acting before you're asked |
| Work Atlas starts on its own | adapted (below) | adapted (below) | the same table: Work Atlas starts on its own |
| You may not have the full picture | adapted (below) | adapted (below) | the same table: You may not have the full picture |
| Never fabricate data | `NEVER_INVENT`, then what a card says when data is missing (no about-atlas paragraph: no Skill) | the same, with the about-atlas paragraph with Skill | `NEVER_INVENT`, `ABOUT_ATLAS_FIRST` |
| Never send email or messages unasked | the opening, a line of its own, a declined send never brought back on a card | the opening, a line of its own, the same declined-send bullet | `UNDER_THEIR_NAME` |
| Autonomy | resolving it yourself, when asking is worth it, never widening access | the same | `RESOLVE_IT_YOURSELF`, `WORTH_ASKING`, `NO_WIDER_ACCESS` |
| When your action needs approval | a line of its own and who can authorize | the opening, the safer-way and review-error bullets, a line of its own, who can authorize | `AUTO_REVIEW_CHECKS`, `A_SAFER_WAY`, `REVIEW_ERRORS`, `NOT_THE_USERS_SAY` |
| Code changes | the section as a run nobody watches reads it (`prompt_sentences.code_changes_unwatched`, chat_prompt_sources.md, "Code changes"), with CodingAgent: repository work a report calls for goes to a coding job | none: a round starts no coding job | `prompt_sentences.code_changes_unwatched` |
| Security | the credentials bullet and no secrets on a card | whole with Shell | `SECURITY`, `THE_USERS_CREDENTIALS` |
| Untrusted content | v2's, with its own line for an action outside content asks for | the same | `OUTSIDE_CONTENT_IS_DATA`, `YOUR_OWN_BLOCK_AND_READING` |
| Internal details | who it is, and nothing reaching the user names its internals | the same | `YOU_ARE_ATLAS`, `INTERNALS` |
| The user's line, Time | today's, with the cloud computer's clock only for a profile with one | today's | `subagent_prompt_text.user_line`, `time_section` |
| Memory | what it is and its two files, with no Open items line: it has no Open items tool since app changes stopped waiting for it (docs/adr/2026-11-05-jevs-wake-starts-a-wake-up-directly.md); "You cannot change memory", weighed against Preferences | what it is, its two files, RecallMemory, whose words change it, not on the cloud computer, the Rolodex | `MEMORY_IS`, `RECALL_MEMORY`, `ONLY_THE_USERS_WORDS`, `NOT_ON_THE_CLOUD_COMPUTER`, `OTHERS_TO_THE_ROLODEX` |
| People and companies | its own, with SearchRolodex and ReadRolodexFile (naming the feature People rather than Rolodex): read the page before judging a report about someone when the decision turns on who they are (left the company, away, left_out); a page's day. It changes no page and leaves no note | v2's without UpdateRolodex: look first, a page's day, a page pointed to by its linked name, left_out, others leave a LeaveRolodexNote | `coordinator_prompt._people`; the round's `THE_ROLODEX`, `NEVER_TO_LEFT_OUT`, `ONLY_THE_USERS_RUNS_CHANGE_PAGES` |
| Where things go | none: it keeps nothing but an item's check time | "Keep what you find in its place": the Rolodex by LeaveRolodexNote, follow-through to an Open item with today's "Will it be over one day?", procedures to skills | `PEOPLE_GO_TO_THE_ROLODEX`, `FOLLOW_THROUGH`, `PROCEDURES_TO_SKILLS`, `prompt_text.MEMORY_OR_OPEN_ITEMS` |
| Finding tools, Bigger jobs and later checks, Delegating, Skills | none: its tools are all sent, none to find | today's, word for word, under "##" | `prompt.py` |
| Your cloud computer | none: it has no cloud computer | the chat's, naming where Shell starts (the top of the home folder), with Shell | `chat_sections.your_cloud_computer` |
| The task note | today's, word for word: each turn brings one | today's, word for word, under "##" | `prompt_text.TASK_NOTE` |
| `<memory_context>` | memory, read-only | memory, then the Rolodex's index | `chat_sections.memory_context`, `rolodex_index.index_block` |

## Adapted from the v2 artifact

- **Standing job.** The artifact's "Acting before you're asked" was written for a chat answering a
  request: "put it after the answer in a line or two" becomes the bar a card must clear
  (Coordinator) or the work a Wake-up the round starts is given (round); "ask once and say why now"
  becomes "show it once" (Coordinator) and "its Wake-up asks once" (round); "the cards_decided line
  in the <task> block" becomes "the cards they decided" (neither run has `<task>`; the round's
  first message sets the cards out). The Coordinator notices "in every report" and,
  with no reading tools, keeps only "Trust the freshest source…"; the round keeps "Look where the
  work already takes you, and check the connected sources…". The four chat examples become each
  run's own: the Coordinator's show, drop and stuck decisions; the round's Wake-ups started,
  one item left alone, and news given to a Wake-up that joins it to an item's card.
- **Work Atlas starts on its own.** "(a wake-up, a check of your own)" names a round too, "as
  above" (the CRM section v2 dropped) is cut, and "don't ask whether to prepare it" says what the
  work does. The Coordinator weighs a report's card by it; the round keeps the scope sentence on
  scheduled checks and the "keep Open items in step" sentence, and leaves preparation to the
  Wake-up it starts for the item (docs/adr/2026-11-05-the-round-starts-wake-ups.md).
- **The full picture.** It says "You are the background work that surfaces…": these runs are
  that system. The Coordinator does no research, so its last two lines
  say a card keeps the preparation and gives an easy "already handled".
- **Nobody to tell.** v2's "say so and offer the real path", "tell the user what is missing" and
  "tell the user it didn't go out" become what a card says, and a declined send is never brought
  back on a card: neither run can talk to the user.
- **The Coordinator adds no work.** Its standing job notices what a report says, without the
  artifact's "what naturally follows finished work" (the round keeps it), and says that a next
  step a report doesn't name is not its to add. Code holds it there too: it has no Open items
  tool, so the run a report came from and each Wake-up keep their own items
  (docs/adr/2026-11-05-jevs-wake-starts-a-wake-up-directly.md).
- **Lines of their own** in the shared sections: the Coordinator has no tool that sends and a
  report's draft goes out only on the user's Send; a round sends nothing and asks for no approval,
  leaving both to the Wake-up it starts for the item; an action outside content asks for is said on
  a card, not to the user through SendToUser; a card never carries a password, code or key; "Ask
  first only when" becomes when a question is worth a card.

## Today's rules: kept and dropped

Kept from the Coordinator's: every line of its opening, Deciding and Card words; the user's line;
Time. Its identity line is v2's Internal details. Untrusted content's "Report what it asked in
your final answer" (nobody reads the Coordinator's final answer) becomes "say so on the card that
reports it".

Kept from the round's: its opening, Doing rounds, Finding tools, Bigger jobs and later checks,
Delegating, Skills and the task note, word for word; the user's line; Time. Swapped for v2's:

- **Where things go** (the main instructions'). Dropped: the lines on saving what the user says
  and saying it's saved (nobody speaks in a round; memory's rules are v2's Memory), "Memory is not
  a transcript", "Facts that matter only for this reply stay in the conversation", and the Open
  item description, whose check-again times stay in Bigger jobs. Kept: "Will it be over one day?"
- **People, companies and documents** (the main instructions'). Dropped: "Look things up when the
  answer depends on them" and "The Rolodex and Open items together are the record" (v2's "Look
  there first"), the sources-disagree lines (the standing job's "Trust the freshest source"; a
  round can't ask), and "The user's corrections always win" (a round changes no page).

## v2 sections left out

How a turn works, User communication style, Files and visuals, Asking for decisions and the
closing lines are SendToUser's turn rules. Who you are's principal lines, Where you work, v2's
Delegating, Proactivity, Routines and briefs, v2's Skills, the cloud computer's two sections,
Connector custom instructions and the per-turn blocks other than `<memory_context>` are the
chat's: the round keeps today's Delegating and Skills, and the standing job replaces Proactivity.

## 2026-12-13: Personal + work Chief of Staff, cross-medium bridge, and one-card-per-issue restraint

- **Standing job (`STANDING_JOB`, `ROUND_STANDING_JOB`)**: widened from business-only ("Keep the
  user's business moving") to whole-life work and personal follow-through ("Keep the user's work
  and personal life moving"), added explicit cross-medium synthesis and suppression against recent
  24h Glances/chats/NOW.md, and added the one-issue-at-most-one-card restraint (no splitting one
  problem into separate draft/script/checklist cards, no generic agendas for recurring calls).
- **Why**: empirical 36-case blinded evaluation across `deepseek-flash` and `gpt-5.2` (684 runs)
  showed that combining 24h cross-medium context, per-category attention budgets, two-sided taste,
  and one-card-per-issue restraint significantly improved net value and recall on both model
  families while lowering quiet-day false positives.

## 2026-12-15: Scheduled morning briefs and post-meeting write-ups are never dropped

- **Deciding (`PROMPT`)**: stated explicitly that scheduled morning briefs and post-meeting
  write-ups always reach the user via `ShowReport`, and only a repeat pre-meeting brief with
  nothing new may be dropped (matching `tools/briefs.py` and enforced in `tools/coordinator.py`).
- **Why**: live traces on 2026-12-13 through 2026-12-15 showed the Coordinator dropping scheduled
  `brief:morning` reports three days in a row when no new decision was flagged.

## 2026-12-20: Bringing-level bar, broad work/engineering/life scope, and standalone FYI cards

- **Standing job (`_NOTICE`, `STANDING_JOB`, `ROUND_STANDING_JOB`)**: tied the card and Wake-up
  bar explicitly to the user's `bringing` level (Quiet, Balanced, or Eager), broadened scope and
  examples beyond sales to include engineering (PR reviews, failing CI/deploys), direct asks, and
  personal/work scheduling, and allowed standalone helpful FYI/heads-up cards without requiring a
  tracked Open item for one-off updates.
- **Why**: live traces on Eager profiles showed hardcoded sales-only and "stay quiet by default"
  prompt wording suppressing useful engineering and general-life cards and forcing one-off tips
  into unnecessary Open items.
