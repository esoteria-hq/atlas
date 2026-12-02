# The website

The main window in the user's browser: its bridge, its key, its voice and what needs the Atlas app. Moved from `desktop/AGENTS.md`.

## The website (`web/`, `.scratch/website/spec.md`)

The main window in the user's browser at the server's own address: `web/main.tsx` renders the same
`MainWindow` over `web/bridge.ts`, the web `window.atlas` (platform `"web"`), and `bun run
web:build` builds it into `web/dist` (everything under `/web/`), which `scripts/release.py` packs
into the release's `web/` and the gateway serves (`atlas/gateway/website.py`: `/` to a signed-in
browser, else to `/sign-in`). The renderer's boundary is the same: the web bridge answers every
group, the socket opens on the page's own origin with no key (`connection()` gives `token: ""`,
so `clientProtocols` offers no bearer) and the website's key rides its `__Host-atlas` cookie,
which the page never reads (docs/adr/2026-10-17-the-website-keeps-its-key-in-a-cookie.md). What
needs the user's own computer (keys, capsule, meetings, `mac`, `obsidian`, updates) answers
`NEEDS_THE_APP` or nothing; draft text stays in the browser's storage; Sign in and Sign out go
to the gateway's pages; browser sign-out explains that this browser leaves and can sign in again
with the work account, while other devices stay signed in. The Account is `fetch` at `/account`. `lib/platform.ts`'s `onTheWeb` and
`asksOnlyTheMic` (onboarding: none at the website; on Windows the microphone alone, with no keys named). Its voice is
its own (`web/voice.ts`, `window.atlas.voice`, absent on the desktop): `components/voice-keys.tsx`
puts a mic in the ask box and chat box (Dictate into the box over `/voice/dictate`) and Talk to
Atlas in the top bar (held, or Ctrl+Shift+Space held: `/voice/compose`, the words handed to the
window's own `compose.onHeard` listener, as main hands them). A Mac file comes through Atlas
(`sources.macFiles`, `mac_file.read`) and downloads; Settings drops Voice and keys, This Mac and
Updates, and Account holds the browser's Notifications with Allow notifications;
`components/needs-the-app.tsx` says what the Atlas app adds where it would be.
Its notifications are leased under its own Device at the gateway (`/account`'s `here`).
`tests/renderer/website*.test.tsx`.
