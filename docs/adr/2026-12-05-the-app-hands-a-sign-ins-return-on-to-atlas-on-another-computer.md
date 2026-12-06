# The app hands a sign-in's return on to Atlas on another computer

Status: accepted (2026-12-05).

The app can use Atlas on another computer the user owns, by a connect code
(`docs/adr/2026-12-05-the-app-connects-to-atlas-on-another-computer-by-a-connect-code.md`). Google,
Microsoft and Slack connect in one click through Esoteria's desktop apps, whose sign-in comes back
to a loopback address
(`docs/adr/2026-12-04-a-self-hosted-atlas-connects-google-and-microsoft-through-esoterias-built-in-app.md`,
`docs/adr/2026-12-04-a-self-hosted-atlas-connects-slack-through-esoterias-built-in-app.md`). The
browser that opens is on the computer where the user sits, so the return lands on that computer's
loopback, where no engine listens, or where this computer's own Atlas, set aside, says the link
expired. And the desktop apps' IDs reach only an Atlas the signed Mac app's installer set up, so an
Atlas installed with `install.sh --listen` on a Linux box has none, and the Mac app connected to it
offers only "Use your own Google app".

## Decision

- **The app takes the return where the browser is: the sign-in relay.** While the app uses a
  Self-hosted Atlas at an address that isn't this computer's, main listens on `127.0.0.1` at a port
  the system picks, from the first Connect until the app quits
  (`desktop/src/main/sign-in-relay.ts`). The window asks main for that port and sends it with
  `connection.start` (`relay_port`). The engine names it in place of its own port in a built-in
  app's return: `http://127.0.0.1:<relay>` for Google, `http://localhost:<relay>` for Microsoft,
  and the port Slack's state carries, which Esoteria's page sends the browser on to. Google and
  Microsoft take any port at a desktop app's loopback address; the sign-in through the user's own
  app, or Esoteria's hosted one, comes back where it did.
- **It hands on only a sign-in the engine started for this app.** Main expects a return only with
  the state of a consent page it opened in the user's browser, for that page's 10 minutes, once. A
  return to `/` with that state goes, its query unchanged, to the engine's root at the address and
  with the key client.json named when the page opened, and the browser shows the engine's page
  with its scripts off. Any other path or method, a Host other than `127.0.0.1` or `localhost` at
  the relay's port, an unknown state and a second use get the expired-link page and reach
  nothing; the first three leave the sign-in waiting for its real return. The relay never follows
  a redirect from the engine, and logs a failure without its code or state.
  The engine still checks the state and holds the PKCE verifier and the client's secret, so the
  relay passes a code it can't exchange itself.
- **Linear's one click stays on Atlas's own computer.** Esoteria's Linear app is registered at port
  8700 alone (`Loopback.port`), which this computer's own Atlas usually holds, so a relayed start
  for it is refused before anything is sent, in words that point to Paste a key instead. GitHub's
  sign-in by code comes back nowhere and works from any computer as it is.
- **The signed Mac app offers its IDs to the Self-hosted Atlas it connects to.** Each time main's
  own socket opens to a Self-hosted Atlas, main sends the IDs the build carries
  (`connector.built_in.offer`). For each name that neither its environment nor a line of its own
  in the key file holds, the engine keeps the ID in the key file under the name with `_OFFERED`
  after it, as the installer writes (0600, every other line byte for byte), and sets that
  connector up at once. A later offer replaces that line, so an ID Esoteria rotates reaches every
  Atlas the app connects to; a line under the name itself, the user's or the installer's, always
  wins and is never replaced, and the offer's own name never reaches the engine's environment. It
  reads the key file for them at its next start too, so an engine whose service doesn't load the
  file keeps them. Neither side logs them; the engine's log redacts them as it does every secret
  it reads.

## Considered options

- **The relay on the engine's own port**, so the engine's return wouldn't change. This computer
  usually runs its own Atlas on 8700, set aside but still serving, and it would take the return.
- **The engine's network address as the return.** Google and Microsoft take an http return from a
  desktop app only at a loopback address, and https on a home network needs a certificate.
- **Every return through Esoteria's https page, sent on to the other computer.** Google's desktop
  clients take only a loopback return, and it would put Esoteria's server in Google's and
  Microsoft's sign-ins, which a Self-hosted Atlas exists to avoid.
- **A new authenticated method carrying the code and state.** The engine's root already takes a
  return by its state alone; a second way in would check nothing more.
- **A tunnel forwarding the whole port.** The engine's root would be open to anything on the
  user's computer for as long as the app runs, not to the sign-ins it started.
- **The IDs with each Connect, kept in memory.** A refresh while the app is closed needs Google's
  client ID and secret, and the engine forgets them at its next restart.
- **The engine fetching the IDs from Esoteria's server**: turned down before
  (`docs/adr/2026-12-04-the-signed-mac-app-carries-esoterias-desktop-app-ids.md`).

## Consequences

- The app must stay open until the browser comes back; a return after it quits reaches nothing,
  and the user presses Connect again.
- A Microsoft IT admin's approval through the admin link comes back with a state the app didn't
  open. The relay answers it itself (amended below).
- The relay, like the engine, listens on `127.0.0.1` alone, so a browser that reaches `localhost`
  only over `::1` misses Microsoft's return here as it does on Atlas's own computer.
- The Mac app's IDs now go to the Self-hosted Atlas it connects to as well as its installer, so an
  Atlas installed with the one-line command, on any computer, connects in one click once the Mac
  app has connected to it. A Linux or Windows app carries none and offers none.
- The user's own app on another computer still returns to the engine's own address, which Google
  and Microsoft take only over https.
- **Not proven yet:** a real Google, Microsoft or Slack account through the relay, two real
  computers over a network, and Linear's port matching.

## Amended 2026-12-05: the relay answers an IT admin's return itself

When Microsoft says a company's IT admin must approve Atlas, the engine hands the user an admin
link whose return is the sign-in's own, so through the relay it is `http://localhost:<relay>`. An
admin who approved there got the relay's expired-link page, because the app never opened that
link and so never expected its state. Now, for 10 minutes after a Microsoft sign-in's return
went through the relay (its page is where the user gets the admin link), a return to `/` carrying
`admin_consent=True` gets the relay's own page and reaches nothing: "Approved" when it names the
company (`tenant`), "Not approved" when it carries an `error` (Microsoft sends a refusal with
`admin_consent=True` too, and no `tenant`). Any other return is turned away as an unknown one, so
a hand-made link with no Microsoft sign-in behind it can't show "Approved". The engine's own page
says the same, error first.

- **Answered by the relay, not recorded when handed out.** An admin's return carries no code or
  token, only the company and the scopes, so there is nothing for the engine to exchange and
  nothing to guard; the engine's own page for it checks no state either. Recording the admin
  link's state would mean the engine telling the app each link it hands out, a new message for a
  page that changes nothing.
- **Not done:** an https page on Esoteria's server as the admin's return, which would reach an
  admin at another computer (the loopback return reaches only one sitting at the user's), and
  anything that watches for the approval and tells the user. The user still presses Connect again
  once the admin says they approved.
