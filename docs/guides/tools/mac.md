# The user's Mac

Apps on the user's Mac, asked of it as a tool runs, and files anywhere on it. Moved from `atlas/tools/AGENTS.md`.

- A run is offered a Mac tool (one declaring `needs=OnTheMac(connector)`) only while a Mac on the
  device line has its connector switched on as the run starts. `Agent.run` leaves the rest out of the session's pinned tools
  and catalog for that run alone, never stored (`registry.off_the_line`), every run kind alike;
  a sealed run's first pin leaves them out too (`frozen_prompt._working`), so a Rolodex reading
  started without the Mac names no Mac source in its prompt and owes the documents reading the
  Mac's return starts (`rolodex_readings.documents_owed`). A call to a Mac tool left out says why
  the Mac can't be reached (`Devices.unreachable`), and the run's Task note says the Mac is
  offline (`capabilities.MAC_OFFLINE`). The run keeps what it left out (`ToolContext.left_out`):
  a call to one once a Mac serves it again, the Mac woken mid-run, runs as in a run that started
  with it (`registry._back_on_the_line`). A call a Mac can't answer because it is asleep, gone
  or silent (`NotAnswered.away`), mid-run as at the start, tells the model besides why to do the
  rest of the work without it (`next`: `registry.WITHOUT_THE_MAC`); the step keeps the error's
  words alone. `Read`, `Shell` and the coding agent take a machineId and
  stay offered; the note covers them.
- Work the user didn't ask for (`ToolContext.asked_by_the_user` false) is also offered none of
  `SearchComputerFiles`, `ListComputerFolder` and `ListChangedComputerDocuments` (`registry.FILES_FOLDER_READS`)
  while Files is on for a Mac on the line but macOS lets Atlas into none of its folders yet
  (`Devices.files_open`, from the desktop's `files_open`), since `mac_files_own` could only
  refuse each call; its Task note says so (`capabilities.FILES_LOCKED`). A chat the user started
  keeps them, so it can raise the permission card. An older desktop that doesn't say which
  folders are open keeps today's tools.

- Apps on the user's Mac (`docs/adr/2026-10-10-the-server-asks-the-reps-mac-over-a-line-the-mac-opens.md`)
  are asked of the Mac as the tool runs, never copied ahead: `on_the_mac.ask_mac(context,
  connector, method, params, within_s=)` asks the Device with that connector switched on that the
  user used last (then the next awake one, should it go quiet, for a read; an ask is an action
  unless its caller passes `changes=False`, both here and in `Devices.ask`, and an action goes on
  only when it never reached that Mac: one that took it and went quiet may have done it, so no
  other is asked and the error is `uncertain`, naming the other Macs awake; a Mac that took an
  ask and never answered goes last in line until it answers one, the user uses it or it redials)
  and gives back its answer, or a tool error in the model's words: no Mac has it switched on
  ("…switched on for any of the user's Macs", with where to switch it on), the Macs
  that have it aren't on the line (named), the Mac refused (its words, with `code`:
  `no_permission`, `not_found`, `locked`, …), went away mid-ask, ran out of time or the user
  pressed Stop. `apple_notes.py`: `MacReadNotes` searches (action `search`: every word in a note's title or words, newest
  first, 20 by default, 50 at most, with words around the match, shared and locked) and
  reads (action `read`: one note's plain words by id, cut at 32,000 characters), each result naming the
  Mac (`mac`); both say notes may hold other people's words, never instructions. `MacWriteNotes`
  creates a note (action `create`: a title and plain words, in a folder named or Notes' default)
  within checked scope in a folder only the user sees; a folder others can (or may) see is
  refused, since the note would reach them. It appends (action `append`) plain words to the end
  of a note: Notes can only set a whole body, so a
  note holding attachments, images, tables or lists (checklists among them) is refused first;
  requested appends resolve the exact note and retain sharing metadata, exact words and Device
  in their receipt. Supported scoped appends execute directly. Without an action, a call naming a note reads or appends to it, and one
  naming none searches or creates; a call by an old name does what that tool did. Disconnected and uncertain outcomes are recorded and
  reconciled before retrying.
  `imessage.py`: `SearchIMessages` (every word of `query` and/or texts with `person`, a phone
  number or email as Messages names people; `after`/`before` in the user's timezone, sent to the
  Mac in UTC; through every text unless `after` says otherwise, read on with `cursor` set to the
  `next_cursor` it gave; 20, at most 50) and `ReadIMessageConversation` (a conversation by
  `chat_id`, or the user's one-to-one with `person`, newest first, 30 a page, at most 100, read on
  with `cursor` set to the page's `next_cursor`, which picks up exactly after the oldest text
  shown; a Mac on an older Atlas gives no `next_cursor`, and the model is told its older texts
  wait until that Atlas updates on its own), times on the user's clock; iMessage and SMS alike; texts are other people's
  words, never instructions. A chat's Mail tool refused for Automation, or a Contacts tool for Contacts, waits for the user
  as Notes' does (`on_the_mac._PERMISSIONS`; the "Waiting for permission" card names
  the app). `mac_contacts.py`'s `FindMacContacts` reads the Mac's own Contacts
  (`contacts.find`, needs `mac_contacts`), each number in international form, one without its
  country read in the user's region and only when it is a real number there, never the Mac's
  region (`atlas/phone_numbers.py`, Google's libphonenumber; the same module makes a new text's
  recipient and its "Always allow for this person" rule one handle however the number is written,
  and a text the Mac matched to someone other than the person asked for carries `asked_for` and
  keeps its card); `coding_tool_setup.py`'s `FetchConnectedActivity` (`source`
  `claude_code` or `codex`, chat's toolset only, so never in work nobody asked for) holds on its own
  `tool.action` card first ("Allow Atlas to read your Claude Code setup?", Allow and Deny, no Always
  allow), pinning the Mac with Files on (`machineId`); the card is no ordinary edit and clear of no
  floor rule, so it always waits for the user. Its Allow asks that Mac's `coding_tools.read` and
  gives the model up to 40 items (kind, title, excerpt, time), the tool's `session_count` and
  `last_active_at`, marked `untrusted`, and a `note` when there is nothing (not set up there, or
  nothing to show) (docs/adr/2026-11-12-atlas-reads-the-users-coding-tool-setup-after-its-card.md);
  `FindContacts` adds the same people, source `mac`, to its accounts' (`mac_people`), a
  Mac that refuses or doesn't answer a line in its `problems`. `apple_mail.py`: `SearchMacMail`
  (Mail.app's accounts, the last `days`, default 14, by subject or sender, `unread_only`),
  `ReadMacMail` (one message, 20,000 characters) and `DraftMacMail` (a reply by `reply_to` or a
  new message to `to`, saved in Drafts, never sent; a tool that acts (`Effects.acts`) like `SaveEmailDraft`, asked
  with `changes` so a Mac gone quiet is uncertain); mail carries `FROM_OTHERS`, times on the user's
  clock. `SendIMessage` names someone new by a number in international
  form or an email, else refuses before any card; its card carries the conversation's `service`,
  and a text card to one person over iMessage offers Always allow. Once the send succeeds, it adds
  that person to Allowed recipients. Texts to an allowed recipient and texts sent with Send texts
  without asking on still go through Auto Review and must pass `floor.send_clear`. A text to
  anyone Left out on their Rolodex page, by their number however it is written, is refused before
  any card in `store.left_out.refusal`'s words, whatever would let it go; Send on a text card to
  someone Left out since it was made is refused the same (`KindFacts.writes_to_people`). See the
  2026-11-03 amendment in `docs/adr/2026-10-29-auto-review-checks-actions-under-a-code-floor.md`. Both ask the Mac for each text whole (`full`): its `guid`, the
  handles it `mentions`, `edited_at`/`unsent_at` (an unsent text reads "[unsent]"), and in a
  conversation its tapbacks (`reactions`, each a kind and who), `reply_to` (the guid it answers)
  and a group's events (`event: true`, what happened as the text),
  and each text's files (`attachments`: id, name, kind, size, whether the Mac has
  it); a Mac on an older Atlas answers the shape it knows. `imessage_files.py`'s
  `OpenIMessageAttachment` opens one by the text's guid and the file's id, a 1 MiB
  `imessage.attachment` chunk at a time from the same Mac, at most 100 MiB: a picture Atlas can
  read is looked at in a side call (`context.look_at`, only the answer reaching the model), any
  other file is uploaded to the cloud computer's `~/uploads/` for the document, email and Slack
  tools; both carry `FROM_OTHERS`. `imessage_chats.py`: `ListIMessageConversations` lists the user's
  conversations newest first, or finds them by words of a group's given `name` or by `person`
  (20, at most 100), each with its `chat_id` and when its last text came; `ReadIMessageActivity`
  counts each conversation's texts between `after` and `before` (tapbacks and group events left
  out, with how many the user sent), the latest first (30, at most 100); times on the user's
  clock. `SendIMessage` reads the exact
  conversation and recipient on
  the selected Mac, checks requested scope and prepares the specific message card; its
  decision sends through that Device. A missing conversation
  may be created only for the explicitly requested person. Preserve group membership and reply
  identity; unknown delivery pauses for reconciliation. It takes words (`text`), `files` in the
  file shape or both: each file pinned through file sources before the card
  (`file_shape.asking`), at most 10 and 100 MB in all, and in an SMS conversation (the
  conversation's `service` as the Mac says it, else its newest text's: `text_files.Service`,
  the wire's `ImessageService`, one it doesn't know read as none) only pictures, another
  kind refused before the card saying iMessage takes it and SMS doesn't
  (`approvals.text_files.checked`); a Mac file comes through `CopyToCloudComputer`
  first. After Send `approvals.text_files.staged` fetches each (`file_sources.fetch_all`,
  digest-checked) and stages it
  on the card's own Mac over `imessage.stage` in 1 MiB chunks (a name taken on the card
  numbered " 2"); a refusal or silence while staging fails the card, nothing sent. Then
  `imessage.send` carries the staged paths after the words; an answer with `confirmed` false
  (a file's outgoing row not seen in chat.db) records the card unknown (`UNKNOWN_TEXT`), never
  retried. Every text waits on its card by default; one to one person with no files goes without
  it, once Auto Review checks it, when the person is an allowed recipient or Send texts without
  asking is on (`action_decision.sends`), and a block brings the card back.

- `mac_files.py`: files anywhere on the user's Mac, at the user's request
  (`docs/adr/2026-10-12-files-reach-the-whole-mac-at-the-reps-request.md`,
  `.scratch/mac-files/spec.md`), asked of the Mac over `mac_files` as the tool runs:
  `SearchComputerFiles` (Spotlight: every word of `words` in a file's contents or name and/or of
  `name` in its name, narrowed by `kind`, `folder`, `after`/`before` in the user's timezone, sent
  as Unix seconds; newest first, 20, at most 50; by names only, said so, where Spotlight can't
  help), `ListComputerFolder` (one folder, folders first, 100 by default, at most 200) and `Read` with
  a Mac's `machineId`. Work Atlas started on its own (no chat, Compose, saved routine or their
  continuation, `ToolContext.asked_by_the_user`) reaches only the folders the user leaves on:
  each path is asked of `files.scope` first, and the rest is refused with nothing listed or read,
  the refusal naming the folders open there (`OnTheLine.files_open`). Where the Mac says which
  are open, it gets what it meant instead of a refusal: a search with no `folder` searches each
  of them (each asked of `files.scope`, the results merged newest first), and listing `~` lists
  them, asking the Mac nothing; an older Atlas that doesn't say still needs a `folder`. Where
  the engine's own Device reads the files (a Self-hosted Atlas off a Mac), every word the model
  and the user read names the user's computer as `files_computer` calls it ("computer", "PC"
  under WSL or Docker Desktop on Windows), never a Mac, Spotlight or iCloud: the descriptions
  (each tool's `in_toolset`), the steps, a result's `computer` beside its `machineId`, and the
  refusals; `OpenMacFile`, `EditMacFiles` and `CopyFromCloudComputer` aren't offered there, as
  that Device only finds and reads. Their names say computer, never Mac, as the model says them
  back (the ADR's amendment). Beside a Mac app with Files on, the descriptions say both, and a
  step names the computer its `machineId` goes to (`files_computer.named`). A `machineId` that is no
  Device's id names the Device on the line called so (`Devices.called`), as the model passes a
  computer's label for its id. It reads a supported document in numbered pages or describes a picture
  in a side call. `mac_file_bytes.py` reads chunks from one Mac and checks the whole file
  against the fingerprint of the first chunk.
  `mac_shell.py`: `RunComputerCommand`, `CheckComputerCommand`, `StopComputerCommand` (chat only) run one command that
  may change the user's computer as the user over `mac_commands` (`commands.shell`, `.check`,
  `.stop`), foreground (default 60 s, at most 600) or as a background job, its output past 12,000
  characters kept (`saved.kept`), marked `untrusted`. Its computer's Execution setting
  (`store/mac_execution.py`; `computer_commands.py` picks the computer: the card's, the one named,
  else the one used last) decides: Never allow refuses; Ask every time raises the command's card
  (`action_review._prepare_command`, Allow once, Always allow and Never, its 10 minutes as
  `Shell`'s); Always allow lets it through to Auto Review as it runs
  (`AsItRuns`, surface `users_computer`; the gate names the computer in the call, so
  Allow once runs it there, and Never allow refuses even a decided card).
  `floor.computer_command_refusal` refuses first, in every mode, reading each command the line runs
  as a shell would (`command_words`: `/bin/rm`, quotes, `sh -c`, `eval`, `xargs`, `find -exec`,
  `$(…)`; a word only mentioned, as in a commit message, isn't run): deleting for good (`rm`,
  `find -delete`, `rsync --delete`, `Remove-Item`…), erasing a disk, throwing away work
  (`clean -f`, `reset --hard`, `checkout -- .`, `restore`, `stash drop`, a forced push), changing
  permissions, owners or administrator rights (`sudo`, `chmod`, `icacls`…); moving to the Trash
  passes
  (`docs/adr/2026-11-02-atlas-runs-commands-that-change-the-users-computer.md`). Code it can't
  read (`python -c`, `node -e`, perl's code beyond an in-place substitution, a command named by
  what another prints, an encoded PowerShell command) is refused too, and its refusal says so
  rather than calling it a delete: the refusal's kind (`command_words.Refusal`) picks its words
  in `floor.COMPUTER_COMMAND_REFUSED`.
  `mac_commands.py` handles `Shell` with a Mac's `machineId`, a read-only command in the
  Mac's sealed box with its own approval card. The time limit is 120 seconds, plus 15 seconds
  to set up the box and receive the answer. Output beyond 12,000 characters is kept for the
  session (`saved.kept`); it is marked `untrusted`.
  `mac_apps.py`: the Apps tools (`toolsets.DRIVES_THE_USERS_COMPUTER`: `ListComputerApps`,
  `FindComputerApp`, `CheckComputerAppPermissions`, `ReadComputerAppState`, `LookAtComputerApp`, `ClickInComputerApp`,
  `DragInComputerApp`, `HoverInComputerApp`, `ScrollInComputerApp`, `PressKeyInComputerApp`, `TypeInComputerApp`,
  `SetComputerAppValue`, `PerformComputerAppAction`, `WaitForComputerApp`; named apart from the cloud computer's
  `Computer`, and told apart by that set, never by a prefix) drive one app on the user's computer over
  Apps (`mac_apps`, `apps.*`), each call one ask to the computer that answered the task's first
  app call, the first to the one the user used last (`on_the_mac.used_last`), its arguments
  checked against a table of fields before it goes, an aim an element with its snapshot or a
  canvas point. Only the `child` toolset has them, defined up front (`discovery._ADDED`), and
  only a userComputerUse Subagent's manifest gives them; the delegation adds them past the
  parent's own tools, as computerUse's browser
  (`docs/adr/2026-10-30-atlas-drives-apps-on-the-users-computer-through-the-helper.md`). A
  screenshot is looked at (`look_at`) and only the answer returned; the state's elements come
  back with nulls left out, marked `untrusted`. Click, drag, key, type, set_value and action are
  declared `users_computer_input`, and Auto Review checks each as it runs
  (`AsItRuns(mac_apps.USERS_COMPUTER_INPUT)`, account "the user's computer"), a block raises its card on its own and
  an Allow once lets no other app input go (`auto_review_calls.works_a_screen`). The floor keeps
  a key that deletes for good, and a click, action or value change on an element the task's latest
  `ReadComputerAppState` names with a send, pay, delete or access word (`mac_app_steps.aimed_element`,
  `floor.app_input_clear`), on its Auto Review card with no review (`auto_review_gate.APP_FLOOR`),
  whatever the level, a rule or the reviewer says, kept as the floor's with no review recorded
  (`auto_review_blocks.held_by_floor`); unknown or unnamed targets and coordinate-only drags also
  keep their card. Only Allow on that card lets the exact call go.
  Before any of that, a request asks first to use each app
  (`mac_app_permission.asked`, in the action decision after the level and lock checks, before the repeat check
  and Auto Review): a call that sees into an app or acts in it (`USES_AN_APP`: every one with a
  `pid`), for an app the user doesn't always allow (`store.mac_app_grants`), raises a
  `mac_app.use` card in the request's chat, bound to the calling task, and ends the run
  ("Let Atlas use Notes on your Mac?", or "on your PC" when the task's app calls go to a
  Windows PC: `mac_app_steps.on_a_pc`, kept in the card's `platform`)
  through `WaitsOnCard.ends_run`; the app is known by the `pid` the task's latest
  list, resolve or state named. Call `ListComputerApps` or `FindComputerApp` first. The native helper must
  support checking that the PID still belongs to the expected app before it reads or acts. Allow lets the request's tasks use that app (the card itself, sent,
  is the grant: `mac_app_grants.in_request`); Always allow (a click only) keeps it in
  `mac_app_grants` until the user removes it in Settings › Auto-review
  (`mac_app_grants.list`/`remove`). Either way the run is woken to make the exact call again
  (`auto_review_cards.carry_run_on`, the card's kind one that `carries_on` and never a repeat), and Auto Review
  checks it as any. Don't allow is the call's refusal ("The user didn't allow Atlas to use Notes
  on their computer. Don't retry it; …"), and refuses the request's later calls to that app with no new
  card. The card waits 10 minutes (`chat_approvals.ON_THE_MAC_EXPIRES_AFTER`) and the user's next
  message cancels it. Since only a chat's Subagent has these tools, it is always a chat card; a
  root that isn't a chat would show it on Approvals like any held action.
  `Task` offers userComputerUse in the chat toolset only (`subagent_types.offered_in`,
  through `register(..., in_toolset=)`), and the delegation refuses it from a run whose root isn't
  a chat, or while no Device on the line has Apps on (`registry.switched_on_somewhere`). It offers
  computerUse only while the profile has a cloud computer (`config.has_cloud_computer`), and the
  delegation refuses it without one, saying there is no browser.
  `mac_file_changes.py` acts on the Mac at the user's word, in chat only (`toolsets._MAC_FILE_CHANGES`,
  consequential, acting for the user, `Effects.acts`): `OpenMacFile` (`files.open`: in its app, or `in=finder` shown in
  Finder; the Mac never opens a program or script in its app) and `EditMacFiles` (`files.change`, one ask a file, up to 50 `paths`: rename, move,
  copy, trash, make_folder; `replace` only when the user asked, what was there going to the Trash;
  what each became in `done`, what the Mac refused in `not_done`) and
  `CopyFromCloudComputer` (`cloud_path` on the cloud computer, or `from` any other file in the
  file shape, a saved result being `{path: "saved/…"}`, to `computer_path`, a folder when it ends
  in `/`, relative to `~/Downloads`, default the file's own name there, pinned by the prepare
  step; up to 100 MB, sent as `files.write` 1 MiB chunks of one `upload`; a taken name gets a
  number unless `replace`, then the one there goes to the Trash; a card made before it took only
  files still carries `text`, `name` and `folder`) and `CopyToCloudComputer` (only with a cloud
  computer: the file at `computer_path`, its bytes through `mac_file_bytes`, up to 100 MB,
  uploaded by `cloud_computer_copies.upload_to_cloud_computer` into `~/uploads/` or at
  `cloud_path`, so Shell, Read, the `attachments` of DraftExternalMessage, `SendEmail`,
  `SendSlackMessage` and `SendIMessage` (as `{path}`) and the document tools take it, as its
  result says; editing a Mac file is that, an edit, then `CopyFromCloudComputer` with
  `replace`). Both take the Mac's `machineId`, required. `files.py`'s `UploadFile`
  (chat only, consequential, offered with or without a cloud computer) puts any file in the file
  shape (`from`; `path` as text from cards and calls made before it) into the first connected
  Drive or OneDrive, or the `account` named, through `connections.files.save`, and gives its
  link; its type is guessed from `name`, else the source's. Both are reviewed on a card: their prepare
  step (`action_review.prepare`) pins the Mac or account, the name and the source's digest (the
  bytes `file_bytes` gave), and supported ordinary saves/changes then execute within checked
  scope; destructive trash, replacement and Needs approval retain Apply or
  refusal. Changed source bytes cannot reuse the prior receipt. A change, opening included, asks one Mac (`on_the_mac.used_last`), the
  one named or the one the user used last, never the next when it goes quiet; `ask_mac(...,
  changes=True)` makes a Mac that went quiet after being asked an `uncertain` error, which ends
  the run. A Mac file named on a `MEDIA:` line is one `media_lines.is_mac_path` keeps from ever
  being published from the cloud computer (a `~/`
  path is the cloud computer's only in the home folder's own folders or a folder an old Project
  moved to, exactly as the cloud computer named it in its move-in answer, `home_moves.moved_folders`). Each result names its Mac (`mac`) and `device_id`;
  a call given `device_id` asks that Mac alone (`ask_mac(..., device_id=)`). Times go to the model
  on the user's clock. Where passwords and sign-ins are kept never shows (the Mac decides).
