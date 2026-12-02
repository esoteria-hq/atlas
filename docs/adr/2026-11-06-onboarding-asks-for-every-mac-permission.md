# Onboarding asks for every Mac permission, and Glances starts on

Status: accepted; partly replaced by
`2026-11-13-onboarding-asks-for-folders-and-requires-four.md` (only four rows are required, and
the folders are asked for in Full Disk Access's place).

A Mac permission Atlas waits to ask for comes at a bad moment: the four folder prompts at some
random time after onboarding (Files starts on), the meeting audio prompt and a browser's
Automation prompt in the middle of the first call Atlas records. So Let Atlas in asks for every
permission up front, seven rows, and Open Atlas waits until each is allowed: Microphone,
Accessibility, Input Monitoring, Screen Recording, Meeting audio, Calls in your browser and Full
Disk Access. A row this Mac can't read (no helper, an older macOS) never holds anyone, so a user
is never stuck on something they can't fix. Full Disk Access stands in for the four folder prompts, since it covers them
and also unlocks iMessage and Commands. Contacts, Notes, Mail and Messages stay with their apps,
asked when each is switched on (in Connectors or Settings › Permissions), and notifications stay
macOS's own first-use prompt. Glances is on for every Mac and no longer asked: it needs only
Accessibility, which onboarding already asks for, and Settings › Privacy turns it off.

Seven things here are not obvious from the code:

- macOS has no public way to read or ask for meeting audio (a process tap records silence when
  refused, with no error). The helper reads and asks through TCC.framework's own functions,
  loaded at run time, as other Mac recorders do; where they are missing the row hides.
- Turn on first clears Atlas's own switch from System Settings' list (`tccutil reset`), because a
  switch an older Atlas left there reads on, holds the old signature, and stops macOS asking
  again (live 2026-10-22 the user had to press −, then +). It clears at most once a launch, before
  that switch's first ask: a later Turn on finds Atlas listed, where macOS shows no prompt, so it
  opens the switch's page instead, and clearing again could take a switch just turned on (Loop
  and Screenpipe clear the same way). Automation is never cleared: its reset takes every app's
  with it.
- Every read is fresh: a helper started for the read (`atlas-helper permissions-now`) answers,
  because the running helper keeps the first answer AXIsProcessTrusted and
  CGPreflightScreenCaptureAccess gave it (live 2026-11-06 Accessibility and Input Monitoring
  stayed off until Atlas reopened; AltTab's `SystemPermissions.swift` measures the same cache).
  When one of the helper's switches turns on, main restarts the running helper, which takes it
  in, so only Full Disk Access ever needs Atlas reopened. AltTab instead reads through TCC's
  private `TCCAccessCheckAuditToken`; a fresh process needs no private call.
- Files never opens Desktop, Documents, Downloads or iCloud Drive without Full Disk Access: opened
  without it, each brings up its own macOS prompt (live 2026-11-06, three at once), so until it is
  on every folder simply waits. A user who once allowed the folders one by one but never Full
  Disk Access has Files paused until they turn it on.
- Atlas never asks for a permission on its own; only the user's press does (it once asked
  Dictate's four at every launch, over Let Atlas back in).
- A lost permission stays on Let Atlas back in, launch after launch, until it is back on or the
  user presses Not now; told once, it vanished on the very reopen the page offered.
- A Mac kept before Glances started on gets it switched on once (`glances_defaulted` in
  device.json), so one the user turns off after stays off.

## Considered options

- **Ask each permission when its feature first needs it** (as before). Fewer rows in onboarding,
  but the prompts land mid-call or at random, and a refused meeting audio prompt silently records
  one side of a call.
- **Require only the keys' three and let the user skip the other four.** No one could be stuck on
  Full Disk Access (System Settings, maybe + to add Atlas, then a reopen) or on a browser that
  isn't open, but anyone who skipped would meet the prompts later, mid-call; the user chose every
  row required, with the onboarding page easy to change back.
- **Ask for the four folders instead of Full Disk Access.** Gentler, since Full Disk Access hands
  over the whole disk and needs System Settings and a reopen, but it is four prompts for Files
  alone, and iMessage and Commands still need Full Disk Access later.
- **Keep Glances off until turned on.** The more private default; the user chose on for everyone,
  with the switch to turn it off.
