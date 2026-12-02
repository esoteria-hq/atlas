# What changed from the captured text

The text is Muse's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase or link rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

Nothing was deleted.
- "Spotify (missing) for searching the catalog, editing the user's library and playlists and controlling playback on their devices." — Atlas has no Spotify connector and won't build one: Spotify's development mode serves five hand-listed users (docs/adr/2026-11-04-music-plays-in-the-users-own-app.md) (2026-11-03 verification, issue 72).

## Renamed beyond single names

- "Ask the browser task" became "Ask a computerUse Subagent through Task". Mapping table: a browser subagent → a computerUse Subagent through Task.
- "[Spotify](/opt/hatch/connectors/spotify/CONNECTOR.md)" became "Spotify (missing)". Atlas has no Spotify connector or guide, so the CONNECTOR.md link is kept as text and marked missing (spec, "Copying rules").
- "[Custom Connectors and MCPs](/opt/muse/skills/custom-connector-setup/SKILL.md)" became "the `custom-connector-setup` skill". A link to another imported skill is rewritten to its Atlas name (spec, "Copying rules").

## Can't-do lines added


## Added

- Atlas frontmatter (`name`, `description`). The description is the captured `description` from the skill's `skill.yaml`; Muse's `title`, `category`, `include_in_prompt` and `availability` are dropped. It was rewritten later; Replaced gives it as it is now.
- "SearchYouTube finds an artist's official upload and its link." — Atlas's YouTube research tool fits finding an exact recording (atlas/tools/youtube.py).

## Replaced

- "If nothing here fits, look on the web for a maintained API or MCP server and set it up with the `custom-connector-setup` skill, or build a custom connector." → "If nothing here fits, search the apps Atlas can connect with `AskToConnect` and offer one; a hosted MCP server the user finds, they add on the Connectors page under Custom MCP connections (the `using-custom-mcp` skill)." — Atlas can't set up or build a connector from the chat (capability "adding a connector from chat"); AskToConnect searches the apps it can connect, and a hosted MCP server is added by the user on the Connectors page (desktop/src/renderer/app/connectors/CustomMcp.tsx; skills/using-custom-mcp).
- "Use `GetDynamicTools` to find other connectors and `Skill` to find related skills." → "Use `SearchAppActions` for other connected apps' operations, `AskToConnect` for apps the user could connect, and `Skill` to find related skills." — GetDynamicTools finds tools in this run, not connected-app operations; SearchAppActions finds those and AskToConnect the apps the user could connect.
- "Atlas can't do this step yet: music playback - Read the existing playlist before adding to it, so you do not add duplicates. Keep the exact track IDs." → "- Build or edit the playlist in the music app the user uses (Spotify or Music) on their Mac: start a userComputerUse Subagent with `Task`, naming the app, the playlist, the exact tracks and what to report. Have it read the existing playlist before adding to it, so you do not add duplicates." — Grok Bot has no music tool and no Spotify connector: its userComputerUse helper plays and edits music in the app the user is signed into on their own Mac, and otherwise it gives links. Atlas has the same helper (docs/adr/2026-10-30-atlas-drives-apps-on-the-users-computer-through-the-helper.md); a Spotify connector is not built (docs/adr/2026-11-04-music-plays-in-the-users-own-app.md) (2026-11-03 verification, issue 72).
- "- Until then, build or edit the playlist on the service's website with your own browser tools after the user signs in with Take over (`RequestTakeOver`), then read it back." → "- With no Mac connected, give the tracks as links the user can open, or build the playlist on the service's website with a computerUse Subagent through Task after the user signs in with Take over (`RequestTakeOver`), then read it back." — Grok Bot has no music tool and no Spotify connector: its userComputerUse helper plays and edits music in the app the user is signed into on their own Mac, and otherwise it gives links. Atlas has the same helper (docs/adr/2026-10-30-atlas-drives-apps-on-the-users-computer-through-the-helper.md); a Spotify connector is not built (docs/adr/2026-11-04-music-plays-in-the-users-own-app.md) (2026-11-03 verification, issue 72).
- "Atlas can't do this step yet: music playback - Play where the user is listening, using the playback route the connector docs give for this conversation and device, including calls and wearables." → "- Play it in the music app the user uses (Spotify or Music) on their Mac, through a userComputerUse Subagent started with `Task`: name the app, the exact track, album or playlist, and ask it to report what is now playing. Their own app plays on their own speakers. - With no Mac connected, say plainly that playing it needs Atlas on their Mac, and give a playable link instead (SearchYouTube finds an official upload; the service's own web link otherwise)." — Grok Bot has no music tool and no Spotify connector: its userComputerUse helper plays and edits music in the app the user is signed into on their own Mac, and otherwise it gives links. Atlas has the same helper (docs/adr/2026-10-30-atlas-drives-apps-on-the-users-computer-through-the-helper.md); a Spotify connector is not built (docs/adr/2026-11-04-music-plays-in-the-users-own-app.md) (2026-11-03 verification, issue 72).
- "- Confirm the track from the playback result or a check of what is playing. Do not send a second play command to verify the first." → "- Confirm the track from what the Subagent reports is now playing. Do not ask it to play again to verify the first." — Grok Bot has no music tool and no Spotify connector: its userComputerUse helper plays and edits music in the app the user is signed into on their own Mac, and otherwise it gives links. Atlas has the same helper (docs/adr/2026-10-30-atlas-drives-apps-on-the-users-computer-through-the-helper.md); a Spotify connector is not built (docs/adr/2026-11-04-music-plays-in-the-users-own-app.md) (2026-11-03 verification, issue 72).

## Can't-do lines removed

- "music playback" (2 lines in SKILL.md): Grok Bot has no music tool and no Spotify connector: its userComputerUse helper plays and edits music in the app the user is signed into on their own Mac, and otherwise it gives links. Atlas has the same helper (docs/adr/2026-10-30-atlas-drives-apps-on-the-users-computer-through-the-helper.md); a Spotify connector is not built (docs/adr/2026-11-04-music-plays-in-the-users-own-app.md) (2026-11-03 verification, issue 72).

## Replaced

- "Find the exact recording, recommend music, build or update a playlist and start playback on the device the user wants." → "When the user asks you to play a song, find a track or album, recommend music for a mood or activity, or make or add to a playlist on Spotify or Apple Music, read this before you search or start playback." — The description now says when to load the skill, in the words a user asks with (skill picking, 2026-11-05).

## Browser steps go to a computerUse Subagent

- Since 1 Nov Atlas's chat never clicks, types or scrolls in the browser: it sends every browser step to a computerUse Subagent with Task (atlas/harness/delegating_prompt.py, the Screen rule), and only that Subagent holds ProposeElementClick (atlas/tools/offered_toolsets.py). When this skill was first imported, Muse's browser task was renamed to "your own browser tools" and the task's steps became the agent's own; the mapping table now renames it "a computerUse Subagent through Task", so Muse's line is copied as captured with that rename, and the entries that made its steps the agent's own are gone.
