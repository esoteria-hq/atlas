# The user picks who makes Atlas's pictures

Status: accepted (2026-12-07). Amends
`2026-11-02-atlas-makes-pictures-with-openais-image-model.md`. Amended by
`2026-12-22-a-chatgpt-plan-makes-its-own-pictures.md`: with nobody set up, a ChatGPT plan makes them.
Amended by `2026-12-23-openrouter-connects-by-signing-in.md`: OpenRouter also connects without a key to
copy, and Atlas draws while it has no credit.

Atlas made pictures only with OpenAI's model, on the engine's `OPENAI_API_KEY`, and the picture
tool was hidden without that key. On a self-hosted Atlas running on the user's Claude plan there
is no such key: the model never saw the tool, nothing told it why, and live testing found Claude
working around it with a look at a picture that went to DeepSeek and failed for want of its key.
The user should choose who makes their pictures, the way Settings › Speech lets them choose who
hears them, and pay that company directly.

## Decision

- **Settings › Image lists five cloud providers, each on the user's own key**, on the provider
  card and key sheet Speech and Language use: OpenAI (GPT Image 2), Google Gemini (Nano Banana
  2.1), xAI (Grok Imagine 2.0), Black Forest Labs (FLUX 3.1) and OpenRouter (Nano Banana 2.1, one
  key that also reaches the other providers' models). Anthropic makes no pictures. Each provider
  has one model, the one its docs recommend for new work, declared once in
  `atlas/image_models.py` with its dated list price and what its card should say it asks first
  (billing on Google, prepaid credits at BFL and OpenRouter, an organization check at OpenAI).
- **A key is kept only once its provider takes it**, in the profile's key file under the
  provider's own name (`provider_keys`), as Speech keeps its keys. The check is each provider's
  free read that makes no picture: its model list (OpenAI, Gemini), its key (xAI, OpenRouter), its
  credits (BFL). Test asks the same about a key typed or saved and keeps nothing. A refusal names
  the provider; xAI's and BFL's answers to a wrong key were probed with a made-up key on
  2026-12-07 (xAI 400 "Incorrect API key provided", BFL 403, or 422 "Invalid API key format" for
  one not shaped as BFL's keys are).
- **config.yaml's `image_model:` names the model in use.** The first key that works makes the
  pictures when nobody did; Use moves them to another provider set up; removing the key of the one
  in use drops the choice. With no choice, OpenAI's key given to the engine still makes them, so
  an Atlas that made pictures before keeps making them with no step. models.yaml's `images:` goes.
- **The picture tool is always offered and never rests on the chat's model.** `GenerateImage`
  reads the model in use and its key at each call, whatever runs the chat (Atlas's key, the
  user's key, their Claude or ChatGPT plan). With nobody set up it answers in plain words: "Atlas
  can't make pictures yet: nobody is set up to make them. Pick who makes them in Settings ›
  Image." The app map names the section, so Atlas can link it.
- **Each provider is asked as its docs say** (`atlas/integrations/image_providers.py`, read
  2026-12-07): OpenAI's Images API (generations, or edits with reference pictures as multipart
  parts) at a pixel size per ratio; Gemini's `generateContent` asking for an image at 1K in the
  ratio wanted; xAI's images API at 1k, low quality, as base64; BFL's FLUX 3.1 in quality mode at
  1 MP, submitted and then polled at the `polling_url` it gives, the picture fetched at once from
  its link, which lasts minutes; OpenRouter's Images API at 1K. All five take the five ratios
  Atlas offers. Each model takes at most its own number of reference pictures (16, 14, 5, 10, 14).
  The file is named for what came back (`.png`, `.jpg` from xAI or Gemini, `.webp`).
- **Each picture still costs as a model call.** The most it can cost is held before the call
  (`allowances.reserve`) and settled at the provider's own figure where its answer gives one
  (OpenAI's tokens at the list price, xAI's `cost_in_usd_ticks`, BFL's credits at 100 to the
  dollar, OpenRouter's `usage.cost`), else the list price; the call is recorded under its provider
  and model (`paid_calls`). List prices read 2026-12-07: OpenAI $5/$8/$30 per million text in,
  picture in and out tokens; Gemini $0.0336 a 1K picture plus about $0.0016 a reference; xAI
  $0.04 a picture plus $0.01 a reference; BFL $0.03 a 1 MP picture (half price to 2026-12-17,
  then a quarter off to 12-31, which its own figure carries); OpenRouter Google's price. A refusal
  costs nothing; no answer, or a BFL picture that failed after it began, stays uncertain at its
  hold. Nothing is tried twice: a second try is a second charge the hold didn't cover.

## Considered options

- **Reuse the Language page's key** for OpenAI and Gemini: that key is sealed in the Vault and
  belongs to the chat's model choice; Speech already keeps provider keys in the key file. A user
  who keyed OpenAI on Language pastes it again on Image.
- **Several models per provider** (OpenAI's 2.6 Sunburst and Flare, Gemini's Pro and Lite, FLUX
  fast mode): one each keeps the page to five cards; a second model is one more row in the table.
- **OpenRouter's chat completions** for pictures: the docs say models served only by its Images
  API need `POST /api/v1/images`, which also reports the call's cost.
- **A picture made on this computer, free.** The only fit found for a 16 GB Mac is FLUX.2 klein
  4B at 4 bits through mflux (Apache-2.0): about 4.6 GB of weights and 1.1 GB of packages, likely
  tens of seconds a picture, never timed here (the Mac's disk ran out mid-download). Left for a
  later, optional download on this page, as Speech downloads its local models.

## Consequences

- A new provider is one `ImageModel` in `image_models` and one entry in `image_providers`'
  table, with its documented request, answer, free key check and refusal.
- No real key reached any provider while this was built: every request and answer shape is from
  the providers' docs, and only the wrong-key answers were probed. The first real picture on each
  provider confirms them; Gemini's `v1beta` path for Nano Banana 2.1 (its examples use `v1`) and
  the media type it answers with are the least certain.
- `verify-atlas`'s `image` fixture stands each provider in with the documented shapes.
