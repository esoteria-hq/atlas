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

- [privacy-policy.md](privacy-policy.md) is the text for https://esoteria.ai/privacy.
- [scope-justifications.md](scope-justifications.md) says, per scope, the feature that uses it and
  why a narrower scope breaks it.
- [demo-video-script.md](demo-video-script.md) is the video, scene by scene.
- [verification-form.md](verification-form.md) holds the answers to paste into the Google Cloud
  console.
- [casa-answers.md](casa-answers.md) holds the answers and evidence for the CASA lab, and the
  renewal log.

## Before you start

These are merged first, or the video, the scope list and the lab's evidence won't match the app:

- `vivekvkashyap/google-fewer-scopes`: Connect Google asks for the nine scopes below and no others.
- `vivekvkashyap/google-connect-notice`: the notice before Google's page, Disconnect's Delete it,
  and the privacy links in Settings › Privacy.
- `vivekvkashyap/sign-out-clears-the-app`, `vivekvkashyap/casa-engine-round-two` and
  `vivekvkashyap/casa-dependency-upgrades`: the CASA fixes that
  [casa-answers.md](casa-answers.md) marks "after merge".

Then cut a signed Mac release from that `main`, so the video and the lab see the same build.

There is one product decision left in [privacy-policy.md](privacy-policy.md): what Atlas does with
AI providers that may train on what they're sent. It is marked `TODO(developer decision)`. Settle
it before the policy goes live, because the notice in the app has to say the same thing.

There is a second one in [casa-answers.md](casa-answers.md), under 2.2.1: the Mac app hides Sign
out on a self-hosted engine, so CASA's logout and clear-at-logout cases (2.2.1 and 6.6) can't pass
as written. Show Sign out there, or accept those two as honest Nos.

## Open decision: a Google Cloud project of its own for the Mac app

Today the Mac app's desktop client sits in the same Google Cloud project as hosted Atlas. Giving
the Mac app its own project would:

- keep hosted Atlas, its servers and its Gmail push route out of what Google and the lab review;
- start a fresh 100-user cap for the Mac app while verification runs;
- cost a new desktop client ID and secret in the `desktop-signing` secrets and a new signed Mac
  build. Google accounts already connected would have to connect again once: a stored Google
  sign-in doesn't remember which client it came from (`Tokens.client_id` is empty for Google in
  `atlas/integrations/tokens.py`), so the new build refreshes it with the new client, and Google
  refuses a refresh token issued to another client.

Decide before step 1. Everything below happens in whichever project the Mac app's client lives in.

## The path, in order

Who: "Developer" means the person at Esoteria who owns the Google Cloud project and esoteria.ai.

1. **Verify esoteria.ai in Google Search Console** (developer). Add esoteria.ai as a Domain
   property at https://search.google.com/search-console and add the TXT record it gives to the
   esoteria.ai DNS. Use a Google account that is also an Owner or Editor of the Cloud project.
2. **Publish the privacy policy** (developer). Put [privacy-policy.md](privacy-policy.md) at
   https://esoteria.ai/privacy with every `TODO` and `CHECK:` resolved. Google's Workspace data
   policy says the Limited Use statement can't sit only in a privacy policy, so also link it from
   the esoteria.ai homepage, for example a "Google user data" link to `/privacy#google-user-data`.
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
6. **Fill the Data Access page** (developer). Remove every scope not on this list, then add exactly
   these nine:
   - `openid`
   - `https://www.googleapis.com/auth/userinfo.email`
   - `https://www.googleapis.com/auth/userinfo.profile`
   - `https://www.googleapis.com/auth/gmail.modify` (restricted)
   - `https://www.googleapis.com/auth/calendar` (sensitive)
   - `https://www.googleapis.com/auth/drive.file`
   - `https://www.googleapis.com/auth/documents` (sensitive)
   - `https://www.googleapis.com/auth/spreadsheets` (sensitive)
   - `https://www.googleapis.com/auth/presentations` (sensitive)

   In particular remove `drive.readonly`, the Google Chat scopes, `contacts`,
   `contacts.other.readonly`, `directory.readonly`, `tasks`, `meetings.space.readonly`,
   `forms.body` and `forms.responses.readonly`. The People, Tasks, Meet and Forms APIs can stay
   enabled.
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
    [casa-answers.md](casa-answers.md) lists as still owed (the authenticated scan, the log sample,
    the DNS export, the dependency scan), and answer questions until the lab issues its Letter of
    Assessment. The lab sends it to Google.
11. **Google approves** (Google). The unverified-app screen and the 100-user cap go away.
12. **Renew every 12 months** (developer). Google emails before the Letter of Assessment expires.
    Re-run steps 6 to 10 against the release of that day: check the scope list, re-record any scene
    whose screen changed, and update the renewal log in [casa-answers.md](casa-answers.md). Adding a
    scope (Contacts, Tasks, Meet or Forms coming back) needs its own verification and may need a new
    assessment.

## Keeping these files true

Every claim here was checked against the code on 2026-12-08, on `main` plus the branches named
above. When the code they describe changes (scopes in `atlas/integrations/google.py`, the notice in
`desktop/src/renderer/app/connectors/data-notice.tsx`, what Disconnect deletes in
`atlas/store/connection_forget.py`, the AI providers in `atlas/model_providers.py`), update the
privacy policy and these files in the same change.
