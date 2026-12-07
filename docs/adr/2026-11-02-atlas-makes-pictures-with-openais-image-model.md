# Atlas makes pictures with OpenAI's image model

Status: accepted. Amended by `2026-12-07-the-user-picks-who-makes-atlass-pictures.md`: the user
picks who makes the pictures in Settings › Image, on their own key, and the tool is always offered.

When the user asks for a picture (an icon, a mockup, an illustration), Atlas makes one with
`image_generate`, under these rules: only on an explicit
ask, never for a chart, plot or table (those come from the data, with code or a Canvas), a concrete
description, an aspect ratio of 1:1, 4:3, 3:4, 16:9 or 9:16, and reference pictures optional.

- **OpenAI's Images API makes it**, on `config/models.yaml`'s `images.model` (`gpt-image-2`) with
  the server's `OPENAI_API_KEY`, which the server already keeps for rolling the chat model back.
  The tool is offered only while that key is there and the model has a price in
  `atlas/integrations/openai_images.py`. Each ratio is a fixed size (1024x1024, 1536x1152,
  1152x1536, 1536x864, 864x1536), at the model's default quality, as a PNG.
- **It is the task's published file.** The chat shows it small under the answer, as it shows every
  published file the answer doesn't name on a `MEDIA:` line; it opens large and downloads. It is
  Atlas's own private work, like a Canvas: no card and no Auto Review. A readonly Subagent lacks
  the tool, as it lacks every tool that leaves a file behind.
- **Reference pictures are named by id**: a PNG, JPEG or WebP the user sent in this chat, or one
  Atlas published; up to 16, each under 50 MB (OpenAI's limits). Never a web address or a path on
  the cloud computer, so what Atlas makes from is something the user gave it or Atlas made.
- **It costs as a model call does.** Before the call Atlas reserves its most (the description's
  characters as text tokens, 6,000 tokens a reference, 10,000 for the picture) through
  `allowances.reserve`, so a run with a spending cap can't pass it, and settles it at the usage
  OpenAI reports at `gpt-image-2`'s list price, read 2026-11-02: $5 per million text tokens in, $8
  per million picture tokens in, $30 per million tokens out. A 1024x1024 picture of about 4,000
  output tokens from a short description costs about $0.12; a call OpenAI refuses costs nothing;
  a call that gets no answer stays uncertain at its reservation. It shows as the task's model
  spending.

**Video is not built.** OpenAI's video API, Sora, shut down on 2026-09-24: the SDK Atlas pins
(openai 3.26.1) marks every `videos` method "The Sora API is scheduled to permanently shut down on
September 24, 2026". Asked for a video, Atlas says it can't make one.

## Considered options

- **Another provider for pictures** (Google's Imagen, xAI's): each needs a new key on the server;
  OpenAI's is already there.
- **Video on Google's Veo**, through the Gemini key the video Subagents already use: left for the
  developer to decide, as it is a new provider contract and a long-running job to wait on.
- **A card before each picture, for its cost**: a picture costs cents and is asked for by the
  user; the spending cap and the task's spending already bound and show it.

## Consequences

- A newer image model is a line in `models.yaml` and a row in `PRICES`.
- Cached input is billed at the full rate, so a recorded cost is never less than what OpenAI
  charges.
