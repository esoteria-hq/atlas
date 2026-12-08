# Atlas privacy policy (text for esoteria.ai/privacy)

Publish everything below the line at https://esoteria.ai/privacy. Before publishing, settle every
`TODO(developer decision)` and every `CHECK:`, and delete those notes. Keep the heading "Google user
data" and give it the anchor `google-user-data`, so the homepage and the app can link straight to it.

Facts checked against the code on 2026-12-08, on `main` plus `vivekvkashyap/google-fewer-scopes`
and `vivekvkashyap/google-connect-notice` (both after merge).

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
- You can delete what Atlas keeps at any time. See "Deleting your data".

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

- **Your AI provider.** Atlas sends the AI model the instructions and the content each task needs.
  You choose the provider in Settings › Model. It is one of OpenAI, Anthropic, OpenRouter (which
  passes the request on to the company that runs the model you picked there), DeepSeek, Moonshot AI
  (Kimi) and Google (the Gemini API), each with your own key; or Anthropic through your own Claude
  subscription; or OpenAI through your own ChatGPT subscription; or a model server you run yourself.
  The provider handles that data under its own terms with you.
- **The web.** When Atlas searches the web or opens a page for you, the search words go to the
  search service and the page's website sees the visit. With no search key set, Atlas searches with
  DuckDuckGo and opens pages in its own browser on your computer.
- **Services you turn on.** Some features use a service only after you add that service's own key
  to Atlas's key file. Each is named in "Who receives your Google data" below.
- **Apps you connect.** When you ask Atlas to act in one of your apps (post in Slack, update a
  CRM), it sends that app what the action needs.

## Google user data

This section is about the data Atlas gets from your Google account when you use Connect Google. It
applies on top of the rest of this policy, and where they differ, this section wins.

### When Atlas gets access

Atlas gets access only after you press Connect on Google in Atlas, read Atlas's notice of what it
does with your Google data (what it reads, what it drafts and sends, where it keeps it and which AI
gets it), press "Agree and continue to Google", and then allow access on Google's own page. You can
remove the access at any time (see "Deleting your Google data").

### What Atlas accesses, and what it does with it

| Google permission | What Atlas reads or changes | What for |
| --- | --- | --- |
| Your email address and basic profile (`openid`, `userinfo.email`, `userinfo.profile`) | Your address and name | To show which account is connected, and to know which emails and invites are yours |
| Gmail (`gmail.modify`) | Your email, its attachments, drafts and labels, and your send-as addresses and signature | To find, read and summarize email when you ask; to notice new email you should act on; to write drafts; to send email you approved or allowed; to archive, mark read or unread, star and label email when you ask |
| Google Calendar (`calendar`) | Your calendars, their events and your free and busy times | To answer questions about your schedule, prepare you for meetings, find free time, and create, move, answer or cancel events after you approve (or on its own, if you allowed that for calendar changes) |
| Google Drive (`drive.file`) | Only the files Atlas creates in your Drive | To save the documents, sheets and decks you ask Atlas to make, in a folder named "Atlas", and to read and update them later |
| Google Docs, Sheets and Slides (`documents`, `spreadsheets`, `presentations`) | A document, sheet or deck you give Atlas a link to | To read it, and to change it when you ask |

Atlas doesn't search or list the rest of your Drive. It never deletes or trashes your email or your
Drive files, never changes your Gmail settings (forwarding, filters, delegates) and never shares
your calendar. It cancels a calendar event only when you organized it and you approve the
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

Esoteria doesn't receive your Google data. Atlas shares it only with the services below, only to do
what you asked or turned on, and only as much as the task needs:

1. **The AI provider you chose** (see "The services Atlas sends data to"). This is the only one on by
   default. Atlas's notice names it before you connect Google, and Settings › Model shows it at any
   time. It receives the parts of your email, events and documents that a task needs, to read,
   summarize, draft and decide what to do.
2. **The web search service and websites**, when a task searches the web or opens a link: the
   search words or the link can come from your email (for example, looking up a company that wrote
   to you). With no search key, this is DuckDuckGo and the website itself. With a Tavily key, it is
   Tavily, and Perplexity too with a Perplexity key.
3. **Services you turn on by adding their key to Atlas's key file.** None is on unless you add its
   key:
   - TypeSafe (typesafe.ai), whose model decides whether a new email or calendar change should
     start work in Atlas. It receives that email or event, the words of its thread, and your open
     items, rules and standing checks.
   - OpenAI's image service, when you ask Atlas for a picture. It receives the description and any
     pictures you give as a reference, which can come from your email or Drive.
   - Deepgram, for voice. It turns Atlas's spoken replies into audio (a reply can quote your email
     or calendar), turns your dictation into text, and transcribes meetings if you choose Deepgram
     for that.
   - Google's Gemini API, to watch a video you ask about, such as one attached to an email or saved
     in Drive. It receives the video and the question.
   - Langfuse, to keep records of Atlas's AI calls, which contain the content of those calls, at the
     Langfuse address you set (your own server or your own Langfuse account). It is off unless you
     turn it on.
4. **Other apps you connect, when you ask.** If you ask Atlas to post a summary of an email in Slack
   or note a meeting in your CRM, that app receives what you asked Atlas to put there.

Atlas transfers Google data for no other purpose.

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

- **Disconnect Google and delete what Atlas read.** In Atlas, open Connectors, press Manage on
  Google, press Disconnect, choose "Delete it", then Disconnect. After 30 seconds (time to undo),
  Atlas signs out of your Google account at Google, so Google stops giving it access, and deletes
  what it kept from that account: the changes it noticed in your mail, calendar and files, the
  threads and quotes it read when it first looked through your mail, the passages it read to learn
  from, and the meetings from that calendar it didn't record, with their briefs. It keeps your
  chats, Rolodex and what Atlas knows about you, its cards and its record of what it did, meetings
  it recorded with their write-ups, and the files it put in your Drive (they stay in your Drive). If
  Google can't be reached, Atlas still deletes the data; check
  [your Google Account's third-party connections](https://myaccount.google.com/connections) and
  remove Atlas there to be sure.
- **Forget everything.** In Settings › Privacy, press Forget everything. Atlas deletes every chat,
  what it knows about you and your Rolodex at once. It keeps the addresses of people who asked not
  to be written to (so Atlas never writes to them), your meetings with their write-ups, your
  routines, and your connected apps.
- **Remove Atlas and all its data.** Disconnect Google first. Then run the uninstall command with
  `--remove-data` from the help page linked below. It deletes your whole Atlas profile, including
  chats, Rolodex, memory, sign-ins and keys, and on a Mac the Atlas key in your Keychain.
- **At Google.** You can remove Atlas's access at any time at
  https://myaccount.google.com/connections. Atlas then can't read anything more; what it already
  kept stays on your computer until you delete it as above.

Step-by-step help: `CHECK:` link the published copy of `docs/delete-your-data.md`, for example
https://github.com/esoteria-hq/atlas/blob/main/docs/delete-your-data.md.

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

## Children

Atlas is not meant for children under 16, and we don't knowingly collect data from them.
`CHECK:` the age your lawyer wants.

## Changes to this policy

If we change how Atlas handles your data, we update this page and the date at the top. For a change
to how Atlas uses Google data, we also tell you in the app before it takes effect.

## Contact

Questions about privacy: `CHECK:` privacy@esoteria.ai, or the address you choose.
