# Answers for the Google Cloud console

Ready-to-paste text for Google Auth Platform's Branding, Data Access and Verification Center pages.
Google's form wording changes; match each answer to the closest field. Fill every `[mm:ss]` from
the recorded video and resolve every `CHECK:` before submitting. Reviewer questions cost days, so
these answers say more than the minimum.

## App name

Atlas

## App description

Use wherever the form asks what the app does (Branding's description, Verification Center's "About
your app"):

> Atlas is an AI assistant that runs on the user's own Mac, made by Esoteria. The user installs the
> Atlas app and its engine on their computer and asks Atlas, in a chat, to work through their email,
> calendar and documents: find and summarize email, draft and send replies, archive and label mail,
> answer questions about their schedule, arrange meetings, and write or update documents,
> spreadsheets and presentations.
>
> Atlas connects to Google with the OAuth desktop-app flow (authorization code with PKCE, returning
> to a loopback address on the user's own computer). What Atlas reads from Google is stored only on
> the user's computer, not on Esoteria's servers. To do the work, Atlas sends the content each task
> needs to the AI model provider the user chooses (for example Anthropic or OpenAI, with the user's
> own key). Before Google's consent page, Atlas shows a notice saying what it reads, what it drafts
> and sends, what it changes when asked, where it keeps the data, and every company that can get
> some of it under the user's settings and keys at that moment, with what each gets. It links our
> privacy policy and how to delete your data, and the user must press "Agree and continue to
> Google".
>
> Atlas asks before it sends an email or changes a calendar event, unless the user turned on sending
> on its own for that case; even then, emails to more than 10 people, with attachments or with links
> to private files, and every cancellation, still wait for the user. Atlas never deletes or trashes
> email or Drive files: its code refuses those calls. When the user disconnects Google or switches
> to another Google account, Atlas asks whether to keep or delete what it stored from the account
> it lets go, and revokes its token at Google.

## Which features will you use (restricted scope use case)

If the form asks which kind of app uses the Gmail scope, choose the email productivity option.
`CHECK:` the option's exact name in the form on the day (for example "Productivity" or "Email
productivity"). Google's Workspace API user data policy names "email productivity apps (such as
... providing generative AI summaries)" as an allowed use of Gmail data, which is what Atlas is.

Text for "Describe your use case", if asked:

> Atlas is a personal email and calendar productivity assistant for the user who installs it. It
> reads the user's email to summarize threads and answer questions, drafts replies, sends the
> emails the user approves, and files email (archive, mark read, labels) at the user's request. The
> user is the only person whose data Atlas reads, and the data stays on their computer except for
> what the AI provider they chose needs to do each task, and what a service the user turned on with
> its own key receives. Atlas's notice names each of them before Google's consent page.

## Scopes and how each is used

Paste each scope's "For the form" text from [scope-justifications.md](scope-justifications.md).
Summary, for a field that wants one paragraph for all of them:

> Atlas asks for nine scopes, all in one sign-in. openid, userinfo.email and userinfo.profile:
> showing which account is connected and knowing which emails and invites are the user's.
> gmail.modify: reading and searching email to summarize and answer, creating drafts, sending email
> the user approved, and archiving, marking read and labeling email when the user asks (Atlas never
> deletes or trashes mail; its code refuses those methods). calendar: reading the user's calendar
> list, events and free/busy times, and creating, moving, answering and cancelling events after the
> user approves. drive.file: saving the documents, sheets and decks Atlas makes in a folder named
> Atlas in the user's Drive; Atlas sees no other Drive files. documents, spreadsheets,
> presentations: reading and editing a Google Doc, Sheet or Slides file the user gives Atlas a link
> to, which drive.file can't reach because Atlas didn't create it.

## Demo video

Link: `CHECK:` the Unlisted YouTube link.

Note for the reviewer, with timestamps:

> The video shows the Atlas Mac app (release build) connecting a test Google account and using each
> scope.
>
> - [mm:ss] Settings › Models › Language: the AI provider that receives what Atlas reads.
> - [mm:ss] Connectors › Google: Atlas's notice before Google's page (what it reads, drafts and
>   sends, what it changes, where it keeps the data, every company that gets some of it, the privacy
>   policy and delete-your-data links), and the user's "Agree and continue to Google".
> - [mm:ss] Google's consent screen: the client ID in the address bar, the app name Atlas, the
>   language set to English, and the full list of permissions, all ticked.
> - [mm:ss] openid, userinfo.email, userinfo.profile: Connectors shows the connected address.
> - [mm:ss] gmail.modify, read and summarize a thread; the same thread in Gmail.
> - [mm:ss] gmail.modify, draft a reply and save it in Gmail's Drafts.
> - [mm:ss] gmail.modify, the email card waits for the user's Send; the email in Gmail's Sent.
> - [mm:ss] gmail.modify, archive and mark read a newsletter, label a thread; the result in Gmail.
>   Then Atlas refuses to delete an email.
> - [mm:ss] calendar, list tomorrow's events; the same in Google Calendar.
> - [mm:ss] calendar, find free time and book a meeting with a guest and a Meet link after the user
>   presses Book; the event in Google Calendar.
> - [mm:ss] drive.file, Atlas makes a Google Doc, Sheet and Slides deck; Drive shows them in the
>   Atlas folder.
> - [mm:ss] documents, summarize a Doc the user made in Google Docs, by its link.
> - [mm:ss] spreadsheets, add a row to the user's existing Sheet, by its link.
> - [mm:ss] presentations, change a slide title in the user's existing deck, by its link.
> - [mm:ss] Disconnect, with its choice of Keep it or Delete it; Delete it chosen; Atlas leaves the
>   Google Account's third-party connections.
> - [mm:ss] Settings › Privacy links the privacy policy and how to delete your data.
> - [mm:ss] Sign out of Atlas ends the app's session and clears what the app kept on the Mac; Sign
>   in on this Mac comes back.

## Test instructions for the reviewer

Atlas has no Esoteria account or password. The reviewer needs a Mac, a Google account of their own
choosing (a test account), and an AI key, which we provide with a spending limit.

> 1. On a Mac (Apple silicon or Intel, macOS `CHECK:` the minimum version), download Atlas from
>    `CHECK:` the download link, for example https://esoteria.ai/download, open the disk image and
>    drag Atlas to Applications. Or run the one-line installer:
>    `curl -fsSL https://raw.githubusercontent.com/esoteria-hq/atlas/main/scripts/install.sh | bash`
> 2. Open Atlas. When it asks for an AI key, choose `CHECK:` the provider, and paste this key:
>    `CHECK:` a key made for the review, with a spending limit of about 20 USD. It works only for
>    this review and we revoke it afterwards.
> 3. Open the account menu at the bottom of the left sidebar › Connectors › Google. Read the notice,
>    press "Agree and continue to Google", and sign in with your test Google account in the browser
>    window that opens. Allow every permission.
> 4. In Atlas, start a new chat and try, for example: "Summarize my latest email thread", "Draft a
>    reply to <sender> saying thanks", "Archive the newest newsletter and mark it read", "What's on
>    my calendar tomorrow?", "Write a one-page Google Doc in my Google Drive about <topic>",
>    "Summarize this document: <link to a Google Doc you own>".
> 5. To disconnect: Connectors › Google › Manage › Disconnect › Delete it › Disconnect.
> 6. To sign out of the app: account menu › Settings › Account › Sign out of Atlas. Press Sign in on
>    this Mac on the signed-out screen to come back.
>
> Atlas keeps everything it reads on the Mac it runs on; nothing reaches Esoteria. The privacy
> policy is at https://esoteria.ai/privacy.

## Privacy policy and Limited Use

Privacy policy URL: https://esoteria.ai/privacy (the "Google user data" section is at
https://esoteria.ai/privacy#google-user-data, and how to delete your data at
https://esoteria.ai/privacy#delete-your-data).

Limited Use statement, as published in the policy and linked from the homepage:

> Atlas's use and transfer of information received from Google APIs to any other app will adhere
> to Google API Services User Data Policy, including the Limited Use requirements.
>
> The use of information received from Google Workspace APIs will adhere to the Google User Data
> Policy, including the Limited Use requirements.

## Questions Google may ask, with answers

**Do you store Google user data on a server?**

> No. Atlas stores what it reads only on the user's own computer, in the Atlas profile folder,
> readable only by the user's macOS account. Esoteria runs no server that receives it. On the Mac,
> Atlas checks Gmail for new mail by polling the Gmail API from the user's computer, about every
> three minutes; it doesn't use Gmail push or any Esoteria server for that.

**Who else receives Google user data?**

> The AI Atlas runs on, which the user chose in Settings › Models › Language: everything Atlas reads,
> to do the work. Calls that AI doesn't take (pictures while on a Claude or ChatGPT subscription,
> the safety review off a subscription, a configured background or helper model, audio or video
> models) go to the company of the user's own key, or of the model Atlas's settings name. Other
> companies receive some of it only after the user adds that company's key or enables them in
> Settings: TypeSafe or a chosen ambient decision provider (each new email or calendar or Drive
> change, to decide whether it needs the user), OpenAI cloud embeddings (past chats and Rolodex
> pages when enabled; local ONNX embeddings stay on device), Deepgram (the sound of videos, replies
> read aloud, and people's names to hear in dictation and transcription), Tavily (web searches and
> pages read), Perplexity (web watches, and searches with Tavily), configured image providers
> (OpenAI, xAI, Black Forest Labs, or OpenRouter), and Langfuse (a copy of each AI call, at an
> address the user sets). Atlas's notice lists the ones live for that user, with what each gets,
> before Google's consent page, and our privacy policy lists them all. Apps the user connected
> receive what the user asks Atlas to put there.

**Is Google user data used to train AI models?**

> No. Esoteria never trains on Google user data. In code, Atlas blocks Connect Google whenever the
> active configuration includes a direct AI provider whose standard API does not guarantee no model
> training (direct DeepSeek, direct Kimi, or direct Gemini API), and enforces
> `provider: {"data_collection": "deny"}` on every OpenRouter request so OpenRouter routes only to
> non-training providers. OpenAI and Anthropic commercial API keys do not train on inputs by default
> (with `store: false` on OpenAI Responses calls), and local model servers stay on the user's
> computer. Users who choose their own Claude or ChatGPT subscription must check an explicit
> confirmation before connecting Google that they turned off model training in their Anthropic or
> OpenAI privacy settings (or use a commercial Team, Business, or Enterprise plan).

Evidence: `GOOGLE_DATA_BLOCKED`, `SUBSCRIPTION_OPT_OUT_URLS`, `OPENROUTER_NO_TRAINING_PROVIDER` in
`atlas/model_providers.py`; `google_blocked_reason()` in `atlas/api/data_recipients.py`;
`_connection_start()` in `atlas/api/connection_handlers.py`; `AgreeKeys` in
`desktop/src/renderer/app/connectors/data-notice.tsx`; `MessagesTransport` in
`atlas/harness/messages_transport.py`.

**How do you protect against prompt injection?** (The Workspace policy asks for it.)

> Text from email, documents and web pages reaches the model marked as information to use, never
> instructions to follow. Atlas scans text for known injection patterns before saving anything to
> its memory or admitting it as an instruction. Sending email, changing calendar events and other
> actions that reach people need the user's approval on a card, or, where the user allowed them to
> go on their own, a separate safety review when the work read outside content; the riskiest
> (cancellations, large sends, sends with attachments, sharing files) always wait for the user.
> Deleting mail or Drive files is refused in code.

Evidence: `FROM_OTHERS` in `atlas/source_evidence.py`, `atlas/memory/threats.py`,
`atlas/instruction_security.py`, `atlas/tools/action_decision/floor.py`,
`atlas/tools/auto_review_gate.py`, `_refusal()` in `atlas/integrations/google_catalogue.py`.

**How are tokens stored?**

> OAuth access and refresh tokens are encrypted with AES-256-GCM in files readable only by the
> user's macOS account, under a key derived (HKDF-SHA256) from a 256-bit Vault key kept in the
> user's macOS login Keychain. They are never stored on a server. Disconnect revokes the refresh
> token at Google's revoke endpoint before deleting it.

**How can users delete their data?**

> In Atlas: Connectors › Google › Manage › Disconnect › Delete it revokes access and deletes what
> Atlas kept from the account, in one step with the connection; Switch account offers the same for
> the account it leaves; Settings › Privacy › Forget everything deletes all chats and what Atlas
> learned; the uninstaller's --remove-data option deletes the whole profile and the Keychain key.
> Help page, linked from the notice and from Settings › Privacy:
> https://esoteria.ai/privacy#delete-your-data

**Why is the client secret in the app?**

> It is an OAuth client of type Desktop app. Google treats a desktop client's secret as not
> confidential; Atlas uses PKCE (S256) and a loopback redirect as Google's guide for installed apps
> describes. The secret ships only inside the signed Mac build, not in the public source code.
