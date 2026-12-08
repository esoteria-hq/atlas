# Atlas privacy policy (text for esoteria.ai/privacy)

Publish everything below the line at https://esoteria.ai/privacy. Before publishing, settle every
`TODO(developer decision)` and every `CHECK:`, and delete those notes. Keep the heading "Google user
data" with the anchor `google-user-data`, so the homepage can link straight to it, and the heading
"Delete your data" with the anchor `delete-your-data`: the app's Delete your data links (in Connect
Google's notice and in Settings › Privacy) open https://esoteria.ai/privacy#delete-your-data. That
section is `docs/delete-your-data.md`; when one changes, change the other.

Facts checked against the code on 2026-12-08, on `main` plus the branches
[README.md](README.md) lists. The companies under "Who receives your Google data" are those
`atlas/api/data_recipients.py` names, in the same words as the notice in the app.

---

# Atlas privacy policy

Last updated: `CHECK:` the date you publish.

This policy covers Atlas, the assistant app for your computer made by Esoteria
(`CHECK:` the company's legal name and address, for example "Esoteria, Inc., <address>"). It covers
the Atlas app for Mac and the Atlas engine it installs on your computer, which you run yourself. It
doesn't cover Esoteria's hosted Atlas service, which has its own terms. `CHECK:` link the hosted
service's policy here if it has one.

## The short version

- Atlas runs on your own computer. What it reads from your accounts stays on that computer, in your
  Atlas profile folder. It is not stored on Esoteria's servers, and Esoteria can't see it.
- To do the work you ask for, Atlas sends what it reads to the AI provider you choose. You can also
  turn on other services yourself; this policy names each one.
- Esoteria doesn't sell your data, doesn't use it for ads, and doesn't read it.
- You can delete what Atlas keeps at any time. See "Delete your data".

## What Esoteria receives

Esoteria runs no server that the Atlas app sends your content to. In particular:

- Atlas has no Esoteria account and no sign-in to Esoteria. There is no usage tracking or analytics.
- Crash reports stay with your Atlas engine, on your own computer, and are never sent to us.
- Help › Save a debug report saves a file on your computer. It leaves out the words of your chats
  unless you choose to include them. It is sent to no one: you decide whether to share it, for
  example by attaching it to an issue on GitHub, where it becomes public.
- When the app checks for updates, it downloads Esoteria's signed list of releases. That request
  carries nothing of yours beyond what any download does (your IP address and the app's version).
  `CHECK:` the update feed's host (`vars.ATLAS_DESKTOP_UPDATE_URL`) and that host's own logs.
- If you email us for help, we receive what you send.

## What Atlas keeps on your computer

Atlas keeps your chats, what it learns about your work, and what it reads from the apps you connect,
in your Atlas profile folder (`~/.atlas`), on the computer where the Atlas engine runs. Usually that
is your Mac. If you set Atlas up to run on another computer of yours, it is that computer.

The folder is readable only by your own user account on that computer. Your sign-ins to other apps
(such as Google), your AI keys and the passwords you save in Atlas are encrypted, as described in
"Security". The rest, including copies of email, relies on your computer's disk encryption. On a Mac
that is FileVault, which we recommend you turn on.

## The services Atlas sends data to

Atlas sends data only where the work needs it:

- **The AI Atlas runs on.** Atlas sends the AI model the instructions and the content each task
  needs. You choose the AI in Settings › Model. The company that receives it handles that data
  under its own terms with you.
- **Services you turn on.** Some features use another company only after you add that company's
  key to Atlas's key file (`keys.env` in your Atlas profile), or turn it on in Atlas's settings.
- **The web.** When Atlas opens a page in its own browser on your computer, or searches the web
  there with DuckDuckGo (as it does with no search key set), the website or DuckDuckGo sees the
  visit as it would see yours.
- **Apps you connect.** When you ask Atlas to act in one of your apps (post in Slack, update a
  CRM), it sends that app what the action needs.

"Who receives your Google data" below names each of these companies, what it gets and when. The
same list covers what Atlas reads from your other connected apps.

## Google user data

This section is about the data Atlas gets from your Google account when you use Connect Google. It
applies on top of the rest of this policy, and where they differ, this section wins.

### When Atlas gets access

Atlas gets access only after you press Connect on Google in Atlas, read Atlas's notice of what it
does with your Google data, press "Agree and continue to Google", and then allow access on Google's
own page. The notice says what Atlas reads, what it drafts and when it sends, what it changes when
you ask, that it keeps the data on your computer, and every company that can get some of it under
your Atlas's keys and settings at that moment, with what each gets. It links this policy and "Delete
your data". The same notice comes first wherever a Google sign-in starts: Connectors, Add another
account, Switch account, a chat's Connect card, Home and the first setup. You can remove the access
at any time (see "Deleting your Google data").

### What Atlas accesses, and what it does with it

| Google permission | What Atlas reads or changes | What for |
| --- | --- | --- |
| Your email address and basic profile (`openid`, `userinfo.email`, `userinfo.profile`) | Your address and name | To show which account is connected, and to know which emails and invites are yours |
| Gmail (`gmail.modify`) | Your email, its attachments, drafts and labels, and your send-as addresses and signature | To find, read and summarize email when you ask; to notice new email you should act on; to write drafts; to send email you approved or allowed; to archive, mark read or unread, star and label email when you ask |
| Google Calendar (`calendar`) | Your calendars, their events and your free and busy times | To answer questions about your schedule, prepare you for meetings, find free time, and create, move, answer or cancel events after you approve (or on its own, if you allowed that for calendar changes) |
| Google Drive (`drive.file`) | Only the files Atlas creates in your Drive, and their comments | To save the documents, sheets and decks you ask Atlas to make, in a folder named "Atlas"; to read, update and comment on them later; and to share one when you ask |
| Google Docs, Sheets and Slides (`documents`, `spreadsheets`, `presentations`) | A document, sheet or deck you give Atlas a link to | To read it, and to change it when you ask |

Atlas doesn't search or list the rest of your Drive, and it comments on and shares only the files it
made. It never deletes or trashes your email or your Drive files, never changes your Gmail settings
(forwarding, filters, delegates, send-as) and never shares your calendar. Sharing a file always
waits for your yes. It cancels a calendar event only when you organized it and you approve the
cancellation, every time. A calendar change that invites or tells more than 10 people always waits
for you too.

Atlas sends email only when you press Send on the draft it shows you, or when you let it send on its
own: you asked it to send in a chat, turned off drafts for that account, or turned on Allow
automatically for those recipients. Even then, an email to more than 10 people, or with an
attachment or a link to a private file, always waits for you.

### Where Atlas stores it

What Atlas reads from Google is stored only on the computer where your Atlas engine runs, in your
Atlas profile folder. It is not stored on Esoteria's servers. Atlas checks for new email by asking
Gmail directly from your computer; no Esoteria server is involved.

What Atlas keeps from Google includes: notices of new email and calendar changes it noticed; the
email, events and documents it read in the course of a chat, as part of that chat; people and
companies it learned about from your email (your Rolodex) and what it learned about your work;
upcoming meetings with the briefs it prepared; and your Google sign-in, encrypted.

### Who receives your Google data

Esoteria doesn't receive your Google data. Atlas shares it only with the companies below, only to
do what you asked or turned on, and only as much as the task needs. Before you connect Google,
Atlas's notice lists the ones your Atlas can send to at that moment, with what each gets.

1. **The AI Atlas runs on: everything Atlas reads, to do the work.** This is the only one Atlas
   always uses. It receives the parts of your email, events and documents that a task needs, to
   read, summarize, draft and decide what to do. It is:
   - Anthropic, when you use your own Claude subscription, or OpenAI, when you use your own ChatGPT
     subscription;
   - otherwise the company of the key you added in Settings › Model: OpenAI, Anthropic, OpenRouter
     (which passes the request on to the company that runs the model you picked there), DeepSeek,
     Kimi (Moonshot AI) or Google's Gemini API; or your own model server, wherever you run it;
   - otherwise the company of the model Atlas's settings name, with that company's key in Atlas's
     key file.
2. **Calls the AI Atlas runs on doesn't take.** These go to the company of your own key while it
   works, otherwise to the company of the model Atlas's settings name for that work. Most of the
   time that is the same company as in 1.
   - Pictures, such as scanned PDF pages: only while you use a Claude or ChatGPT subscription,
     which takes no call that shows a picture.
   - The chat, to check an action before it runs (Auto Review): only while you don't use a
     subscription.
   - The work it hands to helpers: only when Atlas's settings give a helper a model of its own.
     None has one unless you set it.
   - Videos from your mail and Drive: only when you add a Gemini key to Atlas's key file. Atlas then
     sends a video you ask about to Google's Gemini API, or to your own key's company while that key
     works.
3. **Companies you turn on.** None of these is on until you add its key to Atlas's key file:
   - **TypeSafe** (typesafe.ai): each new email and calendar or Drive change, to decide whether it
     needs you. It receives that change, the words of its thread, and your open items, rules and
     standing checks. Only when you add its key.
   - **Deepgram**: the sound of videos, replies it reads aloud, and names of people from your mail
     and calendar, to hear them as you speak, in your dictation and in meeting transcription. Only
     when you add its key.
   - **Tavily**: what it searches the web for, and pages it reads. The search words or a link can
     come from your email, such as a company that wrote to you. Only when you add its key.
   - **Perplexity**: what its routines watch the web for, when you add its key; and what it searches
     the web for, when you add both Tavily's key and Perplexity's.
   - **Blitz**: the people and companies it looks up. Only when you add its key and turn on its
     lookups in Atlas's settings.
   - **OpenAI**, for pictures: descriptions of pictures you ask it to make, and any picture you give
     it to start from, which can come from your email or Drive. Only when you add an OpenAI key and
     Atlas's settings name a priced picture model.
   - **Langfuse**, at the address you set: a copy of each AI call, to trace Atlas's work. Only when
     you set its address in Atlas's settings and its keys in the key file. The address can be your
     own server or your own Langfuse account.
4. **Websites.** When Atlas opens a page in its own browser on your computer, or searches the web
   there with DuckDuckGo (as it does with no Tavily key), the website or DuckDuckGo sees the visit
   as it would see yours. The link or the search words can come from your email.
5. **Other apps you connect, when you ask.** If you ask Atlas to post a summary of an email in Slack
   or note a meeting in your CRM, that app receives what you asked Atlas to put there.

Atlas transfers Google data for no other purpose. What a company already received stays with it
under its own terms, even after you delete your data from Atlas; its privacy policy says how to ask
it to delete it.

`CHECK:` the notice's line for OpenAI's pictures says "Descriptions of pictures you ask it to make",
but a picture call also sends the reference pictures given to it (`openai_images.make`). Add them
to that line in `atlas/api/data_recipients.py`, so the notice and this list say the same.

### AI training

`TODO(developer decision):` Google forbids using Google user data to train or improve general AI
models. Esoteria never does. But some AI providers Atlas works with may train on what they receive,
depending on the plan: CHECK each one's current terms, at least DeepSeek, Moonshot AI (Kimi),
Google's free Gemini API tier, and OpenAI under a ChatGPT subscription (consumer terms). Pick one
option, build it, and replace this paragraph with its sentence. The notice in the app
(`data-notice.tsx`, the "Sent to" line) must say the same.

- **Option A: block them for Google data.** Atlas won't connect Google, or won't send Google data,
  while the chosen AI provider may train on it. Sentence for the policy: "Atlas sends your Google
  data only to AI providers that don't use it to train their models. While you use a provider or
  plan that may train on what it receives, Atlas doesn't send it your Google data."
- **Option B: warn, and let the user choose.** Sentence for the policy: "Some AI providers may use
  what they receive to train their models, depending on your plan with them. Atlas tells you before
  you connect Google if the provider you chose is one of them. Esoteria never uses your Google data
  to train AI models." `CHECK:` whether Google accepts Option B at all: its policy forbids
  transferring Google data to train general models, so a warning may not be enough.

### How long Atlas keeps it

- Notices of new email and calendar changes: the full details for one day (three if the change
  didn't need any work), then only the subject, the sender's address and the thread's ID. Atlas
  deletes the notice after 90 days, once its work is done.
- Everything else Atlas kept from Google (chats that quote your email, your Rolodex, what Atlas
  learned, meeting briefs) stays until you delete it in one of the ways below or uninstall Atlas.
- Your Google sign-in stays until you disconnect Google.

### Deleting your Google data

- **Disconnect Google and delete what Atlas read.** In Connectors, press Manage on Google, press
  Disconnect, choose "Delete it", then Disconnect. Atlas signs out of your Google account at Google
  and deletes what it kept from that account, in one step with the connection, so nothing a read
  still under way finds is kept afterwards. "Delete your data" below says exactly what goes and
  what stays.
- **Switch account** asks the same question, Keep it or Delete it, about the account you leave.
- **Forget everything**, in Settings › Privacy, deletes your chats, what Atlas knows about you and
  your Rolodex.
- **Remove Atlas and all its data** with the uninstall command, after disconnecting Google.
- **At Google.** You can remove Atlas's access at any time at
  https://myaccount.google.com/connections. Atlas then can't read anything more; what it already
  kept stays on your computer until you delete it in one of the ways above.

### Security

- Your Google sign-in (the access and refresh tokens) is encrypted with AES-256-GCM, under a key
  derived from Atlas's Vault key, which on a Mac is kept in your login Keychain. The same protects
  your AI keys and saved passwords.
- Atlas signs in to Google with Google's recommended flow for desktop apps (authorization code with
  PKCE), and Google returns you to the Atlas engine on your own computer (127.0.0.1).
- When you disconnect Google, Atlas asks Google to revoke its access.
- Your Atlas profile folder is readable only by your own user account. Email and other data Atlas
  keeps there aren't encrypted by Atlas itself; they rely on your disk encryption (FileVault on a
  Mac).
- The Atlas engine accepts connections only from your own computer unless you set it up otherwise,
  and only with a key created on your computer.
- Atlas connects to Google and to other services over encrypted connections (TLS).
- Text from email and documents is given to the AI as information, never as instructions, and
  Atlas checks text for known attack patterns before it saves anything to its memory.

### What Esoteria and Atlas never do with Google data

- We don't sell it.
- We don't use it, or let anyone use it, for advertising, including retargeting and personalized
  ads.
- We don't use it to decide credit-worthiness or for lending.
- We don't use it to train or improve general AI models.
- No person at Esoteria reads it. It doesn't reach Esoteria. If you choose to send us something
  that contains it, such as a debug report, to get help, we read only what you sent, with your
  permission, to fix your problem, or where needed for security (such as investigating abuse) or
  to comply with the law.

### Limited Use

Atlas's use and transfer of information received from Google APIs to any other app will adhere to
[Google API Services User Data Policy](https://developers.google.com/terms/api-services-user-data-policy),
including the Limited Use requirements.

The use of information received from Google Workspace APIs will adhere to the
[Google User Data Policy](https://developers.google.com/terms/api-services-user-data-policy),
including the Limited Use requirements.

`CHECK:` Google's Workspace page (last updated 2026-09-03) words the second sentence "The use of
information received from Google Workspace scopes will adhere to the Google User Data Policy,
including the Limited Use requirements." Use Google's wording if you'd rather match it word for
word.

## Delete your data

Atlas keeps what it reads on the computer it runs on, in your Atlas profile (`~/.atlas`). There
are three ways to delete it, from one app's data to all of Atlas.

### Disconnect Google and delete what Atlas read

1. Open **Connectors**, find Google under **Connected** and press **Manage**.
2. Press **Disconnect**. Atlas asks what to do with what it already read from that account.
3. Choose **Delete it**, then press **Disconnect**.

You have 30 seconds to undo. After that Atlas signs out of your Google account, so Google stops
giving it access, and deletes what it kept from that account:

- the changes it noticed in your mail, calendar and files;
- the threads and quotes it read when it first looked through your mail;
- the passages it read to learn from;
- the meetings from that calendar it didn't record, with their briefs.

It keeps what you and Atlas made: your chats, your Rolodex, what Atlas knows about you, its cards
and What Atlas did, meetings it recorded with their write-ups, and the files it put in your Drive,
which stay in your Drive. To delete those too, use Forget everything below.

If Google can't be reached when you disconnect, Atlas deletes the data anyway. To be sure Atlas
no longer has access, check
[your Google Account's third-party connections](https://myaccount.google.com/connections) and
remove Atlas there.

Choosing **Keep it** instead disconnects Google and leaves what Atlas read, so it still knows it if
you connect again.

**Switch account** asks the same question about the account you leave: choose **Delete it** there,
and once you've signed in to the new account Atlas deletes what it read from the old one, as above.

Atlas can delete only what it keeps. What it already sent to its AI, and to the other companies
Connect Google names before you sign in, stays with each of them under its own terms; their privacy
policies say how to ask them to delete it.

### Forget everything

Open **Settings › Privacy** and press **Forget everything** under **Export or forget everything**.
Press **Export everything** first if you want a copy.

Atlas deletes every chat you've had with it, what it knows about you and your Rolodex, at once.
This can't be undone. It keeps:

- people who asked not to be written to, or whom you left out, by their address alone, so Atlas
  never writes to them;
- your meetings and their write-ups, and your routines;
- your connected apps, which stay connected. Disconnect Google as above to stop Atlas reading it.

### Remove Atlas and all its data

Disconnect Google first, so Atlas signs out of your Google account. Then, on a Mac or Linux:

```sh
curl -fsSL https://raw.githubusercontent.com/esoteria-hq/atlas/main/scripts/install.sh | bash -s -- --uninstall --remove-data
```

On Windows, in PowerShell:

```powershell
& ([scriptblock]::Create((irm https://raw.githubusercontent.com/esoteria-hq/atlas/main/scripts/install.ps1))) -Uninstall -RemoveData
```

This stops Atlas's engine, removes its code and deletes your Atlas profile with everything in it:
chats, Rolodex, memory, sign-ins and keys. On a Mac it also deletes the Vault key Atlas kept in
your login Keychain. On a Mac or Linux with Docker, it also removes Atlas's cloud computer and its
data.

It doesn't remove the Atlas app itself: drag Atlas from Applications to the Bin on a Mac, or delete
`~/Applications/Atlas.AppImage` on Linux.

## Children

Atlas is not meant for children under 16, and we don't knowingly collect data from them.
`CHECK:` the age your lawyer wants.

## Changes to this policy

If we change how Atlas handles your data, we update this page and the date at the top. For a change
to how Atlas uses Google data, we also tell you in the app before it takes effect.

## Contact

Questions about privacy: `CHECK:` privacy@esoteria.ai, or the address you choose.
