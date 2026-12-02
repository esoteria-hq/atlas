# The server asks the rep's Mac over a line the Mac opens

iMessage and Apple Notes live only on the rep's Mac, and Apple gives no way to reach either over
the internet, while Atlas's engine runs on a server. The desktop's main process opens a second
authenticated WebSocket to the engine, `/device`, and holds it for as long as Atlas runs, main
window open or closed. When a run needs the rep's notes or texts, the engine asks over it and
the Mac reads Notes or Messages at that moment and answers with only what was asked: nothing is
copied ahead of time, nothing runs on a timer, and the server keeps nothing beyond a session's
tool results, as with email. The Mac re-checks every ask against the apps the rep switched on for
that Device. An action that reaches another person (a text, a change to a shared note) is an
approval card carried out by the Device the card names. The engine's side lives in
`atlas.devices`, which imports nothing of the API, harness, tools, approvals or integrations
(`[tool.importlinter]`).

## Considered options

- **Copy texts and notes to the server, as Old Atlas's courier did** (a pass at launch and every
  6 hours). Answers would be up to 6 hours stale ("did they just confirm?" is the question), and
  other people's texts would sit on our server, which Apple's 2026-10-02 note on Full Disk Access
  singles out for AI agents.
- **A queue the Mac polls, as Old Atlas's device actions did.** It works through any proxy, but
  the gateway and Caddy already carry WebSockets, and a socket answers at once without a poll
  interval.
- **Reuse the renderer's `/ws`.** It closes with the main window, it is JSON-RPC from the desktop
  to the engine only, and the frames would have to cross `window.atlas` to reach main, where
  Notes and Messages are read.
- **A cloud iMessage relay (BlueBubbles, Photon).** It needs a Mac that never sleeps, or a
  different phone number, and covers neither Notes nor the rep's own conversations.

## Consequences

A Mac that is asleep, or isn't running Atlas, can't be reached: Atlas says so at once rather than
waiting, and an approved card for it fails with nothing done. Routines that wait for a Mac to
wake, and events when a new text arrives, are later work.
