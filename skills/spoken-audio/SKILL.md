---
name: spoken-audio
description: "When the user wants text read aloud as an audio file, narration for a page or a scheduled task, or a voice recording to keep or send on, read this before you make any audio. A voice note to the user is voice; a researched episode or briefing is generate-podcast."
---

# Spoken Audio

## Decide what to make

- A voice note or voice message to the user is a voice memo: load the `voice` skill and send the words with `SendToUser` (`voice_memo`). The app speaks them when the user plays it, and no audio file is made.

- An audio file (narration for an artifact or a scheduled task, or a word-for-word reading of supplied text the user wants to keep or send on) is made in a voice app the user connects: ElevenLabs or Cartesia for speech, or fal or Runway, which also make speech.

- Use the `generate-podcast` skill for a researched episode, a recurring briefing or anything published to a podcast feed.

## Prepare the words

- Establish what should be said, the language and any voice preference from the request and the conversation.

- For a message you compose, write natural speech. Keep Markdown, citation markers and attachment syntax out of the spoken text, and write numbers, times and abbreviations as they should sound. Put links and citations in the chat message that carries the audio.

- For a verbatim reading, keep the supplied text exactly as given.

## Make and check the audio file

- With ElevenLabs, Cartesia, fal or Runway connected, make the speech through `RunAppAction`, following its reference in the `using-hosted-mcp-design` skill for voices, languages and limits; generation can use the user's credits there. Use one voice for a plain reading, or several when roles help the listener follow a dialogue.

- With none connected, say plainly that an audio file needs one of them connected, and that the user connects it from its tile on the Connectors page (`AskToConnect` with words says which this server offers). When the words alone will do, offer a voice memo now.

- Download the finished file to `work/` on the cloud computer. Check that the app finished and the file holds the intended words.

- When the text is not in English, tell the user the voice may sound imperfect and offer to try another voice.

- Keep a failed or partial render apart from the finished file, and never deliver it as finished.

## Deliver it

- Attach the file with `SendToUser` (type attachment) by its file:// URL; it is published as it is sent.

- For an artifact or a scheduled task, pass the file through that task's own output and delivery steps.

- Making an audio file does not publish it or authorize sending it to anyone else.

## Available connectors

- Use `SearchAppActions` for other connected apps' operations, `AskToConnect` for apps the user could connect, and `Skill` to find related skills.

- If nothing here fits, search the apps Atlas can connect with `AskToConnect` and offer one; a hosted MCP server the user finds, they add on the Connectors page under Custom MCP connections (the `using-custom-mcp` skill).

### When available

- These work once the user connects them; `AskToConnect` with words shows which are connected and which can be.

- Descript (missing) for editing or exporting an existing audio project.

- To transcribe a recording the user sends in chat, read it with ReadMessageFile.

- Speak AI (missing) for transcribing or analyzing existing recordings.

## Alternatives for better results

- A short voice message usually needs only the words and one voice.

- Add a transcript to the chat message when the listener may need to search, copy or check exact details, or when the user asks for one.

- For a long document, ask whether the user wants every word read or a spoken summary.
