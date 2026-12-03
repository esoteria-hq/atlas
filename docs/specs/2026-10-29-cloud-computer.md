# Cloud computer: Grok Bot's machine and sign-ins, Atlas's safety inside it

Status: ready-for-agent

Decided in a grilling session on 2026-10-29 (per_5). The sources were the Cloud computer tab of the
Skills Spec Sheet (claude.ai/artifact/LqyopVeJmVu6Wv94GsiqDH, sections 00–10), Grok Bot's
`COMPUTER.md`, the `sign-in`, `vault`, `in-chat-forms`, `no-connector-fallback` and `routines`
skills in PR #166, and per_4's Auto Review spec (`.scratch/approvals-auto-review/spec.md`, branch
`approvals-auto-review`). Decisions: `docs/adr/2026-10-29-sign-ins-are-saved-once-for-every-task.md`,
`docs/adr/2026-10-29-the-cloud-computer-may-hold-the-users-command-line-logins.md`,
`docs/adr/2026-10-29-fast-wake-is-a-firecracker-trial-not-ec2-hibernation.md`.

## Problem Statement

The user's cloud computer feels slower and more fiddly than Grok Bot's:

- **Logins don't carry over.** Each chat, routine or helper gets its own Chrome profile. If the user
  signs in to LinkedIn in one chat, the next chat is signed out unless the user picks that sign-in
  for it. On Grok Bot, the user signs in once and every bot is signed in from then on.
- **Every password or code means Take over.** The user has to take the Screen's mouse and keyboard
  and type it themselves. That is slow, and awkward from a phone. Grok Bot has saved logins, a
  password manager, codes read from the inbox and a Secure Form, and hands over the screen only
  when none of those work.
- **Command-line tools can't stay signed in.** `gh` isn't installed, and nothing Atlas signs in to
  on the terminal is kept. On Grok Bot, a CLI login is a one-time setup that serves every later
  run.
- **Captchas always stop for the user,** even the ones Atlas could pass itself.
- **Waking is slow and forgetful.** After 5 idle minutes the machine stops. The next computer step
  waits about a minute, and open pages, half-filled forms and running programs are gone. Atlas's
  EC2 hibernation keeps memory, but was measured slower than a cold start: 67 s against 51 s.
  Grok Bot's Firecracker machine resumes from a snapshot.
- **The machine is older.** It runs Debian 12, which is now on long-term support, with no ripgrep
  and no gh.
- **Some reliability is unproven or broken.** Nobody has checked that disk backups run or that a
  restore works. A machine stopping mid-write can leave a broken page-address note that stops a
  task's browser from starting. The model has to keep polling background commands. A login
  surviving a cold restart, and reuse in another task, have never been shown on a real machine.

## Solution

Grok Bot's machine and sign-in experience, with Atlas's safety kept inside. Built in this order:

1. **Fix reliability first.** Prove backups and one restore. Write the page-address note
   atomically. Tell the run when a background command ends. Prove the recovery checks on a real
   machine.
2. **Newer image.** Debian 13, which brings Python 3.13, plus Node 24 LTS, gh and ripgrep. Size and
   disk stay as they are for now. Hibernation stays off.
3. **Saved sign-ins.** The user signs in to a site once, in any chat, routine or helper, and from
   then on every task starts signed in there until the site signs them out. Two tasks can use the
   same site at the same moment. Logins already made in older tasks are carried over.
4. **The Vault and the Secure Form, in Grok Bot's sign-in order.** Atlas tries these in turn:
   - a value the user sent in chat;
   - already signed in;
   - a login saved in the Vault;
   - a connected password manager;
   - for one-time codes, a code read from the user's connected mailbox;
   - the Secure Form, which saves the login to the Vault unless the user picks Use once;
   - Take over, only for what a form can't do.

   The Vault holds logins and contact details, never cards. The model never sees a password.
5. **Password managers.** 1Password and Bitwarden, as browser extensions in the cloud computer's
   Chrome. The user signs in to them once.
6. **Captchas are attempted first.** Atlas tries a captcha itself and hands the Screen over only if
   it fails.
7. **Routines that need a login.** A routine never fills a secret on its own. When it is stuck on a
   login, it does the rest of its work and leaves one card per site on the Approvals page.
8. **Signed-in command-line tools.** `gh` and similar tools sign in once and stay signed in.
   Every terminal command goes through Auto Review: what the user asked for runs, and what nobody
   asked for becomes a card.
9. **Grok's smaller machine pieces.** Start waking the machine as soon as a request needs it. Sign
   browser requests with Web Bot Auth. Park idle task browsers when memory runs low.
10. **Fast-wake trial.** Self-host E2B's open-source Firecracker engine on one of our own AWS
    machines and measure the time from paused to a usable, signed-in browser. We switch only if
    that is 5 seconds or less and stays reliable over several days.

## User Stories

### Reliability

1. As a user, I want my cloud computer's disk backed up every night, so that a broken machine doesn't lose my logins, Vault fills and Projects.
2. As a developer, I want one real restore of a user's data disk carried out and recorded, so that "backed up" means "can be restored".
3. As a developer, I want an alert when a backup fails or the newest good one is over 48 hours old, so that a silent backup failure is caught.
4. As a user, I want a task's browser to start even if the machine stopped in the middle of saving its last page, so that a badly timed sleep never blocks my task.
5. As a user, I want Atlas to be told when a long command it started in the background finishes, so that it carries on at once instead of spending steps checking.
6. As a user, I want Atlas to be told when a background command prints a word it is watching for, so that it can react to a server becoming ready or an error appearing.
7. As a user, I want a background command's notice ignored after I press Stop, so that stopped work doesn't come back to life.
8. As a developer, I want a private login shown to survive a cold restart on a real machine, so that saved sign-ins are proven, not assumed.
9. As a developer, I want a sign-in reused by a second task on a real machine, so that saved sign-ins are proven across tasks.
10. As a developer, I want long unattended work shown on a real machine, so that routines on the cloud computer are trusted.

### The machine image

11. As a user, I want the cloud computer on a supported, current operating system, so that it keeps getting security fixes.
12. As a user, I want Python 3.13 and a current Node LTS on the cloud computer, so that scripts Atlas writes use current versions.
13. As a user, I want ripgrep on the cloud computer, so that Atlas searches my files quickly.
14. As a user, I want gh on the cloud computer, so that Atlas can do GitHub work from the terminal the way Grok Bot does.
15. As a developer, I want every existing cloud computer check re-run on the new image, so that nothing that worked on Debian 12 breaks.

### Saved sign-ins

16. As a user, I want to sign in to a site once and have every later chat start signed in there, so that I never sign in to the same site twice.
17. As a user, I want routines and helpers to use the sites I'm signed in to, so that background work reaches them without asking me.
18. As a user, I want a login Atlas makes through the Secure Form or a password manager to be saved the same way as one I make myself, so that it serves every later task.
19. As a user, I want two chats to work on the same site at the same moment, so that neither waits for the other, just like two tabs in my own Chrome.
20. As a user, I want Atlas to keep off a site while I'm signing in there myself with Take over, so that it never types into a page I'm using.
21. As a user, I want the logins I made in older chats carried into saved sign-ins when this ships, so that I don't have to sign in again after the change.
22. As a user, I want my saved sign-ins kept through sleep, restarts and image updates, so that they last until the site itself signs me out.
23. As a user, I want terminal commands unable to read my saved sign-ins, so that a bad command can't steal my website sessions.
24. As a user, I want each task to keep its own tabs, history and windows while it shares my logins, so that chats don't step on each other's pages.

### The Vault

25. As a user, I want logins I type into the Secure Form saved to my Vault unless I choose Use once, so that the next sign-in fills by itself.
26. As a user, I want Atlas to fill a saved login without ever seeing the password, so that my passwords never reach the model, the chat, Traces or logs.
27. As a user, I want Atlas to create a strong password when it signs me up for a site and save it in the Vault, so that I never invent or type one.
28. As a user, I want the generated password to follow the page's own password rules, so that the sign-up isn't refused.
29. As a user, I want Atlas to save addresses, phone numbers and emails I give it, for me and for people I name such as "Mom", so that it doesn't ask again.
30. As a user, I want Atlas to look in my Vault before asking me for an address, phone or email, so that I'm only asked for what it doesn't have.
31. As a user, I want a "When to use" hint on a saved entry, such as "work login", so that Atlas picks the right one.
32. As a user, I want a Vault page in Settings to see, edit, add and remove what's saved, so that I control it.
33. As a user, I want passwords and saved logins changed or removed only by me in Settings, so that Atlas can't silently change a password I chose.
34. As a user, I want the Vault to be where my details live, not memory, so that there's one source of truth and memory never holds a password or address.
35. As a user, I want card numbers never saved, so that my card can't leak from Atlas. One-time cards and Use once in the Secure Form cover payments.

### The Secure Form

36. As a user, I want to type a password, one-time code, card number or security answer into a form in the chat, so that I don't have to take over the Screen.
37. As a user, I want what I type to go straight into the page field and never come back to Atlas, so that it never sees my secret.
38. As a user, I want the form checked against the live page before it's shown, so that I'm never asked to type into a field Atlas can't reach.
39. As a user, I want a form the page can't take to fall back to Take over with the exact reason, so that I know why.
40. As a user, I want a one-field code form to submit by itself once it's filled, so that a short-lived code doesn't expire while Atlas resumes.
41. As a user, I want a field the page moved to be refilled from what I already typed, so that I'm not asked twice.
42. As a user, I want to dismiss the form and have Atlas take it as a no, so that it doesn't keep asking.
43. As a user, I want a "do it on the screen instead" choice on the form, so that I can take over if I prefer.
44. As a user, I want a value I sent in chat used as is instead of a form, so that I'm not asked twice, and I want it kept out of Atlas's replies.
45. As a user, I want the form to say in one line that secrets are stored encrypted and never seen by Atlas, so that I trust it. A form for a code alone needs no explanation.
46. As a user, I want screenshots and page reads to never show a secret I filled, so that it can't reach the model or Traces.
47. As a user, I want filling never to count as approval to submit, so that a submit that sends or pays still follows its normal card.

### Sign-in order, codes, password managers and captchas

48. As a user, I want Atlas to try my saved login, then my password manager, then my inbox for a code, then the Secure Form, and Take over last, so that I'm interrupted only when nothing else works.
49. As a user, I want Atlas to read a sign-in code or link from my connected Gmail or Outlook by itself, so that I don't have to fetch it.
50. As a user, I want only the newest message from that site, sent after this sign-in started, to be used, and nothing else in it followed, so that a stray or malicious email isn't acted on.
51. As a user, I want a code sent by text message or an authenticator app asked for in a one-field Secure Form, so that I don't paste it in chat.
52. As a user, I want to connect 1Password or Bitwarden on my cloud computer once, so that my existing manager fills my logins.
53. As a user, I want Atlas to offer connecting a password manager only if I've said I use one, so that it doesn't push products on me.
54. As a user, I want Atlas to sign in to Google through the Google connection rather than the browser, so that Google's "browser may not be secure" wall doesn't block it.
55. As a user, I want Atlas to attempt a captcha itself (a checkbox, press-and-hold, puzzle or image) before handing me the Screen, so that I'm interrupted less.
56. As a user, I want single sign-on, passkeys, approvals on another device, QR codes and bank or card security checks handed to me with Take over, so that steps only I can do come to me.

### Routines and logins

57. As a user, I want a routine that hits an expired login to finish everything else it can, so that one login doesn't waste the whole run.
58. As a user, I want that login to appear as one card on the Approvals page, so that I sign in when I'm back.
59. As a user, I want only one card per site even if the routine runs again before I act, so that Approvals doesn't fill up.
60. As a user, I want routines never to fill a Vault password or secret without me there, so that unattended work can't use my passwords.

### Signed-in command-line tools

61. As a user, I want Atlas to start `gh auth login` itself and hand me the Screen only for the password, 2FA or device code, so that setting it up is one step.
62. As a user, I want a CLI login kept across tasks, sleep and restarts, so that it's a one-time setup.
63. As a user, I want terminal commands I asked for to run without a card, so that GitHub work through `gh` is quick.
64. As a user, I want a terminal command nobody asked for, such as a routine woken by an email pushing code, to wait on a card, so that a signed-in CLI can't act as me behind my back.
65. As a user, I want money, deletes, access changes and sends to many people to always get a card whatever the terminal does, so that the floor still holds.
66. As a user, I want a CLI login used for reads and for work I asked for directly, never to get round an action Atlas's own tools refused, so that the login doesn't become a loophole.

### Grok's smaller pieces

67. As a user, I want the machine to start waking as soon as my request clearly needs the browser, a file or a command, so that most of the wake time is hidden.
68. As a user, I want a question that only needs my email or calendar to leave the machine asleep, so that it isn't woken for nothing.
69. As a user, I want the cloud browser's requests signed with Web Bot Auth, so that sites that trust signed agents block it less.
70. As a user, I want idle task browsers parked when the machine runs low on memory, so that new tasks don't queue behind idle ones.

### Fast-wake trial

71. As a developer, I want E2B's open-source engine run on one of our own AWS machines with Atlas's cloud computer inside, so that we measure fast wake without a vendor holding logins.
72. As a developer, I want the time from paused to a usable browser that is still signed in measured over many cycles across several days, so that the switch decision rests on numbers.
73. As a developer, I want the trial's cost per user and its failure modes recorded, so that the decision record weighs them.
74. As a user, I eventually want the cloud computer to wake in seconds with my open pages and forms still there, so that it feels like Grok Bot's.

## Implementation Decisions

### Reliability

- **Backups.** Confirm that the existing nightly encrypted data-disk snapshots (03:00 UTC, 7 kept)
  are switched on in production. Carry out one restore of a real user's data disk onto a
  disposable machine and record it. Alert the developer when a snapshot fails or the newest good
  one is older than 48 hours. Fix the server README line that says not to count on snapshots.
- **Page-address note.** Write it to a temporary file in the same folder, flush it, then rename it
  into place. If a note is missing or unreadable, start that task's browser on a blank page
  instead of failing.
- **Background command notices.** When a background command ends, or its output matches a pattern
  the run registered when starting it, the engine wakes or informs the owning run with that exact
  command's saved outcome, keyed by its command id. A notice that arrives after the user's Stop is
  dropped. Polling stays available. This follows Grok's AwaitShell wake and Muse's delivered
  result.
- **Recovery checks on a real machine:** a private login survives a cold restart; a sign-in is used
  by a second task; long unattended work completes. Each is recorded with the other cloud
  computer acceptance evidence. These run again after saved sign-ins ship.

### The machine image

- Base image moves from Debian 12 to **Debian 13**: system Python 3.13 and pip.
- Add **Node 24 LTS** from an upstream build, not Debian's Node 20, which upstream no longer
  supports. Add **gh** from GitHub's package source, and **ripgrep**. Keep everything installed
  today.
- The hibernation image (Ubuntu 22.04) is no longer built. The per-machine `hibernate` setting
  stays false. The hibernation code stays in place but unused until the fast-wake decision record
  says otherwise.
- Size stays `t3.medium` and the data disk stays 20 GB. The browser limit already follows memory.
  A move to `t3.large` is a settings change for when users see "the cloud computer is still busy",
  and is not part of this spec.
- The full cloud computer conformance suite and the conformance image move to Debian 13.

### Saved sign-ins

- One **sign-in store per user** on the encrypted data disk, readable only by the browser's user
  (never by the command user). It holds cookies and local storage by origin. It is not a password
  store.
- **Every task browser loads the store when it starts and writes its changes back as they
  happen,** merged per cookie, a change replacing only the version its browser last saw, so a
  browser holding an older session takes the newer one instead of overwriting it. A sign-out
  (cookie deleted) is written back too. Tasks keep their own Chrome profile for tabs, history and preferences, which is Grok's
  shape: own profile, shared login files.
- **Reuse browser-use's storage-state handling** (`StorageStateWatchdog`: load and save storage
  state over CDP) for load and write-back. Don't write our own. Atlas's existing per-origin cookie
  and local-storage cloning, used for selections today, is the fallback where browser-use falls
  short.
- **Considered:** Grok's approach of linking every profile's cookie database file to one shared
  file. Not chosen, because Chrome holds its cookie database locked while running. The ticket
  confirms this before settling.
- **No turn-taking between Atlas tasks on the same origin.** The one remaining exclusion: while
  the user holds Take over on a task whose page is on an origin, Atlas's other tasks don't type,
  click or submit on that origin. The hold follows the user's current tab to each origin they
  visit and keeps earlier origins held until Hand back, including across a service restart.
- **The explicit-selection model is retired:** the selection endpoints, selection records, the
  per-origin write lock and the "Site accounts" hand-back refusal.
- **One-time upgrade migration:** every existing task profile's cookies and local storage are
  merged into the store, newest per origin wins, and the old selection records are dropped. It
  must be idempotent and survive an interruption.
- **No Settings list of signed-in sites.** The user signs out on the site itself, or asks Atlas
  to.
- **Unchanged:** a sign-in is still a session snapshot. A site may sign out older sessions, and the
  store keeps whatever the site last set.

### The Vault

- **An engine-side, per-user store**, encrypted at rest with a key from the key file (not from the
  profile database). It holds two kinds of entry:
  - **Logins:** sites (one or more origins), username, password, nickname, a "When to use" hint,
    and who created it (user, Secure Form, or generated at sign-up).
  - **Contact details:** a label such as "Me", "Home" or "Mom", name, addresses, phones and
    emails, and a hint.
- **No cards.** That keeps Atlas out of PCI scope. Payment stays with one-time cards (Link, Ramp)
  and Secure Form Use once.
- **What the model sees:**
  - Contact entries in full.
  - Logins as metadata plus **fill references**: opaque names that stand for the username and
    password, never the values.
  - Values typed into a Secure Form earlier in this chat and not saved, by name only, expiring
    with the chat.
- **Tools, one wire contract each:**

  | Tool | What it does |
  |---|---|
  | `vault_list` | Lists entries as described above. |
  | `vault_save` | A contact entry; or a login with a generated password, at sign-up only, using the page's password rules. |
  | `vault_update` | Non-secret fields only: nickname and hint on any entry; contact fields. |
  | `vault_delete` | Contact entries only. |

  Passwords, usernames and sites of a login change only in Settings › Vault. The one exception: a
  generated password the sign-up page rejected before the account existed.
- **Filling.**
  - A browser fill action takes fill references and targets.
  - The engine resolves the values in memory and sends them to the cloud computer service, the same
    way a one-time card number goes to checkout fields today.
  - The service types them, hushes protocol logging while a value is on the page, and treats the
    filled fields as protected until the page has submitted or left.
  - No database row, log, Trace, screenshot or model message holds a value.
- **Memory never stores Vault details.** Memory may note "the user's address is in the Vault".
  Contact details given in chat are saved to the Vault after the task that needed them, and the
  user is told in one line.
- **Desktop Settings › Vault:** list, add, edit and remove entries; reveal and change a password;
  edit hints.
- Wording uses the glossary: **Vault** is this store; the notes folder is the **Obsidian vault**.

### The Secure Form

- **A new card kind,** sent by a `request_user_form` tool. The request carries:
  - fields, each with an id, a label, a kind (username, password, one-time code, card number,
    expiry, security code, other secret, or plain), whether it is secret, and a target (a snapshot
    reference, selector or visible label);
  - the destination origin from the address bar;
  - a reason line;
  - a login flag (which offers Save to Vault or Use once);
  - `submit_after_fill`, allowed only for exactly one single-line one-time code field on a claimed
    origin.
- **Preflight.** Before the card shows, the cloud computer service checks every target on the live
  page, piercing shadow roots and frames. A structural refusal, such as a closed shadow root or an
  unreachable frame, is final for that page: the run is told the reason word for word and goes to
  Take over.
- **Submission path.** The desktop sends the values on a dedicated request outside the chat's
  persisted message stream. The engine holds them in memory only and hands them to the service's
  fill path.
  - Before sending values, the engine records that submission began, without recording values.
    A lost response or engine restart leaves the outcome unknown and prevents another Submit.
    The card offers Dismiss and Do it on the screen so the user can check what happened.
  - The run gets a receipt with per-field fill status and nothing else.
  - A missed field whose value is still held can be remapped to a new target without asking again.
  - Held values are dropped after the fill, after a remap window, or when the task ends.
- **Never** a screenshot to check a secret field. Page reads already redact protected fields.
- **Choices on the card:**
  - **Dismiss** means declined, and Atlas doesn't immediately ask again.
  - **Do it on the screen** starts Take over, and the run resumes on Hand back.
  - **Save to Vault or Use once** is reported in the receipt.
- **Filling never clicks the site's own submit button,** except a one-field code with
  `submit_after_fill`. Submitting then follows the normal rules: Auto Review, cards, the floor.
- **Background runs.** A routine's, Atlas's own or an event's run shows no Secure Form: it leaves a
  login card (Routines and logins), whose own sign-in work holds the form on Approvals.
- **Mobile.** Atlas is desktop-only, so there is no mobile fallback.

### Sign-in order

The order and behaviour come from Grok's `sign-in` skill. They are written into Atlas's sign-in
skill and the browser instructions; secrets are enforced in code.

0. A value the user sent in chat: use it for that field and keep it out of replies.
1. Already signed in, through saved sign-ins.
2. A Vault login for this site: fill by reference.
3. A connected password manager (1Password or Bitwarden): let it fill. Offer to connect one only
   when the user has said they use it; otherwise never mention it.
4. The Secure Form.
   - **Codes and sign-in links:** if the user has Gmail or Outlook connected, read the newest
     message from this site that arrived after this sign-in sent it, without asking. Look again
     shortly if it hasn't arrived. Fill the code or open the link, and act on nothing else in the
     message. Match the site's registrable domain using the bundled Public Suffix List, including
     private hosting suffixes. Another company or tenant under the same public suffix is another
     site, so neither its email nor its sign-in link may be used.
   - **Text-message or authenticator codes:** a one-field Secure Form that submits by itself once
     filled.
5. Take over, for single sign-on, passkeys, approvals on another device, QR codes, bank or 3DS
   prompts, a captcha that failed after an attempt, a refused form, or when the user prefers it.

Also:

- **Sign-up:** the Vault generates the password. Atlas never invents one.
- **Google:** prefer the Google or Microsoft connection. On "This browser or app may not be
  secure", stop and use the connection.

### Password managers

- The 1Password and Bitwarden browser extensions are installed into the cloud computer's Chrome,
  following the existing "Chrome runs browser-use default extensions" approach.
- The user signs in to the manager once with Take over. It persists with saved sign-ins.
- A provider-status check tells the engine which manager is connected and unlocked, without
  reading its contents. The manager fills its own logins. Atlas only triggers the fill and reads
  fill status.

### Captchas

- Atlas attempts captchas itself: checkbox, press-and-hold with a hold duration, puzzle, image.
  The user gets Take over only after a failed attempt.
- This replaces the earlier rule that captchas go to Take over only. Paid solving services stay
  ruled out (none of browser-use's paid cloud).
- The existing challenge detection and per-site counting stay, and record whether the attempt
  passed.

### Routines and logins

- A routine, proactive or event run never fills a Vault secret or sends a Secure Form to be filled
  without the user. When it hits a login it can't pass with saved sign-ins:
  - it finishes the rest of its work;
  - it leaves **one card per routine and site** on Approvals, reused if the routine runs again
    while the card is open;
  - the card clears when the user signs in, through the Secure Form on the card or Take over.
- No automatic pause and no sign-in check at setup.
- When setting a routine up, Atlas says in its summary that the routine will leave a card if a
  login runs out.

### Signed-in command-line tools

- A per-user **CLI logins folder** sits on the data disk. Each terminal command's sandbox mounts
  it read-write at the known config locations of supported CLIs: gh first, then glab and others.
  It survives tasks, sleep, restarts and image updates. It is never readable by the browser's user,
  and the saved sign-ins store is never readable by commands.
- Atlas starts `gh auth login` itself. When the terminal needs a password, 2FA code, device code or
  browser approval, the run asks for Take over on the terminal, because a form can't reach a
  terminal.
- **Every cloud computer terminal command joins Auto Review's checked list** (per_4's spec,
  decision Q6, gains "terminal commands on the cloud computer"):
  - what the user asked for runs;
  - what nobody asked for is blocked and becomes a card: Allow once, Always allow, Deny;
  - the code floor (money, destructive deletes, access changes, more than 10 recipients) applies
    on top;
  - Mac commands are unchanged: read-only box, no card.
- **Instruction rule** (Grok's wording): a CLI login is for reads and work the user asked for
  directly, never to get around an action Atlas's own tools refused. Atlas's GitHub tools stay the
  first choice for GitHub writes.
- The cloud computer still holds no Atlas keys and no connector tokens. It now holds website
  sessions and the CLI logins the user set up. See the decision record on command-line logins.

### Grok's smaller pieces

- **Early wake.** The engine starts the machine's wake as soon as a request is classified as
  needing the browser, a file or a command, not when the app opens. An email or calendar-only
  question never wakes it.
- **Web Bot Auth.** Sign the cloud browser's outgoing requests with HTTP message signatures under a
  published key directory, as Cloudflare's signed-agents programme defines. Start from Cloudflare's
  open-source `web-bot-auth` code. Registration with Cloudflare is a developer step.
- **Parking idle browsers.** Grok parks a screen after 30 idle minutes, or 5 when free memory
  drops under 15%, at most 5 per tick. Atlas parks idle task browsers the same way, with their
  page note kept so they reopen where they were.

### Fast-wake trial

- **Setup.** One `m8i.xlarge` with nested virtualization, in a disposable setup apart from
  production, running **`e2b-dev/runtime`** (Apache-2.0, the self-hosted "Embed" edition) with
  E2B's desktop template. The guest is the Debian 13 image with Atlas's cloud computer service.
- **Measurements:**
  - paused → browser usable and still signed in (p50, p95), over many cycles across at least three
    days;
  - pause time, snapshot size, failures, and cost per user.
- **Result.** It goes into a new decision record:
  - **Switch** if p50 is 5 s or less and nothing is lost.
  - **Otherwise** stay on EC2 stop and start.
- **Not touched.** The trial doesn't change production. Code copied from E2B carries its notice in
  `THIRD_PARTY_NOTICES.md`.

## Testing Decisions

- **What a good test does:** it drives the system the way the engine or the user does and checks
  what comes back or what the page shows. It never checks internal calls. Secrets are checked by
  their absence: the value appears nowhere in responses, logs, Traces, snapshots, screenshots or
  stored rows.
- **The seams, from highest to lowest:**
  1. **The cloud computer service's HTTP API**, run against real Chrome and local test pages, as
     the existing sign-in, checkout and protected-field tests do. It covers:
     - saved sign-ins: across tasks, concurrently, after a restart, and through the migration;
     - the Take over exclusion;
     - Secure Form preflight, fill, remap and submit-after-fill;
     - Vault fill by value;
     - password-manager status;
     - captcha attempt results;
     - the page-address note fix;
     - background command notices;
     - CLI logins persisting across commands and being invisible to the browser's user.
  2. **The engine's tools against the fake cloud computer and a scripted model.** It covers:
     - Vault tools and storage, and that no value reaches the model;
     - the sign-in order;
     - reading email codes against the fake Gmail and Microsoft;
     - routine login cards on Approvals, one per site;
     - terminal commands through Auto Review;
     - early wake classification.
  3. **The cloud computer image conformance suite in Docker:** Debian 13, the installed versions,
     gh and ripgrep present, credential isolation between the command user and the browser user,
     and extensions installed.
  4. **Desktop renderer tests:** the Secure Form card (fields, dismiss, do it on the screen, Save to
     Vault or Use once, values never written to chat state) and Settings › Vault.
- **Prior art:**
  - the cloud computer's tests for persisted sign-ins, site accounts (to be rewritten for the new
    model), checkout fills, protected fields, long commands, challenges and inherited browser
    state;
  - the engine's fake cloud computer and fake Google and Microsoft;
  - the conformance credential-isolation check;
  - per_4's Auto Review tests once merged.
- **Real-machine evidence,** recorded rather than tested: the backup restore, the three recovery
  checks, and the fast-wake trial's measurements.

## Out of Scope

- The clicking helper, where a helper drives the browser instead of the main agent. It is designed
  in another session together with the main agent and helpers.
- A separate machine for repository coding jobs.
- A bigger machine or disk. Those are config changes when needed.
- EC2 hibernation, which is dropped.
- Moving production to Firecracker. That follows the trial's decision record.
- Cards in the Vault.
- A Settings list of signed-in sites.
- AWS Lambda MicroVMs, E2B's hosted cloud and any hosted browser.
- Grok's admin rights and open network for commands.
- Passkeys forwarded to the Mac.
- Desktop Office editing on the cloud computer, which stays a known limit.

## Further Notes

- **Depends on per_4.** The terminal-commands part of Auto Review depends on per_4's branch
  `approvals-auto-review` merging first. Every other part is independent of it.
- **Changes needed in the same commit as the code** (AGENTS.md):
  - the invariant on sign-ins and Take over ("For sign-ins, give the user Take over…") gains the
    Secure Form, the Vault and password managers;
  - per_4's Auto Review list gains terminal commands;
  - the ADRs named at the top record each boundary move.
- **Grok's skills are already imported.** The `skills-upgrade` branch has imported Grok's `vault`,
  `sign-in` and `in-chat-forms` skills word for word, each with "Atlas can't do this step yet: the
  password vault" lines, and with Grok's 1Password step deleted. When the Vault, the Secure Form
  and password managers ship, those imported skills are the instructions:
  - remove the can't-do lines;
  - restore the password-manager step (1Password and Bitwarden);
  - map Grok's `Vault` and `RequestUserForm` to Atlas's `vault_*` tools and `request_user_form`;
  - rename "the password vault" to **the Vault**, following the glossary, in the skills-upgrade
    mapping table;
  - remove the card parts of `vault` (no cards, to stay out of PCI scope).

  Don't write a second set of sign-in instructions.
- **Glossary terms** used: Saved sign-ins, Secure Form, Vault, Obsidian vault, Take over, Screen,
  cloud computer.
- **Grok's sources in PR #166:** `COMPUTER.md` and the skills `sign-in`, `vault`, `in-chat-forms`,
  `no-connector-fallback` and `routines`.
