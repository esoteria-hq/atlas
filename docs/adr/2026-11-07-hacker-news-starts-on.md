# Hacker News starts on

Hacker News is a public source that needs no account, so a new profile has it on; the user can
switch it off on Connectors, and every other public source (Polymarket among them) still starts
off. Grok Bot's no-account search tools (weather, places, restaurants, flights) have no user switch
at all: each is offered when xAI's own product flag is on, and only a source behind an account (X)
waits to be connected (~/code/grok-re/system-prompt/cards/CARD-TYPES.md:63-75). With Hacker News
off by default, a chat asking for its stories read the site with WebFetch and showed plain links
instead of the headline cards its tools make (live 2026-11-07). This changes the "Profile-local
enable switches" of docs/adr/2026-10-11-public-research-uses-dedicated-rest-capabilities.md for
Hacker News only: its switch stays, it just starts on.
