# Produce a podcast episode

## Make the episode in a voice app

- An episode's audio is made in a voice app the user connects: ElevenLabs or Cartesia for speech, or fal or Runway, which also make speech. Find its speech actions with `SearchAppActions` and run them with `RunAppAction`, following its reference in the `using-hosted-mcp-design` skill for its voices, languages and limits. Generation can use the user's credits there.

- With none connected, say plainly that making the episode needs one of them connected, and that the user connects it from its tile on the Connectors page (`AskToConnect` with words says which this server offers). Offer the finished script now as show notes.

- Use one voice per host, by the exact id the app lists. When the app speaks a whole script with several voices, send it once; otherwise make each host's turns in order, download each to the cloud computer and join them into one MP3 with ffmpeg in `Shell`.

- Save the episode as `work/podcasts/<slug>/<slug>.mp3` on the cloud computer, and check its duration with ffprobe before delivering.

- Write the script in the language the user asked for, or the conversation's. English sounds best in most voices, so tell the user non-English audio may be imperfect, and try another voice when one sounds wrong for the language.

## Add cover art

- Make square cover art with `GenerateImage` (aspect_ratio 1:1) from a short description of the episode's theme.

- In a series, make the cover once and reuse it for later episodes; say so in the series' routine instruction.

- When the user supplies an image, use it as the cover, or name it in `reference_images` when they want art made from it.

## Handle a failed render

- When the app reports a failure, keep any finished parts apart from the episode and never deliver a partial one.

- Retry a transient failure later with the same voices, and tell the user you will deliver the episode once it works. Fix an authentication failure or an invalid request rather than retrying it, and never swap in a different voice to get around a failure without saying so.
