---
name: generate-podcast
description: "When the user asks for a podcast, an audio episode or briefing, a narrated summary of the news or a topic, or a recurring show, read this before you research or write the script. Reading given text aloud as a file is spoken-audio; a voice note or a spoken answer is voice."
---

# Podcast Production

## Plan the episode

- Use the `spoken-audio` skill for a voice message, narration for an artifact or a word-for-word reading. This skill covers composed episodes, briefings and narrated summaries.

- Settle the topic, the angle and who will listen before writing. Aim for 5 to 15 minutes unless the user asks otherwise. A spoken script runs about 130 words a minute.

- In a series, look at the topics of recent episodes (the series' routine instruction and the chat they were delivered in). Choose fresh material or a new angle rather than covering the same ground again, which matters most in a recurring series.

- Research facts that change, such as news, scores or prices, when you produce the episode. Build it around one clear idea or progression rather than a list of facts.

## Cast the hosts

- Choose voices from the connected voice app's own list and use each one's exact id, picking ones that suit the topic, a character or the user's request. Any number of speakers works.

- Give each host a real first name, such as Alex or Jordan, chosen separately from the voice's display name. Keep each voice's host name stable by keeping the pairing in the series' routine instruction (for example, host Alex uses the voice id the app lists) and checking it before naming a host.

- Keep the same host names and voices in every episode of a series so it sounds like the same show.

## Write and produce

- Write the script for the ear, review it and save a topics summary, following [script writing](references/script.md).

- Make the episode in a connected voice app (ElevenLabs, Cartesia, fal or Runway) as described in [production](references/production.md), which also covers what to say when none is connected, cover art, language and failed renders. Check the file and its duration before delivering, and never deliver a partial episode.

## Deliver, publish or schedule

Atlas can't do this step yet: podcast feeds
- Generation is private. Publish to the public RSS feed only when the user explicitly asks, or when the catalog already has an RSS feed (a `feed` with a non-empty `feed_url`) because the user published to it before. A `feed` that carries only `spotify_show_url` comes from a personal Spotify save and does not authorize publishing.

- Deliver the episode, publish it when authorized and schedule recurring episodes as described in [publishing and delivery](references/publishing.md). For a recurring request, deliver the first episode now and offer to publish it, then propose the schedule with `UpdateRoutine` with action "create".

- Save an episode to the user's own Spotify only when they explicitly ask, following [Save to Spotify](references/save-to-spotify.md). It is separate from RSS publishing.

## Available connectors

- Spotify (missing) for listing the user's Save to Spotify shows, checking an upload's processing and deleting a show or episode.

- Use `SearchAppActions` for other connected apps' operations, `AskToConnect` for apps the user could connect, and `Skill` to find related skills.

- If nothing here fits, search the apps Atlas can connect with `AskToConnect` and offer one; a hosted MCP server the user finds, they add on the Connectors page under Custom MCP connections (the `using-custom-mcp` skill).

### When available

- These work once the user connects them; `AskToConnect` with words shows which are connected and which can be.

- Descript (missing) for editing, exporting or publishing an existing Descript audio or video project.

- Jellypod (missing) for producing episodes in the user's Jellypod account with its voices and characters.

## Websites

Atlas can't do this step yet: podcast feeds
- [Apple Podcasts Connect](https://podcastsconnect.apple.com/) and [Spotify for Creators](https://creators.spotify.com/) list a published RSS feed in their public podcast directories, which the helper does not do. Submitting a feed happens in the user's own account and only at their request. When the user asks, they sign in with Take over (`RequestTakeOver`), and you carry on after Hand back with the `feed_url` and show title, then report whether the listing was accepted.

## Alternatives for better results

- A short briefing often works better with one voice. Use two or more voices when their roles make the explanation easier to follow, within the format the user asked for.

- Offer the script as show notes or a transcript when listeners may want to check names, numbers or links.

- Use the user's own recordings or licensed material as inputs when they ask. Using them does not authorize publishing them publicly.
