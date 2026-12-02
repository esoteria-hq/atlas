# Videos are watched by a video Subagent on its own model

Atlas's main model (`2026-10-25-deepseek-v4-1-flash-is-the-default-model.md`) takes no video. A
video the user sends, or one Atlas fetches from a link, goes to the watchVideo Subagent, one of the
Subagent types (`docs/adr/2026-10-30-subagents-come-in-grok-bots-types.md`); one Atlas made goes to
videoReview. They have no tools, can be resumed for follow-up questions, and run on a
video-capable model, Gemini 3.1 Pro as Grok Bot's do, through Gemini's own API
(`atlas/harness/gemini_transport.py`; models.yaml's `llm.subagents` can name another). For these
two types, that replaces "one model for every call". The main model is told it can't watch videos
and never claims it watched one. This is Grok Bot's `watchVideo` design. Hermes does the same with
`video_analyze`. Accepted 30 Oct 2026, once the Subagent types gave it its model.

## Considered options

- **ffmpeg, Deepgram and sampled frames on the current model.** Cheaper, and no new company receives
  the user's video, but sampled frames miss clicks, motion and screens shown briefly, which is what
  demos and screen recordings carry. The developer chose the video model on 2026-10-29.

## Consequences

- Google becomes a company that receives user video.
- Deepgram still transcribes the sound of every video. Its transcript (who said what, with times) is
  kept with the file and given to the watchVideo Subagent.
- Nothing runs on upload. The watchVideo Subagent runs the first time a question needs the video, and its
  answer is kept. A video too long for the model is watched in parts; the transcript covers all of it.
- A public YouTube link goes to Gemini as a link, with no download. A direct link to a video file is
  downloaded. Loom, Vimeo and others are opened on the cloud computer and downloaded only where the
  page offers it; otherwise Atlas uses the page's transcript or says it can't get the video.
