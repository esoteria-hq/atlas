# Google verification and CASA for Connect Google

This folder is what the developer needs to get Connect Google in the Atlas Mac app through Google's
restricted-scope verification and the CASA security assessment, so more than 100 Google accounts
can connect. Next year's renewal is the same steps again, with the renewal log in
[casa-answers.md](casa-answers.md) brought up to date.

Connect Google signs in through Esoteria's own Google desktop OAuth client. Its client ID and
secret ship only inside the signed Mac download (from the `desktop-signing` GitHub environment's
`GOOGLE_DESKTOP_CLIENT_ID` and `GOOGLE_DESKTOP_CLIENT_SECRET`, see
`.github/workflows/desktop-release.yml`), never in this repository. Linux and Windows builds get
none; there the user connects Google with their own Google app.

## The files

- [privacy-policy.md](privacy-policy.md) is the text for https://esoteria.ai/privacy, with the
  "Delete your data" section the app links to at https://esoteria.ai/privacy#delete-your-data.
- [scope-justifications.md](scope-justifications.md) says, per scope, the feature that uses it and
  what a narrower scope would break.
- [demo-video-script.md](demo-video-script.md) is the video, scene by scene.
- [verification-form.md](verification-form.md) holds the answers to paste into the Google Cloud
  console.
- [casa-answers.md](casa-answers.md) holds the answers and evidence for the CASA lab, and the
  renewal log.

## Before you start

All six verification prep branches (`google-fewer-scopes`, `google-connect-notice`,
`sign-out-clears-the-app`, `self-hosted-sign-out`, `casa-engine-round-two`, and
`casa-dependency-upgrades`) are merged on `main`, along with the Google-data AI training gate and
`self_hosted_web.py` hardening:

- Connect Google asks for the nine scopes below and no others; Contacts, Tasks, Meet and Forms are
  held back until Google approves the sign-in.
- The notice before Google's page names every company that can get Google data, blocks providers
  whose standard API doesn't guarantee no model training (direct DeepSeek, direct Gemini, direct
  Kimi), enforces OpenRouter `data_collection: "deny"`, and requires an opt-out confirmation
  checkbox for consumer Claude and ChatGPT subscriptions.
- Disconnect and Switch account offer Keep it or Delete it; Settings › Privacy links the privacy
  policy and Delete your data; Sign out is shown in the Mac app and clears client storage.

Cut a signed Mac release from that `main`, so the video and the lab see the same build.

Sign out was decided on 2026-12-08: the Mac app shows it, so CASA's logout and clear-at-logout
cases (2.2.1 and 6.6) meet. AI training was decided on 2026-12-12: direct DeepSeek, Gemini and Kimi
are blocked for Google data, OpenRouter enforces `data_collection: "deny"`, and consumer Claude and
ChatGPT subscriptions require the user to confirm model training is turned off before Connect Google
opens.

## A Google Cloud project of its own for the Mac app

Decided 2026-12-08: the Mac app's desktop client moves to a new Google Cloud project that holds
nothing else. That keeps hosted Atlas, its servers and its Gmail push route out of what Google and
the lab review, and starts a fresh 100-user cap for the Mac app while verification runs. Do this
first; every step after it happens in the new project.

1. **Create the project** (developer). In the Google Cloud console, create a project for the Atlas
   Mac app alone, with the Google account that will own the verification. Enable the Gmail,
   Google Calendar, Google Drive, Google Docs, Google Sheets and Google Slides APIs. The People, Tasks, Meet and Forms APIs can stay off: no account connected
   through this client grants them.
2. **Make the desktop OAuth client** (developer). Google Auth Platform › Clients › Create client,
   type Desktop app, named "Atlas for Mac". Copy its client ID and secret.
3. **Swap the secrets** (developer). In the GitHub repository's `desktop-signing` environment,
   replace `GOOGLE_DESKTOP_CLIENT_ID` and `GOOGLE_DESKTOP_CLIENT_SECRET` with the new client's. The
   next signed Mac release carries them.
4. **Tell connected users to reconnect once.** A stored Google sign-in doesn't remember which client
   it came from (`Tokens.client_id` is empty for Google in `atlas/integrations/tokens.py`), so the
   new build refreshes it with the new client, and Google refuses a refresh token issued to another
   client. Each Google account connected before the new release has to connect again once. Say so
   in that release's notes.
5. **Leave the old project to hosted Atlas.** Hosted Atlas keeps its own client and project, which
   this review doesn't cover.

## The path, in order

Who: "Developer" means the person at Esoteria who owns the new Google Cloud project and
esoteria.ai.

1. **Verify esoteria.ai in Google Search Console** (developer). Add esoteria.ai as a Domain
   property at https://search.google.com/search-console and add the TXT record it gives to the
   esoteria.ai DNS. Use a Google account that is also an Owner or Editor of the new project.
2. **Publish the privacy policy** (developer). Put [privacy-policy.md](privacy-policy.md) at
   https://esoteria.ai/privacy with every `TODO` and `CHECK:` resolved. Keep the anchors
   `google-user-data` and `delete-your-data`: the app's Delete your data links open
   https://esoteria.ai/privacy#delete-your-data. Google's Workspace data policy says the Limited Use
   statement can't sit only in a privacy policy, so also link it from the esoteria.ai homepage, for
   example a "Google user data" link to `/privacy#google-user-data`.
3. **Check the homepage** (developer). https://esoteria.ai must be public, say what Atlas does, name
   the app exactly as the consent screen does ("Atlas"), and link the privacy policy. It can't be
   only a sign-in page.
4. **Fill the Branding page** (developer). In Google Auth Platform › Branding:
   - App name: Atlas. It must match the homepage, the video and the app window.
   - User support email: a monitored address on esoteria.ai. `CHECK:` pick it (support@ or
     privacy@).
   - App logo: the Atlas tile, a square PNG or JPG of exactly 120 by 120 pixels, under 1 MB. Google
     reviews the logo, and a logo also adds days to a review, so upload it now rather than later.
   - Application home page: https://esoteria.ai
   - Application privacy policy link: https://esoteria.ai/privacy
   - Application terms of service link: https://esoteria.ai/terms. `CHECK:` that page exists; write
     one if not.
   - Authorized domains: esoteria.ai, and no others.
   - Developer contact information: the addresses Google writes to during review. Someone must
     answer within a few days.
5. **Set the Audience** (developer). User type External. Press Publish app to move it from Testing
   to In production. Until Google verifies it, the 100-user cap and the unverified-app screen stay.
6. **Fill the Data Access page** (developer). Add exactly these nine, and no others:
   - `openid`
   - `https://www.googleapis.com/auth/userinfo.email`
   - `https://www.googleapis.com/auth/userinfo.profile`
   - `https://www.googleapis.com/auth/gmail.modify` (restricted)
   - `https://www.googleapis.com/auth/calendar` (sensitive)
   - `https://www.googleapis.com/auth/drive.file`
   - `https://www.googleapis.com/auth/documents` (sensitive)
   - `https://www.googleapis.com/auth/spreadsheets` (sensitive)
   - `https://www.googleapis.com/auth/presentations` (sensitive)

   In particular don't add `drive.readonly`, `drive`, the Google Chat scopes, `contacts`,
   `contacts.other.readonly`, `directory.readonly`, `tasks`, `meetings.space.readonly`,
   `forms.body` or `forms.responses.readonly`. Atlas holds the last seven back until Google
   approves this sign-in (`HELD_BACK` in `atlas/integrations/google.py`); each comes back later
   with its own justification.
7. **Record the demo video** (developer). Follow [demo-video-script.md](demo-video-script.md) on the
   signed release build. Upload it to YouTube as Unlisted, then fill the timestamps into
   [scope-justifications.md](scope-justifications.md) and
   [verification-form.md](verification-form.md).
8. **Submit in the Verification Center** (developer). Google Auth Platform › Verification Center ›
   Prepare for verification. Paste the answers from [verification-form.md](verification-form.md),
   the video link and each scope's justification, then Submit. Google answers by email, often with
   questions; reply on the same thread.
9. **Book the CASA lab** (developer). Google's email for restricted scopes says when to start the
   assessment and links the CASA portal. Pick an authorized lab (for example TAC Security), choose
   assurance level AL1 (a verified self-assessment: the lab reads evidence, it doesn't test the
   app), and send the lab [casa-answers.md](casa-answers.md) with its evidence.
10. **Answer the lab** (developer, with an agent for evidence). Produce the evidence
    [casa-answers.md](casa-answers.md) still lists as owed (the log sample from a Google sign-in and
    the esoteria.ai DNS export), re-run the scans on the release build if the lab wants them from
    that exact build, and answer questions until the lab issues its Letter of Assessment. The lab
    sends it to Google.
11. **Google approves** (Google). The unverified-app screen and the 100-user cap go away.
12. **Renew every 12 months** (developer). Google emails before the Letter of Assessment expires.
    Re-run steps 6 to 10 against the release of that day: check the scope list, re-record any scene
    whose screen changed, and update the renewal log in [casa-answers.md](casa-answers.md). Adding a
    scope (Contacts, Tasks, Meet or Forms coming back) needs its own verification and may need a new
    assessment.

## Keeping these files true

Every claim here was checked against the code on 2026-12-08, on `main` plus the branches named
above. When the code they describe changes, update the privacy policy and these files in the same
change:

- the scopes: `GOOGLE_SCOPES` and `HELD_BACK` in `atlas/integrations/google.py`;
- the notice's words: `desktop/src/renderer/app/connectors/data-notice.tsx`;
- who gets Google data: `atlas/api/data_recipients.py`, and the AI providers in
  `atlas/model_providers.py`;
- what Delete it deletes: `atlas/store/connection_forget.py`, and its words in
  `desktop/src/renderer/app/connectors/ManageSheet.tsx`;
- the help page the app links to: `docs/delete-your-data.md`;
- what Sign out clears: `answerSignOut()` in `desktop/src/main/sign-in.ts` and
  `desktop/src/renderer/store/sign-out.ts`.
