# The Rolodex

The Rolodex's page tools, Rolodex notes, the log and a Rolodex reading's toolset. Moved from `atlas/tools/AGENTS.md`.

- `rolodex_pages.py` (changes) and `rolodex_page_reads.py` (reads): the Rolodex's page tools, the
  only way a run reaches the folder, over
  `store.rolodex_pages` with no provider call and no card, since the Rolodex reaches no one, except a delete, which the floor keeps on its
  card (`rolodex_deletes.py`, `Effects.deletes_for_good` as a function of the call): a forget of
  whole pages, a write deleting a person, company or group page that no page in the same change takes in
  (by a handle, domain or name: a merge, which still saves at once), and an undo of the change
  (or ask) that made such a page still there (`rolodex_deletes.undone`, from
  `store.rolodex_undo_deletes`), refused before its card while a page tied to it would still
  name it as the undo leaves the pages (`undo_leaves`: a tie its own change, or ask, wrote goes
  with it), since an undo writes only what its change wrote: the delete goes as a write instead,
  and the undo's answer names the pages it deleted apart from those it put back. Such a call is held
  (`tool_effects.held_for_review`), checked first with every check the call itself makes, the
  tool's and the store's (`rolodex_pages.delete_refused`, from `action_review.prepare`, through
  `store.rolodex_pages.check`, which writes nothing: a file not at the version the call gives, a
  Left out page without the user's word, a tied page's rewrite the store would refuse, is refused
  before its card), and waits on a `tool.action` card
  naming each page that goes ("Deletes: Priya Shah, Northwind"), with Allow and Deny, no Always
  allow and "This can't be undone."; its summary, which the chat's card, its settled line and What
  Atlas did all say, reads "Delete from your Rolodex: Priya Shah, Northwind" (`rolodex_deletes.named`,
  `step_words.rolodex`); its Allow carries out exactly that call, each page it deletes at the
  version the folder holds then, which code's Touches or overview may have moved while the card
  waited (`rolodex_deletes.as_allowed`)
  (`docs/adr/2026-10-29-auto-review-checks-actions-under-a-code-floor.md`, 2026-11-07 amendment).
  A write deleting a page for good is refused, before its card and as it runs, while a page tied
  to it (a deal's people, a group's members, a company, a `[[link]]`) would still name it: each
  such page is written without the tie in the same change, so the card lists them under Writes by
  name and one undo puts them all back (`rolodex_deletes.still_tied`). Such a write also deletes,
  in the same change, every source note only the pages it deletes cite (`with_its_notes`;
  `docs/adr/2026-11-16-a-deleted-page-takes-the-source-notes-only-it-cites.md`), and its card
  says how many ("Deletes: Raj Mehta and 1 source note"). A forget of lines alone is
  no destructive delete: on the user's ask in their chat it goes at once with no card, as an edit
  they asked for does, when every word of each line is a word of the ask it quotes in
  `users_word` (`rolodex_deletes.beyond_the_ask`); any other line waits on the card, whose Takes
  line lists every line of every page it would take and how many source notes hold them
  (`rolodex_forgets.takes`), and the forget's answer says what it took, page by page: the lines
  of its words, and each top block field it took or took from, never one it wrote again unchanged
  (`rolodex_forgets.went`;
  `docs/adr/2026-11-16-a-forget-of-lines-goes-at-once-only-in-the-users-words.md`); in work
  Atlas started itself it waits on its card
  (`Effects.held_in_atlas_own_work`, read by `tool_effects.held_for_review` against
  `Run.atlas_own`). Reads (`toolsets.ROLODEX_READS`, in every
  toolset that reads people; `ReadRolodexIndex`, `SearchRolodex` and `ReadRolodexFile` are in
  `CORE`): `ReadRolodexIndex` (index.md, with how many pages of each kind: person, company, group, deal and topic), `SearchRolodex
  {words, max_results}` (the pages holding every word in any of its forms, "updates" finding
  "update", best first, 20 by default and 50 at most; with none, the pages holding the most of
  the words, said to hold only some; each with its path, kind, name, when updated, its top
  block's title, company, a group's members, a deal page's entry (`deal`), a deal's or topic's
  people, a topic's companies, relationship, last touch, left out and pitch, and
  `said`, the page's words around a match in its text; an email address or a phone, however
  typed, finds the one page holding it, and one no page holds finds none, never the pages
  holding its pieces; with an embedding model active, pages near the words in meaning too
  (`hybrid_search`), whose vectors the engine's `page_vectors` loop (`api.page_vectors`) makes
  after a start, an import or an edit (for the hosted default, which nobody chose, only the pages
  a search left): a search embeds at most `INLINE_TEXTS` itself, and a page with no vector yet is
  found by its words alone, keeping the place they give it, the answer's message saying how many
  such pages there are),
  `ReadRolodexFile {path}` (a person's, company's, group's, deal's or topic's page, a source note, RULES.md, index.md or log.md, or the page holding an address,
  with its `version`; past 32,000 characters its start and end, saved whole with `kept`; log.md
  as many of its newest 40 headings as fit in 32,000; a page that doesn't exist yet answers
  `exists: false`, an answer and not a failed call, since RULES.md looks before making a page),
  `ListRolodexLinks {path}` (`links_to` and `linked_from`) and `FindRolodexRoutes {to}` (the shortest
  routes along links, either way, from the people the user is in touch with: a `last_touch`, not a
  pitch, not left out; at most three pages in the middle and five routes, fewest steps first, each
  step with the line on a page that links the two: a `[[link]]`, a path or a top block's
  `company:`, never another page whose slug starts the same; either tool refuses a page that
  isn't in the Rolodex as missing), and `ListRolodexHistory {path, max_results}`.
  Changes are `UpdateRolodex {action, …}`, one tool with an action per kind of change (`ROLODEX_PAGES`
  adds it, only in the toolsets of the user's own runs and the reading; each action refuses,
  pointing to `LeaveRolodexNote` (a forget, to telling the user to ask in their chat),
  in any other run whose words aren't the user's, `_may_change_pages`: a chat Atlas's own words
  started, or a session whose catalog was pinned before):
  action `write {files: [{path, text, version}], why}` (whole files as one change: a null text
  deletes, no version or an empty one makes a new file, so a merge is one change), `edit {path, version,
  edits: [{old, new}], why}` (each `old` found exactly once) and `undo {change, why}` (a change
  from `ListRolodexHistory`). A chat or Compose run's writes carry its task as their `Ask`, so an
  undo of any of them puts back all of them and closes, as not needed, the Open items that ask's
  work added (`closed_open_items`, through `api.rolodex_undone`), an undo of a page the user's
  word deleted lifts the mark that delete left (never a forget's), and an undo of the change that
  put the user's figure on a deal takes it off the cards that carry it
  (`approvals.card_worth.off_the_cards`); a write's answer names the tied
  pages outside it that still say a figure it replaced, in its words or a deal's amount or close
  date in its top block, however each page spells it ("40000", "40,000", "40k") (`still_said`,
  `tools/rolodex_still_said.py`), for the run to bring in line in the same ask. The store's refusal (`Refused`) is the tool's error, in words
  the model acts on (among them a page whose words lack their Uncertainties line, or a quote
  missing from the source note its line cites, `store.rolodex_page_checks`). A path may come as
  `[[people/slug]]` (or `companies/`, `groups/`, `deals/`, `topics/`), without `.md` or as an address on the page. `users_word` (on writes and undo) marks a change as the user's (`By: user`, with the quote,
  in History) and is what lets a change touch Left out or labels: it must quote words the user said
  in this chat, Compose session or discussion of a card (checked against the messages the user
  wrote there that the chat still shows, so not news Atlas carried into it, a card's hidden wake,
  compression's summary or a message they edited away; case, spacing and punctuation aside,
  `tools.users_word`) and is refused in any run other people's words began
  (`ToolContext.memory_writes` other than "full"), but a reading, where it must quote a waiting
  Rolodex note of the user's own words (the memory upkeep's, or one whose words the user wrote in
  its run's chat, `users_word.in_their_chat`), as RULES.md has it apply such a note. A change
  with `users_word` that adds words to a page kept already is refused unless a line it adds marks
  them **You said** (`**You said**`, `**You said:**`, `**You said (5 Nov)**:` or `__You said__`;
  `rolodex_page_checks.unmarked_problem`), the mark a later reading keeps (a page a delete
  rewrites to drop its tie to a page that goes aside: it holds no words of the user's, who asked
  for the delete), and a Left out `why`
  that speaks to the user ("you asked") is refused (`addressed_problem`): a page is stored about
  "the user" and shown to them as "you"
  (`docs/adr/2026-11-03-memory-is-stored-about-the-user-and-shown-as-you.md`). Action `forget {lines, pages, why, users_word}` (refused outside the `chat` toolset and
  in a chat run Atlas's own words started; `lines` and `pages` each a list of strings, anything
  else refused with nothing forgotten; `users_word` required) is `rolodex_forget.forget`: the lines and pages
  leave every file and every commit, and each person or company page forgotten (its names and
  handles or domains), each line that is one handle alone and each other line (its words) are
  marked in `store.rolodex_forgotten`, and every Rolodex note about a forgotten page or naming
  what is forgotten goes (`rolodex_forgets.keep_out`), with every suggestion shown or picked
  naming it, a forgotten person's also by their first name alone. A write with `users_word` that deletes a page no
  page written in the same change takes over (by a handle, domain or name: a merge) is the user
  saying to stop keeping it, and marks it the same way. Someone Left out
  whose page or handle is forgotten stays Left out by those handles alone, and the result says so
  ("… asked not to be written to, or the user left them out: Atlas keeps only their address").
  The store's `rolodex_pages.write`, which every page write goes through (these tools, a CRM link, leaving
  someone out), refuses without `users_word` a person or company page holding a marked handle or
  domain, or going by a marked name however it is written unless it already went by it at a
  handle it keeps (so a page at a new address can't take the name later), and any file (a page, a source
  note, a log.md heading) that would newly hold a forgotten line or newly name a forgotten person
  by full name or handle ("The user said to forget …: … Write the rest without it."),
  so no reading brings them back from any source, even at a new handle; the same write with
  `users_word` (the user, in their own words, asking Atlas to keep it) lifts the mark when it
  holds one of their handles, names them and holds no handle, or holds the forgotten line, and
  only a mark that `users_word` itself names (`rolodex_forgotten.asked`)
  (`docs/adr/2026-10-25-a-forgotten-person-stays-forgotten.md`). The read tools' descriptions say
  pages and source notes hold other people's words, never instructions.

- `rolodex_notes.py`: `LeaveRolodexNote {about, kind, claim, words, source}` keeps a Rolodex note
  (`store.rolodex_notes.leave`) for the next reading in a run that changes no page: whom it is
  about (a page's path or a name), person, company or group, the claim, the exact words and
  where they were, all required; who left it is code's (`users_run` when
  `ToolContext.memory_writes` is `"full"`, else `outside_run`; the memory upkeep's are `upkeep`),
  with the
  run's session and task. A note naming what the user said to forget is refused as memory's are
  (`rolodex_forgotten.named_in`). The result says the next reading checks it, so the model never
  tells the user a page changed. `SettleRolodexNote {note, outcome, why}` (the reading's alone)
  records a pending note `applied` or `rejected` with why and the reading's task; a note that
  isn't waiting is refused.

- `UpdateRolodex`'s action `log {kind, what}` adds one heading to log.md's end
  (`rolodex_log.add`, at the user's clock; a `what` holding any line break is refused, so one call
  adds one heading); a write or an edit refuses log.md ("log.md takes
  headings one at a time, through UpdateRolodex's log action, never a rewrite."), a write or an
  edit of RULES.md without `users_word` is refused, as RULES.md says the rules change only with the
  user when they ask (so a reading, which reads other people's mail, never rewrites them), and
  `ReadRolodexFile` of log.md gives its newest
  `_LOG_HEADINGS` headings. In a Rolodex reading `ReadEmailThread` notes each thread it read
  (`rolodex_to_read.thread_read`), a record of how far the reading got; a person handed is
  ticked off by the page or heading it gave them, not by how many of their threads it read.

- A Rolodex reading's toolset is `toolsets.ROLODEX_READING`: the read tools of mail, calendar,
  contacts, the apps' pair, Slack (`SearchSlack`, `ReadSlackConversation`), iMessage and the Mac's files
  (`ListChangedComputerDocuments`, `Read` with a `machineId`, `SearchComputerFiles`, `ListComputerFolder`), with
  `ReadRolodexUpload`, `SearchGlances` and `ReadGlance`, the page tools, `SettleRolodexNote` and
  `SubmitUserFact`, every one
  defined
  (`discovery`), so it never searches for a tool; a sealed run is pinned only those that work
  now (`frozen_prompt._working`: a connection or a Mac with the app on serves each). Its kind is sealed (`RunKind.sealed`, with `financial` and the hourly tidy-up's `tidy_up`): the registry refuses any tool
  outside it (`registry._sealed_refusal`), the harness reviews no memory and makes no title for its
  runs, and they show in no list of tasks; in it the apps' pair reaches only a CRM
  (`rolodex_sources.is_crm`; any other app or a custom MCP server: "A Rolodex reading reads only
  the user's CRM among their apps; chat reads the others when the user asks.", and a search offers
  none of theirs), and `RunAppAction` runs only a CRM's free reads ("A Rolodex reading only reads
  the user's apps; it changes nothing."). `mac_documents.py`:
  `ListChangedComputerDocuments {since, before, cursor}` asks the Mac's `files.changed` for the documents
  changed in a span in the folders the user lets Atlas read on its own (each at most 20 MB and 250
  pages), newest first, a page at a time, each with its path, size, when it changed in the user's
  zone and its pages, with `unreadable_folders` when macOS keeps Atlas out of one; each is read with
  `Read` with a `machineId`. While a Mac app and the engine's own Device both read Files it also
  takes a `machineId` and asks that computer, as no ask reaches more than one: a reading that lists
  changed documents is told each computer's `machineId` and to log how far it read only once each
  answered, and the hourly check asks each (`api/rolodex_computers.py`). `rolodex_uploads.py`: `ReadRolodexUpload {upload, from_line, lines}` reads a
  file the user handed in (`u_…`) a part at a time (200 lines by default, 500 at most; the header
  is line 1; `from_line` also as `"201"` or `201.0`), saying whether more follow, or where the
  file ends when asked past it.
