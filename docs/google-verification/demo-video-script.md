# Demo video script

One continuous screen recording, narrated in English, uploaded to YouTube as **Unlisted** (not
Private: Google's reviewers can't open a private video). Aim for 6 to 9 minutes. Record on the
signed Mac release build cut after every branch [README.md](README.md) lists is merged, and signed
with the new project's desktop client: the scope list, the notice, Disconnect's Keep it or Delete it
and Sign out all come from those branches.

Google asks the video to show: the whole sign-in flow, the same app name and branding as the
console, the consent screen in English with exactly the scopes submitted, the OAuth client ID in
the browser's address bar, and each sensitive and restricted scope's feature in use. Each scene
below says which of these it covers. Write down the time each scene starts; the `[mm:ss]` places in
[scope-justifications.md](scope-justifications.md) and
[verification-form.md](verification-form.md) need them.

## Prepare beforehand

1. **A clean Atlas.** Create a new macOS user account for the recording, log in to it, and install
   the release build there, so Atlas starts with an empty profile and no earlier connections. Don't
   use a profile with real data in it, or the profile at `~/.atlas` of anyone's own account.
2. **The test Google account.** A Google account made for the demo, never a real person's. A
   personal gmail.com account works; a Workspace account must allow third-party apps. Prepare in it:
   - An email thread from a second test account, "Dana Lee", about a contract, with two or three
     messages, the last one asking to meet on Thursday.
   - A newsletter email, unread, in the inbox (send it from the second account with a newsletter
     subject, such as "Acme Weekly: December issue").
   - A Google Doc made in Google Docs, not by Atlas, named "Team plan Q1", with a few paragraphs.
   - A Google Sheet made in Google Sheets, named "Pipeline", with a header row (Company, Stage,
     Value) and two rows.
   - A Google Slides deck made in Google Slides, named "Kickoff", with a title slide.
   - Two or three calendar events tomorrow, and Thursday afternoon free.
   - In https://myaccount.google.com/connections, no earlier grant to Atlas (remove one if there).
3. **The second test account (Dana).** Signed in to a second browser profile, to show mail arriving.
4. **An AI key with a spend cap.** A key for the provider the policy names as acceptable, with a
   small monthly limit set at the provider (for example 20 USD). Add it in Atlas's onboarding or
   Settings › Model. `TODO(developer decision)`: use a provider that will stay allowed under the
   AI training decision in [privacy-policy.md](privacy-policy.md). Add no other key to Atlas's key
   file, so the notice's "Sent to" names that one company and nothing else.
5. **The screen.** English for macOS and the browser. 1920 by 1080 or larger, the Atlas window and
   the browser side by side or switched between. Turn on Do Not Disturb. Close other apps and tabs.
   Make the address bar's text large enough to read (browser zoom 125% helps).
6. **A rehearsal.** Run the whole script once and delete what it made, then reset: remove Atlas at
   https://myaccount.google.com/connections, restore the newsletter to the inbox as unread, and
   delete the event and Drive files Atlas made. Atlas's answers come from the AI model, so a step
   may take a second try; re-record a scene rather than cut inside it.

## Scenes

### 1. What Atlas is (0:00)

Show: the esoteria.ai homepage, then the Atlas window on Home.

Say: "This is Atlas, made by Esoteria. Atlas is an assistant that runs on the user's own Mac. The
user asks it in a chat to work through their email, calendar and documents. This video shows how a
user connects their Google account, and how Atlas uses each Google permission it asks for."

Optional, recommended: show Google Cloud console › Google Auth Platform › Clients in the Mac app's
own project, with the Atlas desktop client's ID, and say "This is the OAuth client the Atlas Mac app
uses." It lets the reviewer
match the ID in scene 4.

### 2. Who gets the data (Settings › Model)

Click: the account row at the bottom of the left rail (the user's initials) › Settings › Model.

Show: the AI provider in use.

Say: "Atlas sends what it reads to the AI provider the user chooses here, to do the work. Atlas
keeps the data on this Mac."

### 3. Connectors, Google, the notice

Click: the account row at the bottom of the left rail › Connectors. Find Google under Communication
(its tile reads "Gmail, Calendar, Drive, Docs, Sheets, Slides") and press it.

Show: the Connect Google drawer, and hold on the notice for five seconds. It says:

- "Before Google asks for your OK, here's what Atlas does with your Google data."
- Reads: "Your Gmail and Calendar, the Drive files Atlas makes, and your Docs, Sheets and Slides"
- Drafts: "Emails and invites. It sends only what you asked for or said yes to, unless you let it
  send on its own."
- Changes: "When you ask, it edits your Docs, Sheets and Slides; adds, moves and cancels events and
  answers invites; labels and archives mail; and makes files in Drive, sharing only ones it made.
  It never deletes your mail or files."
- Keeps it: "On this Mac"
- Sent to: "<the provider>, the AI Atlas runs on: everything Atlas reads, to do the work." and under
  it "Change the AI in Settings › Model." With another key in the key file, each other company has a
  line of its own here, saying what it gets.
- "You can disconnect any time, and choose then whether Atlas deletes what it read."
- The links Privacy policy, Delete your data and esoteria.ai, and the keys "Agree and continue to
  Google" and "Not now".

Click: Privacy policy. Show the policy open in the browser at its "Google user data" section for a
few seconds, then return to Atlas. Click: Delete your data. Show the policy's "Delete your data"
section, then return to Atlas.

Say: "Before Google's page opens, Atlas says what it reads, what it drafts and sends, what it
changes when asked, where it keeps the data, and every company that gets some of it, here only the
AI it runs on. It links our privacy policy and how to delete your data. Nothing starts until the
user presses Agree."

Click: Agree and continue to Google.

Show: Atlas's line "Finish signing in in your browser. Atlas opened Google in a new tab: you sign in
there, never here, and Atlas never sees your password."

### 4. Google's consent screen (covers: client ID, app name, English, full scope list)

Show, in the browser:

1. Google's account chooser. Pick the test account.
2. Until Google verifies the app, Google shows its unverified-app warning. Say "This is the warning
   Google shows while the app is under review", click Advanced, then "Go to Atlas".
3. **Pause on the address bar.** Click into it and move along the URL until `client_id=` and its
   value are on screen; hold for three seconds. Say "The client ID in the address bar is the Atlas
   desktop client's."
4. **Pause on the app name.** The consent screen says "Atlas wants access to your Google Account"
   (or Google's current words with the name Atlas). Hold for three seconds.
5. **Language.** Open the language menu at the bottom left of Google's page and show "English
   (United States)" selected.
6. **The full scope list.** Scroll slowly through every permission. Google lists them with tick
   boxes. Press "Select all" so every box is ticked, and say each one aloud:
   - "Read, compose, and send emails from your Gmail account" (gmail.modify)
   - "See, edit, share, and permanently delete all the calendars you can access using Google
     Calendar" (calendar)
   - "See, edit, create, and delete only the specific Google Drive files you use with this app"
     (drive.file)
   - "See, edit, create, and delete all your Google Docs documents" (documents)
   - "See, edit, create, and delete all your Google Sheets spreadsheets" (spreadsheets)
   - "See, edit, create, and delete all your Google Slides presentations" (presentations)
   - your name, email address and profile (openid, userinfo.email, userinfo.profile)

   `CHECK:` Google's exact words on the day; read what the screen says, not this list.
7. Press Continue.
8. Show the browser page headed "Connected": "... is connected. You can go back to Atlas."

### 5. Back in Atlas

Show: the toast "Connected as <test address>." and Google under Connected in Connectors with the
account's address.

Say: "Google is connected. Atlas keeps the sign-in encrypted on this Mac."

### 6. Gmail: read and summarize (gmail.modify)

Click: New chat. Type: "Summarize my email thread with Dana Lee about the contract."

Show: Atlas searching and reading the mail, then its summary. Switch to Gmail on the web with the
same thread open.

Say: "Atlas reads and searches Gmail to answer. The same thread is in Gmail."

### 7. Gmail: draft, and save the draft in Gmail (gmail.modify)

Type: "Draft a reply to Dana saying Thursday at 2pm works, and save it as a draft in my Gmail."

Show: the draft in Atlas, then Gmail › Drafts with the same draft.

Say: "Atlas writes drafts, and can put them in the user's Gmail drafts."

`CHECK:` whether Atlas answers this with a draft card, a Gmail draft, or both; if it shows only the
card, ask "save that draft in Gmail" as a second message.

### 8. Gmail: ask before sending, then send (gmail.modify)

Type: "Reply to Dana that Thursday at 2pm works."

Show: the email card with its Send key ("Send to Dana") and Discard. Hold for three seconds. Say
"Atlas asks before it sends. Nothing goes until the user presses Send." Press Send.

Show: the reply in Gmail › Sent, and arriving in Dana's inbox in the second browser profile.

### 9. Gmail: archive, mark read, label (gmail.modify)

Type: "Archive the Acme Weekly newsletter and mark it read." Then: "Put the Dana thread under a
label called Contracts."

Show: Gmail on the web: the newsletter gone from the inbox and read in All Mail; the Dana thread
under the Contracts label.

Say: "Changing labels is how Gmail archives, marks read and files mail. Atlas does this when the
user asks."

Type: "Delete the Acme Weekly newsletter."

Show: Atlas answering that it can't delete mail.

Say: "Atlas never deletes or trashes mail. Its code refuses it."

### 10. Calendar: read (calendar)

Type: "What's on my calendar tomorrow?"

Show: the answer, then Google Calendar on the web with the same events.

### 11. Calendar: find time and create (calendar)

Type: "Find 30 minutes on Thursday afternoon and invite Dana, with a Google Meet link."

Show: the calendar card with the time and the guest, and its Book key. Say "Calendar changes wait
for the user's yes." Press Book. Show the event in Google Calendar with Dana as a guest and a Meet
link. Say "Google Calendar adds the Meet link to the event; Atlas asks for no Meet permission."

### 12. Drive: files Atlas makes (drive.file)

Type: "Write a one-page summary of the Dana contract thread as a Google Doc in my Google Drive. Also
make a Google Sheet listing tomorrow's meetings, and a three-slide Google Slides deck for the
Thursday meeting."

Show: Atlas's links to the three files, then Google Drive on the web with the folder "Atlas" holding
them. Open the Doc.

Say: "Atlas saves what it makes in a folder named Atlas in the user's Drive. With drive.file it can
see only the files it made."

### 13. Docs, Sheets, Slides the user already has (documents, spreadsheets, presentations)

Copy the link of "Team plan Q1" from Google Docs. Type: "Summarize this document: <link>"

Show: the summary.

Copy the link of "Pipeline". Type: "Add a row to this sheet: Northwind, Proposal, 12000. <link>"

Show: the Sheet on the web with the new row.

Copy the link of "Kickoff". Type: "Change the title of the first slide to Kickoff, January. <link>"

Show: the deck on the web with the new title.

Say: "Users give Atlas links to their own documents, sheets and decks. drive.file can't open files
Atlas didn't make, so Atlas uses the Docs, Sheets and Slides permissions for these, and only for the
files the user links."

### 14. Disconnect and delete

Click: account row › Connectors › Google › Manage › Disconnect.

Show: "Atlas stops reading Google, and you can connect it again any time.", then the choice under
"What Atlas already read":

- Keep it: "What Atlas read stays, so it still knows it if you connect again."
- Delete it: "Atlas also deletes what it kept from this account: the changes it noticed in your
  mail, calendar and files, the passages it quoted, and the meetings it didn't record, with their
  briefs. Your chats, Rolodex and memory stay; Forget everything in Settings › Privacy deletes
  those. What the AI and other companies already got stays with them, under their own terms."

Choose Delete it and hold on its words. Press Disconnect.

Show: Google leaving Connected after the 30-second undo, then
https://myaccount.google.com/connections without Atlas.

Say: "Disconnecting signs Atlas out at Google, and Delete it removes what Atlas kept from the
account. Switch account asks the same question about the account it leaves."

### 15. Settings › Privacy

Click: account row › Settings › Privacy.

Show: Export everything and Forget everything, then the Esoteria group with Privacy policy, Delete
your data and Website. Press Privacy policy's Open; show the policy's Google user data section and
its Limited Use statement.

Say: "The privacy policy and how to delete your data are linked from the app and from esoteria.ai.
Forget everything deletes the user's chats and what Atlas knows."

### 16. Sign out

Click: account row › Settings › Account › Sign out of Atlas.

Show: the confirm's three lines, and hold for three seconds:

- "Every window signed in with this key stops working at once: this one, and any on other computers
  connected to this Atlas."
- "On this Mac, Atlas also deletes what it kept for you here: drafts, Glances not yet sent, saved
  copies of pages, and its log. A meeting still recording stops and is saved to your Atlas first,
  with any recording waiting to be sent; one that can't be sent is deleted. Your chats, what Atlas
  knows and your connections stay in your Atlas."
- "To come back, press Sign in on this Mac."

Press it. Show the signed-out screen, "This computer is signed out.", then press Sign in on this Mac
and show Atlas open again.

Say: "Sign out ends the app's session with the Atlas engine and clears what the app kept on this
Mac."

`CHECK:` Sign in on this Mac has been proven only in the Linux verify container so far, not on a
Mac. Rehearse this scene on the release build first; if it fails there, cut the scene and fix it
before submitting.

End.

## Avoid what Google rejects

1. Problem: the consent screen isn't shown whole or isn't in English. Fix: scenes 4.4 to 4.6, with
   the language menu shown.
2. Problem: the client ID isn't visible. Fix: scene 4.3, held long enough to read, and the console's
   Clients page in scene 1.
3. Problem: the app name or logo in the video differs from the Branding page. Fix: record after the
   Branding page is final, and check the consent screen says Atlas with the uploaded logo.
4. Problem: the scopes on the consent screen differ from the Data Access page. Fix: record only
   after both show the same nine, and on a release cut after the merges README.md lists.
5. Problem: a requested scope's feature isn't shown. Fix: scenes 6 to 13 cover every scope; don't
   cut any.
6. Problem: the video is Private, or needs a sign-in. Fix: Unlisted, and open the link in a private
   window to check.
7. Problem: the homepage or privacy policy link fails or doesn't match. Fix: open both from scene 3
   and scene 15; they are the same links the Branding page lists.
8. Problem: the video shows a different build or a developer version. Fix: the signed release in
   the Applications folder, nothing launched from a terminal.
9. Problem: real people's data on screen. Fix: test accounts only.
