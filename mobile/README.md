# Atlas on iPhone

The portrait client in this directory uses React Native and Expo. It imports the
desktop client's engine transport, request keys, contract types, brand assets and
orb geometry. Keep the parent checkout when building. The [phone design
gallery](../desktop/preview/mobile-prototype/README.md) contains additional
concepts, including Android.

## Open on a Mac

Use a Mac with full Xcode, an installed iOS runtime, Node 24 and npm. Follow the
[repository setup](../CONTRIBUTING.md) to work on the engine and desktop.

```sh
cd mobile
npm ci
npm test
npm run typecheck
npm run ios
```

Expo generates the ignored iOS project. The app requires a custom native build
for SQLCipher. Expo Go lacks this configuration. The default build uses the
same bundled Hanken Grotesk fonts as desktop.

### Use Satoshi for a release build

1. Download [Satoshi from Fontshare](https://www.fontshare.com/fonts/satoshi).
2. Copy the three files from `Fonts/WEB/fonts` into a private directory outside
   the checkout. Keep `License/FFL.txt` alongside them.
3. Rename the copies as shown below. Preserve the internal PostScript names.
   If two faces share a name, iOS can render both at the same weight.
4. Set `ATLAS_SATOSHI_FONTS_DIR` to the directory's absolute path before
   starting Metro or building.

| Fontshare file | Build filename | PostScript name |
| --- | --- | --- |
| `Satoshi-Regular.woff2` | `satoshi-400.woff2` | `Satoshi-Regular` |
| `Satoshi-Medium.woff2` | `satoshi-500.woff2` | `Satoshi-Medium` |
| `Satoshi-Bold.woff2` | `satoshi-700.woff2` | `Satoshi-Bold` |

## Connect

- **Atlas Cloud** opens the system browser. The gateway must support the
  registered `ai.esoteria.atlas:/oauth/callback` redirect. The app checks state
  and exchanges a one-time code with its PKCE verifier. The gateway issues a
  separate device key. The browser approval and invalid-link error are mutually
  exclusive browser responses. A pending or expired plan opens recovery before
  the app starts syncing.
- **Your own Atlas** requires a running server reachable by the iPhone over
  trusted HTTPS with WebSocket upgrades enabled. If the engine runs only on the
  Mac, the Mac must stay awake and reachable. A private network can provide the
  route. Pairing does not set up networking. In desktop Settings open **Where
  Atlas runs → Connect a phone**, or run
  `atlas connect --pair --address https://atlas.example.com` on the host with
  the real address. Scan the QR code or paste the temporary Connect code.
  Verify the address before connecting. Only the newest code works, once,
  within five minutes. Keep it private. The desktop's own key stays on the host.
  Plain HTTP is permitted only for loopback development.
- Use **Your Atlas** to switch, add a connection, see devices or sign out.
  Revoke a lost phone from the original self-hosted desktop or the Cloud account.
  An offline phone learns about revocation when it reconnects.

## Data and execution

The selected Atlas engine owns conversations, work, approvals, files and
provider access. Work continues on that host when the phone sleeps. A given
Cloud profile and a separate self-hosted profile have independent histories.
The app sends actions through the same engine paths as desktop. Requests with
uncertain outcomes use the shared request-key mechanism. The phone does not
automatically submit offline drafts.

Each profile gets a separate query client, WebSocket, draft namespace and
request-key store. The app closes the socket on backgrounding and reconnects
on return. Page events refresh affected reads. A limited set of successful
reads can survive relaunch for up to seven days, capped at 30 pages and about
two million serialized characters per profile. Device keys, drafts and these
snapshots live in SQLCipher with a device-only Keychain key. Sign-out requires
server confirmation and clears the local profile. Audio awaiting upload is a
temporary file in the app's cache. The test web build uses in-memory storage.

Camera and microphone access are requested in context. Meeting reminders are
opt-in, local, generic and limited to the active profile's next 24 hours. Open
Atlas online to pick up calendar changes. Remote approval push, full cloud
desktop streaming and native payment passkeys are outside this build.

## Check the iPhone flows

- In **Settings → Permissions**, check camera and microphone access. Open
  **Voice & keys** to hide dictation for the selected profile on this phone.
  **Updates** checks whether the installed client can talk to the server.
- In a chat, a file-enabled task reply or Make, open the attachment menu.
  Choose photos, use the camera or browse Files. Remove an item before
  sending and check that only the remaining files arrive on the other client.
- Play a voice memo, seek within a segment and open its transcript. Starting
  dictation or a recording stops playback. A speech request already received
  by the server can still incur a charge after cancellation.
- Review a reply, open the original email and inspect its attachments. During
  the five-second send countdown, Undo, leaving the review or switching
  apps cancels the pending send. After the countdown, check the receipt.
  Test this with a synthetic recipient.
- Open **Share via Atlas** from a file or a document with a file. Where
  supported, restrict access to named recipients or set a link to expire in
  one, seven or thirty days. Revoke the link and confirm it no longer opens.
  Revocation cannot recall copies already downloaded.

## Check status bar contrast in Simulator

With Atlas connected, run `xcrun simctl ui "$UDID" appearance light`. In
**More → Settings**, tap **Appearance** and select **Dark**. Confirm that the
menu closes and the value updates. Reopen it and select **Obsidian**. The
clock, signal and battery should turn white and stay white when you go back.
Run `xcrun simctl ui "$UDID" appearance dark` and select **Light** in Atlas.
The same icons should turn black. Choose **System** and confirm the icons
turn white again, including on Welcome after signing out.

## Verify the build

`npm run bundle` produces an iOS Hermes bundle. A native install and launch
still require Xcode. For a local smoke run use a new dedicated iPhone simulator,
Orca with Mobile Emulator enabled, and a throwaway Atlas fixture. From the
checkout root on the same Mac, start the fixture and note its run ID.

```sh
V=.claude/skills/verify-atlas/atlas-verify.mjs
"$V" up --fixture productivity
"$V" doctor
"$V" seed
xcrun simctl list devices available
```

Use the simulator UDID and run ID printed above. Always shut down the fixture
after testing, including after a failed drive.

```sh
(cd mobile && npm run verify:ios -- "$UDID" "$RUN_ID")
"$V" down
```

The driver checks for an existing installation and builds a standalone Release
app. Orca controls Apple's Simulator through the accessibility tree. The drive
checks each tab for its own content, confirms that the theme persists after
relaunch, sets aside a seeded approval and checks
the card ID on the server. It restarts Atlas with an unsent draft, sends it,
answers the follow-up and compares the stored conversation with the screen.
It rates the latest reply both ways and checks each change in the engine.
It also opens the last message for editing and checks that cancelling leaves
the conversation intact. A second client then changes the rating, renames
the test chat and deletes it while the iPhone is still reading it. The drive
checks that the phone reflects each change and hides the deleted messages
and composer. After signing out it restarts Atlas and checks
the original device list. The drive captures the empty Connect field before
requesting a temporary code, server confirmation, and the focused draft.
Use a fresh seeded fixture for each run. Captures go under
`.verify/<run>/evidence/iphone-native/`. Use synthetic accounts only.

On hardware also check browser callback and cancellation, QR focus, reconnect
after sleep, server revocation, lock and app switcher privacy, microphone
interruption, notification permission and delivery, and the Files and share
sheets. Use test accounts and verify the resulting state on a second client.
