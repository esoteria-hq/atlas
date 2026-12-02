# The cloud browser signs its requests with Atlas's key

Grok Bot signs its computer's requests (`sand-web-bot-auth`), and Atlas's cloud browser now does
too, with Web Bot Auth (RFC 9421 message signatures), so a site that trusts Cloudflare's signed
agents can tell it from an anonymous bot and challenge it less. The service signs inside Chrome:
`cloud_computer/web_bot_auth.py` opens one browser-wide CDP `Fetch` session as Chrome starts and
adds the headers to `Document`, `XHR` and `Fetch` requests. One session covers every tab, frame and
worker, and signing happens before the proxy, so the Cloud route and the Mac route sign alike.
Atlas has one Ed25519 key, a server secret (`WEB_BOT_AUTH_KEY`), because Cloudflare registers one
key directory, which the gateway serves. Signing is off until the developer registers that
directory (`infra/server/README.md`, Web Bot Auth).

## Considered options

- **The browsing proxy.** HTTPS reaches it as a CONNECT tunnel, so adding a header would mean
  intercepting TLS with a local certificate authority.
- **An MV3 extension adapted from Cloudflare's example.** It needs `webRequestBlocking`, which
  only a policy-installed extension gets: a policy file in the image, a signed CRX served from an
  update address, and the private key in the extension's files, where its own pages can read it.
- **Signing every request.** Sites decide on page loads and API calls; signing pictures, scripts,
  styles, fonts and media too would add a service round trip to each of hundreds of requests.

## Consequences

- `Signature-Agent` is the plain string Cloudflare's verifier asks for, not the dictionary the
  latest drafts prefer. Moving to the dictionary changes only `cloud_computer/web_bot_auth.py`.
- Browsing never waits on signing: a Chrome that won't take the hook, a request that can't be
  signed, or a dropped connection means browsing goes on unsigned.
- While `Fetch` is on, Chrome routes every request past DevTools, so pages load slower, but only
  on machines where signing is switched on.
- The release endpoint now hands a secret, the key, to each booting machine while signing is on.
  It knows a machine by its private address, which AWS doesn't let another machine send from, and
  the cloud computer's firewall keeps Chrome's and the terminal's users off the server, so only
  root's `take-release.sh` asks. The key is the same for every machine, so one learns nothing
  about another user, and the model never sees it.
- The key file is root's, readable by group cc-browser (0640), and stays so: the service that
  signs and the Chrome it runs are one OS user, cc-browser, so a file the signer can read Chrome's
  processes can too. Only running the signer as a user of its own (a separate signing process
  Chrome's user can't read) would keep it from Chrome; not built. A break-in on Chrome's user
  therefore learns the one key every machine shares, and Atlas then rotates it everywhere.
- Only requests to public sites are signed: never one to the machine itself, a private or
  link-local address, or a name a network keeps for itself (`localhost`, `.local`, `.internal`),
  so the key's signatures never reach a site on the machine or its network.
- A machine takes, changes or drops the key only at its next boot. A rotated key fails
  verification on a machine still holding the old one until then, no worse off than unsigned.
- Sources, measurements and how it was proven: `.scratch/cloud-computer-grok/issues/22-web-bot-auth.md`.
