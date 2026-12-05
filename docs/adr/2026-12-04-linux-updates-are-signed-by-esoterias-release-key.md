# Linux updates are signed by Esoteria's release key

Status: accepted (2026-12-04).

A Linux AppImage updates itself from a feed, `latest-linux.yml` (`latest-linux-arm64.yml` on
arm64), which names the new AppImage and its SHA-512
(`docs/adr/2026-12-03-atlas-ships-a-linux-appimage.md`). The one-line installer takes the app from
the same feed. Both trusted the release site over HTTPS, and the site serves the feed and the
SHA-512 that checks the download, so anyone able to change the site's files could ship another
AppImage to every Linux user. A Mac's update is code-signed and Apple checks it; Linux has no such
check, so Atlas brings its own.

## Decision

- **The release signs each Linux feed** with an Ed25519 key only the release holds: the bytes of
  the feed file exactly as published. The feed already pins the AppImage by SHA-512, and its
  version and commit, so one signature covers all three; electron-updater checks the download
  against that SHA-512 as before. A feed that doesn't verify is refused before anything is
  downloaded.
- **The signature is `<feed>.sig` beside the feed**: `stable/linux/x64/latest-linux.yml.sig` and
  `stable/linux/arm64/latest-linux-arm64.yml.sig`, one line holding the 64-byte signature in
  base64 (text, so it travels as the feed does).
- **The public keys are `desktop/build/linux-update-keys.pem`**: one PEM block per key. The app is
  built with the file (`main/signed-feed.ts`), `scripts/publish_desktop.py` checks each signature
  against it before it publishes, and `scripts/install.sh`, which runs on its own, carries a copy
  that a test holds to the file. A feed is taken when any key in the file verifies it.
- **The private key is the `LINUX_UPDATE_SIGNING_KEY` secret** of the `desktop-release`
  environment, a PEM private key. Only the promote job's validating step sees it
  (`.github/workflows/desktop-release.yml`): `publish_desktop.py --sign` writes each `.sig`, then
  plans the release, which refuses a feed whose signature the committed keys don't verify. So a
  release can't publish a signature the apps would refuse, and with no key in the file a release
  that names Linux stops before it publishes anything.
- **The app**: a Linux AppImage reads the feed through `SignedFeed`, a generic provider that also
  fetches `<feed>.sig` and verifies it with Node's `crypto.verify`; electron-updater gets the
  feed's text only after that. The updater refuses to check through any other provider, so a feed
  URL it can't read is no update, never an unsigned one. A refused feed is a failed check: the
  user reads "Atlas couldn't check for an update. It tries again on its own." and Atlas keeps
  running; the reason goes to the log.
- **The installer** downloads the feed and its signature, verifies them with
  `openssl pkeyutl -verify -rawin` (OpenSSL 1.1.1 or later, which Linux distributions carry), and
  only then reads the AppImage's name and SHA-512 from the feed. A missing or bad signature, or an
  AppImage whose SHA-512 isn't the signed feed's, stops the installer with a plain message and
  installs no app. A feed it can't download is still only a note, as before.
- **The feed is written before its signature** (`publish_desktop.py`): a feed whose conditional
  write fails leaves the old feed and signature together. Between the two writes a check sees the
  new feed with the old signature and refuses it; the app tries again in 15 minutes.
- **The Mac and Windows are unchanged**: their updates are code-signed.

## Rotating the key

1. Generate the new key pair and add its public key to `linux-update-keys.pem` beside the old
   one. Release: the old key signs it, and the apps it reaches accept both keys.
2. Once most Linux users run that release, replace `LINUX_UPDATE_SIGNING_KEY` with the new
   private key. Releases from then on are signed by it.
3. Later, remove the old public key from the file.

A leaked key is removed from the file at once, and the next release is signed by the new key.
An app that only knows the leaked key can't verify it and stays where it is until the user
downloads the app again; that is the price of an app that never takes an update the key can't
vouch for.

## Considered options

- **Signing the AppImage too, or alone.** The signed feed already pins its SHA-512. A signature on
  the AppImage alone would leave the version and commit the app reads from the feed unsigned, and
  be checked only after the whole file downloaded.
- **The signature inside the feed** (a last comment line, as apt's InRelease holds its own).
  It closes the moment between the two writes, but the publisher would change the feed the build
  made, and every reader would have to cut the line off before checking the bytes.
- **minisign or GPG.** Neither is on every Linux computer or in Node; OpenSSL and Node's crypto
  are.

## Consequences

- An old feed with its own good signature still verifies. The app never installs an older
  version than its own (`allowDowngrade` is off); the installer could be handed an older release,
  which Esoteria signed. Someone holding the site can also keep serving an old feed, so updates
  stop; neither ships a build Esoteria didn't sign.
- The website's always-newest download, `Atlas-latest.AppImage`, is a plain HTTPS download, as
  any download from a website is. Once installed, every update is checked.
- A release from before signing has no `.sig` beside its feed: the installer installs Atlas, skips
  the app and says it comes with the next release. A signature that doesn't verify still stops it.
- The release key was added on 2026-12-05. A key file with no key in it means Linux apps take no
  update, the installer installs no Linux app, and a release naming Linux refuses to publish.
