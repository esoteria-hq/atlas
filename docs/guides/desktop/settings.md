# Settings

The Settings page and its sections, the Vault's contact details and the Account's reads. Moved from `desktop/AGENTS.md`.

- Settings (`app/settings/`), in the rail's account menu, its sections a list on the left (`settings-parts.tsx`
  `TABS`, each with its icon, which ⌘K lists too) in the order Account, Auto-review, What Atlas
  brings you, Voice and keys, Billing, Invite, Model, Vault, Privacy, This Mac (a Mac only), Where
  Atlas runs, then Updates behind a hairline; the website shows the same less Voice and keys, This
  Mac, Where Atlas runs and Updates. A Self-hosted Atlas (client.json's
  `self_hosted`, which `atlas setup` writes; `api/self-hosted.ts`) has no Billing or Invite: only
  the gateway backs them. One section shows at a time
  (`SettingsPage.tsx`) in one column at most 640 px wide, its own title (20 px, semibold) first and
  level with the page's Settings, no line under it. A navigation with no tab, or one this
  window doesn't show, opens the first, and a new section opens at its top. Each section is small
  groups (`Group`: a short heading, 14 px semibold, an optional grey line beside it and an
  optional key at its right end, over a light box with a hair edge and 14 px corners,
  `ROWS`/`BOX`, its rows parted by the lighter hairline); every tab draws its groups with it. A
  switch this computer keeps (Sounds, the capsule in recordings, Open Atlas at login, Glances)
  is read and flipped by one hook, `useKeptSwitch`.
  A row (`Row`) is its name (14 px, ink, medium), a grey line under it when it needs one (12 px,
  ink-3) and its control on the right; a row showing a value (`ValueRow`, Account's Name and Email)
  puts its label in one 120 px column with the value right beside it. A row that only states a
  fact isn't shown. Auto-review keeps the key `reach` it had as Atlas's reach, Voice and keys
  `keys`, This Mac `permissions`, so `#atlas/settings/reach/<row>` links and a card's
  `tab: "reach"` still open them. Auto-review (`ReachTab.tsx`,
  "What Atlas can do without asking you."): Your rules (`app/settings/AutoReview.tsx`
  through `api/auto-review.ts`: no switch, Auto Review is always on), a table of the user's rules,
  each tagged Allow or Ask first with Edit and Remove, the add box under it (placeholder "e.g.
  Allow updating deal stages in HubSpot", Allow or Ask first, Add), each change saved through
  `auto_review.*` and the table drawn from what the engine answers (an add or edit the engine
  refuses, such as one into a list already holding 20, toasts the engine's words), read again once
  an "Add rule?" card in a chat went or a draft card's rule was saved; a paused card's Edit rule
  arrives with its rule's words as the navigation's `id` and that Ask first rule opens to edit,
  its words focused; one note under them, "When an Allow and an Ask first rule both match, Atlas
  asks." and the last 30 days' numbers (`AutoReviewNumbers.tsx`, `api/auto-review-numbers.ts`,
  `auto_review.numbers`); Always asks you, the floor as tags (payments and purchases, deleting for
  good, access changes, campaigns, sends to more than 10 people, attachments and private links);
  then Texts, `TextSends.tsx` through `api/text-sends.ts` (every text asks first),
  two rows: Text anyone without asking, a switch off by default ("Every text goes without a
  card.", `text_sends.without_asking`), and People Atlas can text without asking ("Added when you
  press Always allow on a text.", "No one yet"), each person listed under it with Remove
  (`text_sends.read`/`remove_recipient`; read again once such a card's
  `allowed_recipient_outcome` is "added"); then Apps on your Mac, `MacAppGrants.tsx` through
  `api/mac-app-grants.ts`: Always allowed, "None yet", or the apps the user pressed Always allow
  for on an app permission card, each with Remove (`mac_app_grants.list`/`remove`; read again once
  such a card went Always allowed); and the note that each app's own actions are in Connectors →
  the app → Manage. Voice and keys (`KeysTab.tsx`), four groups: Keys, Talk to Atlas and Dictate
  (on a Mac each key's picker in `KeyPicker.tsx`: its key, Hold or Tap, Change; key names
  everywhere from `lib/platform.ts`), a key's notices and their fix under the box; Sound, the
  Microphone row and Sounds in one box (`MicrophoneSettings.tsx`, `SoundsRow.tsx`), Advanced audio
  under it, the group hidden where the computer has no microphone settings; Capsule, Show the
  capsule in recordings (`CapsuleRecordingsGroup.tsx`, off by default;
  `main/capsule-recordings.ts` keeps it in `desktop-state.json` and tells the capsule window, which
  then stops hiding from screen recordings, screenshots and screen shares); and Startup, Open Atlas
  at login (`OpenAtLoginGroup.tsx`), its one place in Settings. Each group whose rows the computer
  can't offer doesn't show. Billing: Your plan, then Atlas balance (Available, big) and History,
  then Payment method, Invoices and Cancel. Invite (`InviteTab.tsx` through `api/invite.ts`, `window.atlas.account.invite`, the gateway's `GET /account/invite`, which no profile can answer), three groups: Your invite link, its places left beside the heading (`10 places left`), and in its box the user's own invite link as a QR code drawn in the window from the link (uqr, dark on white in any look), `Scan to get Atlas free for a week`, the link itself and Copy link (`Invite link copied.`); with every place taken, the note `Every place on your invite is taken: everyone it had room for has joined.` in place of the box, and no On your phone, as the phone page drops its code too. On your phone, one row with Put it on my phone, which shows a second, smaller code of the invite's phone page (`QR code to open your invite on your phone`) with `Scan this with your phone's camera, then Add to Home Screen.`, a line that it isn't for guests, and Email it to me (`window.atlas.account.emailInvite`, the gateway's `POST /account/invite/email`, which only records the ask for the builder's next sweep: `Atlas emails it to you within a minute. Open it on your phone.` or the gateway's reason). Who joined, each guest a row by name or email, when they joined, and `Week not started` or `Free week started <day>`, read again every minute while it shows. Where no gateway answers (development) or the server has no invites (a 404): `Invites aren't open on this server.` under Your invite link; a read that fails any other way (out of reach, a server error) is `Atlas couldn't read your invite link.` with Try again, and a minute's read that fails keeps what it showed.
  Model (`ModelTab.tsx`, `api/model-key.ts`), four groups: Runs on,
  one row (Atlas's AI, "Included in your plan.", or where no gateway names a Plan "On the AI key
  this Atlas was set up with."; Your own key with its provider, model and day saved; Your own model
  with its model, its server's address and day saved, then each of the engine's notes on what Atlas
  can't do on it, with Remove; No key yet on the
  Own-key plan, and where no gateway names a Plan and the key file has none, saying to add a key or
  choose a subscription; Your key was refused, in the engine's words; Your Claude
  subscription or Your ChatGPT subscription, saying the chats and Atlas's work run on the plan,
  named with the account its program says it is signed in to ("Claude Max 20x on
  dana@example.com", `model_key.programs`; the one for Atlas alone when that is chosen; ", signed
  in with your token" for a pasted one, which names none), and what only a key does (looking at pictures, coding jobs, reruns) and, for ChatGPT, a
  Codex version Atlas wasn't checked with, with Stop using unless config.yaml chose it,
  `model_key.leave_subscription`), with Remove
  key at its right end once a key is saved (`model_key.remove`); then Claude subscription, shown
  where no gateway names a Plan (the engine is the user's own) or once it is chosen: Use my Claude
  subscription with Use it (Check again once chosen, "Checking Claude Code…" while it checks,
  `model_key.use_subscription`), saying the account Claude Code on the engine's computer is
  signed in to when it names one; An account for Atlas alone (`PlanAccount.tsx`), only where the
  engine runs on this computer: the account signed in for Atlas alone when there is one, with Use
  it while the chats run elsewhere, and Use a different account, which runs Claude Code's own
  sign-in into Atlas's own folder (`window.atlas.selfHosting.signInPlan` with `atlas`, the
  profile's `plans/claude/`), "Finish in the browser window that opened." with Open again and Stop
  while it goes, then runs the chats on it (`sign_in: atlas`); it says Claude Code in the user's
  terminal stays signed in as it is, and a sign-in that didn't finish says to try again
  (docs/adr/2026-12-07-atlas-names-the-account-its-plan-runs-on.md); and Sign-in token, a masked box for a token from `claude
  setup-token` on a server, emptied as it goes; what's missing shows under the box in the engine's
  words, each command in backticks set as code; a note says its chats count toward the plan's
  limits; then ChatGPT subscription, shown the same way: Use my ChatGPT subscription with Use it
  ("Checking Codex…", `model_key.use_subscription` named `chatgpt`), An account for Atlas alone
  as for Claude (Codex's sign-in into `plans/chatgpt/`), no token box, what's missing in the
  engine's words (install Codex, run `codex login`, signed in with an API key; signed out of the
  account for Atlas alone, or signed in there with an API key, sign in again with Use a different
  account). Forget everything drops a plan chosen on an account for Atlas alone: the chats then
  run on the user's own key or Atlas's AI, and with neither Runs on asks which AI to use. Choosing one
  subscription leaves the other. Saving a key switches the chats back from a subscription. Then
  Your own key (Change your
  key once one is saved), a row each for Provider,
  Model (the provider's suggestions, any other typed) and the key in a masked box emptied as it
  goes; on the saved provider an empty box ("Leave empty to keep your saved key") keeps the saved
  key, so changing the model alone sends no key and the engine checks the saved one again (a
  server's only at its saved address), Save under the box checking it with the provider ("Checking with Anthropic…") through
  `model_key.save`, a refusal shown beside it in the engine's words, each command in backticks set
  as code. My own model, last of the providers, is the user's own model server: an Address row,
  the Model and a Key only if the server asks for one, Save once there is an address and a model
  ("Checking your model server…", with a line that a model without a graphics card can take
  minutes; the window waits for the answer however long, `ANSWERED_WHEN_DONE`), and only its save
  sends an address; a note under it says the key
  is checked, billed by the provider, kept sealed and never shown again. Vault: three groups, Logins, Addresses, phones and
  people, and Secrets, each with its Add by its heading and its saved items in its box ("None
  yet" while there are none). Privacy: Your data (What Atlas knows and What
  Atlas did, each with Open, then Export everything to Downloads and Forget everything on one
  row), Esoteria (its privacy policy, how to delete your data (`docs/delete-your-data.md`, published
  on the privacy page) and website, each opened in the browser through `lib/esoteria-links.ts`,
  which Connect Google's notice links too), then on a Mac, On this Mac
  with the Glances switch (`MacPermissions.tsx`). This Mac on a
  Mac only (`PermissionsTab.tsx`: Permissions, onboarding's rows from `onboarding/grant-rows.ts`
  read through `useGrantChecklist` with Settings' own shorter lines; Apps, Contacts, Notes, Mail
  and Messages from `mac.readQuietly`, which never opens Files' folders, so opening the tab asks
  macOS nothing, and whose Allow is `mac.switchOn`, as Connectors' switch. Each row is its ask,
  Turn on into System Settings when refused before, or ✓ Allowed in green with Change, which
  opens System Settings, the only place a permission turns off). Billing's Atlas balance from
  `balance.read` (`app/settings/AtlasBalance.tsx`: available, what is set aside, and History,
  every entry newest first, "Testing grant", when, "+$1,000.00", a hold "−", a charge unsigned as
  its hold already took it; amounts are millionths of a dollar, written by `lib/dollars.ts`).
  Account (`AccountTab.tsx`): a header with the user's initials, name and email (the mailbox, else
  the account's) over Name, plain text edited where it stands (`sources.renameRep`, Enter or
  leaving saves, Escape keeps the old one), and Email, each value beside its label; on the website
  only, Notifications, the browser's own while Atlas's tab is open, allowed from the user's click
  (`window.atlas.browserAlerts`); the Atlas mailboxes from `atlas_mailbox.list`
  (`app/settings/AtlasMailboxes.tsx`, `api/atlas-mailboxes.ts`: each address, how it stands,
  "Getting ready", "Ready to send", "Ending" or "Ended", and "Ends November 9, 2026" (moved on once
  the user renews them; "Ended November 9, 2026" past an end unrenewed), the soonest first; hidden
  while there are none); Devices, "Where you're signed in to Atlas", lists the Account's sign-ins as the gateway answers them (`window.atlas.account`, `main/account.ts`: `GET /account` with this computer's key, null without a gateway), each under the computer on the device line it is (`rep.get`'s `signed_in_as`) or as a browser, then the computers on the key they were set up with (no sign-out of their own); each other sign-in has its own Sign out behind its confirm (the gateway ends the sign-in, then `rep.forget_device` forgets the computer); Sign out of Atlas, in the warn red, has main end this computer's sign-in first (`POST /account/sign-out`): at the gateway, this computer's Device; on an engine no gateway fronts, the engine's token, which every computer `atlas connect` set up shares, and every socket it opened, (a server out of reach, or one with no sign-out, fails it, nothing changed: a desktop key never expires; a hosted engine reached without the gateway has nothing to end and answers `signed_out: 0`). On a Self-hosted Atlas (`selfHosted` on its connection, which `atlas setup`, the installer and connect codes write) the confirm says it in three lines (`selfHostedSignOutWords`): every window on the key stops at once, this one and any on other computers connected to that Atlas; what this computer deletes (drafts, Glances not yet sent, saved copies of pages, its log; a meeting still recording stops and is saved to the user's Atlas first, with any recording waiting, and one that can't be sent is deleted) while chats, what Atlas knows and connections stay; and the way back: Sign in on this Mac for the Atlas its installer set up (`useSignsInHere`), `atlas setup` for another Atlas here, or for an Atlas on another computer a connect code from it. Main first stops a meeting still recording and sends it and the recordings waiting, for up to two minutes (`meetings/index.ts` `sendMeetingsBeforeSignOut`); then it ends the key, stops its device line and drops its key, and deletes this computer's own key set aside in client-here.json from this computer only (that key is every computer's that `atlas connect` set up for this Mac's Atlas, so it stays good there); the engine forgets the computer, the window forgets what it kept (`store/sign-out.ts`), each part whatever became of the others, and Atlas reopens on Signed out, or, when a part couldn't be deleted, Signed out names it with Try deleting again. Delete my account, a small link beside it where the gateway answers. The time zone isn't shown (it follows the computer's clock), and the business address is set in chat, where Atlas asks for it on a campaign's first quote and takes a new one the user gives (`SaveBusinessAddress`; the engine keeps `rep.business_address`). The morning brief's switch and time are on Routines, on the Morning brief's own row (`app/routines/MorningBrief.tsx`). Updates. An Atlas that keeps no settings <!-- allow-word: rep -->
  (`settings()` null) offers none of the controls that would only fail, nor does the engine's `morningBrief: null`; Privacy's Export and Forget everything are the engine's `rep.export` (saved to Downloads as JSON) and `rep.forget`, which the window waits for however long it runs (`ANSWERED_WHEN_DONE` in `shared/engine-client.ts`: thousands of chats outlast the usual 30 s, and the engine finishes either way), its dialog saying `Forgetting` meanwhile; a failure stays in that dialog, under its words, until it is pressed again or closed, and says nothing was deleted only when Atlas was never asked or the engine says nothing changed (its reason first), shows the engine's words as they are when it ended not finished (`NOT_FINISHED`: what is left and why, such as Claude Code gone before it could sign out of the account for Atlas alone), and otherwise that some or all of it may be gone and to press again to finish (which answer means which: `docs/adr/2026-11-09-one-request-key-per-user-intent.md`, its 2026-11-19 amendment). Letting the Glances go failing after the engine forgot still says what it forgot. The account menu's account line opens Account. The update
  state comes from main through the bridge (`window.atlas.updates`), held once per window
  (`store/update.ts`, read through `app/shell/use-update.ts`): a newer build is a card above the
  account row (`app/shell/UpdateCard.tsx`, which card shows decided in `update-foot.ts`): Getting
  Atlas X with its progress in plum while it downloads, a failure with Retry, then Atlas X is ready
  with its first New line, See what's new (a dialog of the version's notes), Restart to update and
  Later. Later keeps it away for the rest of the user's day on this computer's clock, across
  restarts (`store/update-card.ts`, `atlas.update.card`, which main writes to disk as it quits,
  `main/stored-on-quit.ts`, so a quit right after Later keeps it), while Restart to update waits in the
  account menu and the account row wears the lost-connector dot; a folded rail has no card, only
  the menu item and the dot. The first launch of a version the updater installed (main's
  `justUpdated`, from the update receipt) shows You're on Atlas X with See what's new and a close
  key, once per version, kept as shown only once it was on screen: a folded rail, the narrow
  window's closed menu, or a newer update's card in its place leaves it to show later. Settings' Updates shows the running version's notes under its row. The
  notes are one typed model (`shared/release-notes.ts`) read at the edge: the feed's
  `releaseNotes` for a newer build, the package's stamp for this one; notes main can't read are
  none, so the card offers the update without a highlight or See what's new. An app too old for
  the server is a notice over the whole window until it updates. Main uses signed package updates (`main/updater.ts`, `update-driver.ts`,
  `update-runtime.ts`): background download, then Restart to update, an ordinary quit, or by
  itself while the user is away (screen locked, computer idle ten minutes; `update-while-away.ts`).
  The update's phase and the moves between them are declared once (`shared/update-phase.ts`),
  with the one reading of ready to install (`readyToInstall`) the tray, the too-old notice and
  Settings share; a later check of the same build keeps it ready, and a Restart pressed meanwhile waits
  while the check asks after that build (never for a newer build's download). Quit never waits on
  a check: it installs the staged build only when it can go now (`installable`), and otherwise
  saves drafts and quits. A quit that handed the update to the installer leaves the next Quit free
  to run again if Atlas never restarted (`update-quit.ts`).
  A build at least `MAX_BUILD_AGE_DAYS` (14) old with a newer build out takes the same notice
  (`tooOldBecause: "age"`; its age from `builtAt` in `atlas-release.json`).
  `drafts.ts` and `draft-runtime.ts` persist text/attachment copies outside the package (each
  attachment's bytes in a file of its own, so saving words never rewrites one); the renderer
  (`store/unsent.ts`) saves a box's words once typing pauses for 400 ms, or at once on leaving the
  box, the window hiding or a send, and flushes pending copies before restart. Before a quit or an
  update main asks the main window to save (`atlas:update-prepare`): the preload answers at once
  when nothing listens (a page whose script never ran, as behind the could-not-start window), and
  otherwise says it heard at once; a page that heard has 2 minutes. A page that says nothing in
  10 s, or has crashed, can't save more, so a quit goes on (`SaveNotAnswered`, `update-quit.ts`);
  a working window's refusal still keeps Atlas open. A deleted chat's
  draft, words and files, goes with it (`unsent.forget`); every draft goes at Sign out and when
  this computer is signed out elsewhere (`store/sign-out.ts`'s `forgetTyped`: the page copy, card
  and routine drafts and today's Findings), so the next user to sign in sees none. Only a Sign out
  pressed on this computer also empties the browser's storage whole (every value
  `stored-values.json` marks `"signOut": "forget"`), the Glances and meeting recordings waiting to
  be sent, the desktop's log and crash reports; a key refused from elsewhere keeps them, so the log
  can still say why. Development builds cannot update. The embedded feed,
  release workflow, signing setup and real upgrade verification are documented in
  `docs/specs/2026-10-10-desktop-updates-and-releases.md`.

Billing's balance and Account's mailbox read errors each offer Try again. A ready
mailbox is "Ready to send" independently of campaign activity; one awaiting confirmed
cancellation says "Ending" with its "End date", and only a confirmed ended one says "Ended".

Settings › What Atlas brings you (`app/settings/BringingTab.tsx`, `api/bringing.ts`, the engine's
`bringing.*`) is read in one call and every change
answers the whole page, kept as the window's copy; each goes under a request key and a refusal
toasts the engine's words. Six groups in order, each its rows in the group's box: How much Atlas
brings (Quiet, Balanced, Eager as a radio list, a row each with its line, the chosen one ticked),
When Atlas may write to you (Hours as two time boxes, reading No hours set until some are and then
carrying Any hour, which clears them; Notifications a day with Use
the default once it is the user's, saved together with Save under the box), What Atlas watches for
you ("Atlas looks for each one every hour" beside the heading, standing checks with Remove, and an
add box under them), What you told Atlas (the Preferences, read only, and under them a note with
Change in What Atlas knows as a link), What Atlas noticed (each line said to "you" with its section
and record, Correct in place and Remove) and This week (the Cards log's number in one sentence over
each change to what Atlas noticed with Undo). Each empty part says so in a note in place of its
box; no file is named on the page.

Settings › Vault (`app/settings/VaultTab.tsx`, `api/engine-vault.ts`, served by the engine in every
build): the user's saved contact details listed with their "When to use" line, added and edited in
a drawer (addresses, phones and emails one a line; an edit replaces the whole entry, so an emptied
field is cleared) and removed behind a confirm. Website logins (`app/settings/VaultLogins.tsx`)
list their sites, username and "When to use" line with the password always hidden ("Saved
password, hidden"): nothing shows or copies it, since no engine method answers
one. A login is added
or edited in its own drawer (sites one a line; an empty New password keeps the saved one) and
removed behind the same confirm. A Vault the engine can't open shows its reason; an entry it lists
`unreadable` (one that won't open with the Vault's key) shows as such, with only Remove.
- Where Atlas runs (`WhereAtlasRunsTab.tsx`,
  `docs/adr/2026-12-05-the-app-connects-to-atlas-on-another-computer-by-a-connect-code.md`): Atlas
  runs on, the computer the app's Atlas runs on and its address, as main reads client.json
  (`window.atlas.whereAtlasRuns.place`, `main/where-atlas-runs.ts`): This Mac (This PC, This
  computer) at this computer's own address, another computer by the name its engine says on
  `/health` (Another computer while it doesn't answer), or Esoteria's server. Connect to another
  computer, the connect code's box (`app/where-atlas-runs/ConnectByCode.tsx`, shared with Welcome's
  takeover `ConnectElsewhere.tsx`): main checks the code's Atlas answers `/health` with its key and
  takes this app before it writes client.json, setting this computer's own aside in
  `client-here.json`, then Atlas opens again; a code that changes nothing says why. Run Atlas on
  this Mac instead, while connected elsewhere: Use this Mac puts `client-here.json` back and reopens
  Atlas, or with none sets Atlas up here (Setting up). Tests: `tests/main/where-atlas-runs.test.ts`,
  `tests/renderer/where-atlas-runs.test.tsx`.
