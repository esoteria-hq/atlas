---
name: music-discovery
description: "When the user asks you to play a song, find a track or album, recommend music for a mood or activity, or make or add to a playlist on Spotify or Apple Music, read this before you search or start playback."
---

# Music

## Find the right recording

- For an exact request, search by title and artist. Tell the original recording apart from a cover, live version, remaster or karaoke track, and respect the user's preference about explicit content. SearchYouTube finds an artist's official upload and its link.

- If the requested recording is unavailable, say so and offer a useful link or a clearly labeled alternative. Never substitute a cover or a different recording silently.

## Recommend music

- Start from the user's examples, mood or activity and explore a few directions. Explain the differences through actual tracks rather than genre labels.

- Mix familiar picks with a few adjacent styles rather than filling the list with near-duplicates.

## Build a playlist

- Build or edit the playlist in the music app the user uses (Spotify or Music) on their Mac: start a userComputerUse Subagent with `Task`, naming the app, the playlist, the exact tracks and what to report. Have it read the existing playlist before adding to it, so you do not add duplicates.

- Order the tracks for the mood, progression or activity the user described, such as a workout that builds or a dinner set that stays even.

- Read the playlist back after changing it and tell the user what was added.

- With no Mac connected, give the tracks as links the user can open, or build the playlist on the service's website with a computerUse Subagent through Task after the user signs in with Take over (`RequestTakeOver`), then read it back.

## Start playback

- Play it in the music app the user uses (Spotify or Music) on the user's computer, through a userComputerUse Subagent started with `Task`: name the app, the exact track, album or playlist, and ask it to report what is now playing. Their own app plays on their own speakers, and `userComputerUse` can call `FocusComputerApp` to bring the app's window into view if it is minimized or on another desktop.

- If Apps is switched off or the desktop music app is unavailable, and Atlas has a local browser running on the user's own computer, open and play it on the service's web player through a `computerUse` Subagent (handing over with `RequestTakeOver` if sign-in is needed). Only when Atlas has neither Apps nor a local browser on the user's computer, say plainly that playing it needs Atlas on the user's computer and give a playable link instead (SearchYouTube finds an official upload; the service's own web link otherwise).

- Confirm the track from what the Subagent reports is now playing. Do not ask it to play again to verify the first.

- After an uncertain timeout, check what is playing before reporting a failure or repeating the action. Let the user choose another device rather than switching on their behalf.

## Available connectors

- Use `SearchAppActions` for other connected apps' operations, `AskToConnect` for apps the user could connect, and `Skill` to find related skills.

- If nothing here fits, search the apps Atlas can connect with `AskToConnect` and offer one; a hosted MCP server the user finds, they add on the Connectors page under Custom MCP connections (the `using-custom-mcp` skill).

## Websites

- [Apple Music](https://music.apple.com/), [YouTube Music](https://music.youtube.com/) and [Bandcamp](https://bandcamp.com/) carry recordings Spotify may lack. Bandcamp is strong for independent artists and for buying music directly from them.

- Regional services carry local releases that global catalogs miss, such as [Deezer](https://www.deezer.com/) in Europe and Latin America, [JioSaavn](https://www.jiosaavn.com/) in India and [Anghami](https://www.anghami.com/) in the Middle East.

- Ask a computerUse Subagent through Task for the exact version, its link and whether it plays in the user's region. A playable web link lets the user listen, but it does not let you control their speakers or edit their account on that service.

## Alternatives for better results

- Check the artist's official site or release notes when the version matters, such as a live recording versus the studio album.

- When playback cannot reach the intended device, offer a playable link or let the user choose an available device.
