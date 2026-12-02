# Music plays in the user's own app

Status: accepted.

Asked to play music or edit a playlist, Atlas does it the way Grok Bot does: in the music app the
user is already signed into (Spotify or Apple's Music) on their own Mac, through the
userComputerUse Subagent that drives apps there
(`docs/adr/2026-10-30-atlas-drives-apps-on-the-users-computer-through-the-helper.md`). It plays on
the user's own speakers and account, and Atlas confirms the track from what the app says is
playing. With no Mac connected, Atlas says plainly that playing needs Atlas on their Mac and gives
a playable link (SearchYouTube's official upload, or the service's own link). The
`music-discovery` skill says so.

Grok Bot has no music tool and no Spotify connector: no tool, skill or prompt line of its names
music, Spotify or playlists. Its connector catalog's one music entry is Sonos.

## Considered options

- **A Spotify Web API connector**: not built. Spotify's quota modes (developer.spotify.com,
  read 2026-11-04) let an app in development mode serve "Up to 5 authenticated Spotify users",
  added by hand, and since 15 May 2025 extended quota is open only to organizations with "at
  least 250k MAUs". Atlas could serve five people at most, so it would be the developer's toy, not
  a feature.
- **Sonos's hosted MCP server**, Grok's catalog route: plays on Sonos speakers from any linked
  service, but its endpoint answers 401 with no OAuth metadata Atlas can sign in with. It can
  follow if Sonos issues an OAuth client.
- **The cloud computer's browser on a web player**: plays on the cloud computer, not the user's
  speakers; useful only to edit a playlist on the service's site after Take over, which the skill
  keeps as the fallback with no Mac.
