# A user can run Atlas on their own model key, on a cheaper Plan

Atlas is about to be passed on to guests at a party. Each guest gets a free week on Esoteria's
key, a Free plan with an end date. After that they pay the full Plan ($259 a month), which
includes Atlas's model, or they bring their own model key on a cheaper Plan. Until now every
profile's model calls went out on the server's keys in `/etc/atlas/keys.env`, shared by every
profile (`config.secret`, `harness/model_apis.py`). A profile had no key of its own.

## Decision

- **The own-key Plan is a second Stripe Price.** The gateway's settings name `own_key_price`
  beside `price`. Start your Atlas offers both, each at the amount Stripe says that Price costs.
  The Plan records which key it runs on from the Price its subscription paid when the gateway
  first heard of it, and keeps it: a later change to either Price in the settings never moves a
  subscriber onto Esoteria's key. A Free plan always runs on Atlas's key. The amount is the
  developer's to set in Stripe; no code names it.- **The gateway names the Plan to its profile** in `x-atlas-plan` (`atlas-key` or `own-key`),
  a header only it sets, as it names the Account
  (docs/adr/2026-11-07-the-gateway-names-the-account-to-its-profile.md). The engine keeps the
  latest in `model_plan`, because proactive work calls the model with no request in hand. A
  profile never told (a Mac with no gateway) runs on Atlas's key. When a Stripe event moves the
  Plan to the other key, the gateway closes the Account's open sockets, so the desktop's next
  one tells the profile at once.
- **The user's key is a sealed setting beside the Vault**, one row in `own_model_key`: the
  provider, the model, the key sealed with the Vault's key and bound to its provider, as
  `cloud_secrets` are (`store/model_keys.py`). It leaves the store only for the model's client.
  It is masked in everything Atlas shows the model or keeps, and no answer carries it. Settings ›
  Model saves it (`model_key.save`) only after one free read with it works: `GET /v1/models` at
  OpenAI and Anthropic, `GET /api/v1/key` at OpenRouter, `GET /models` at DeepSeek,
  `GET /v1/models` at Kimi and `GET /v1beta/models` at Gemini, its key in `x-goog-api-key`,
  never in the address (Google refuses a key with a 400 `API_KEY_INVALID`, not a 401, so that
  reason reads as refused too). A refused key is said in plain words and nothing is kept. A
  save with no key (added 2026-12-03) changes the model alone: it keeps the key saved for the
  same provider, a model server's only at the address it was saved for so it never goes to
  another unasked (`model_keys.kept`), and reads with it again before the new model is kept.
  Another provider asks for its own key.
- **Whose key a call goes out on is one table** (`model_keys.use`). A working own key is used on
  either Plan. On the own-key Plan, a missing, refused or unopenable key stops the call with
  `YourKeyNeeded`, a `ModelNotSetUp` in the user's words ("Add one in Settings › Model"), so the
  run waits as it does for a server with no key or a used-up Model allowance
  (`store/model_holds.py`) and goes on once a call works; its reply ends with the reason
  `your_key`, so a held chat says to add the key and a Compose press says the same. Atlas's key
  is never used there. On Atlas's Plan, a refused or unopenable key falls back to Atlas's key,
  and Settings says so of a refused one. A key the provider refuses mid-run (401 or 403) is kept
  as refused until a new one is saved. A chat title or routine description refused for want of a
  key isn't counted as a try, by the same rule as a used-up allowance: the chat is named as its
  held run carries on (`Titler.chat_goes_on`), and the descriptions' next pass writes theirs.
- **The switch is per call, not per process.** Every Responses transport built with the
  profile's database reads the stored key on each call (`harness/own_model.py`) and makes its
  client again only when the key changes. Saving a key takes effect on the next call: no
  restart, and the worker sees it too. That covers the chat, Subagents, Auto Review, titles and
  side calls. Compression sizes its budget from the route the call takes
  (`OpenAITransport.usable_tokens`), so a smaller own model compresses before it overflows.
- **How each provider is reached is a table** (`atlas/model_providers.py`), not an if chain:
  its API, address, key header, check call, suggested models and request budget.
  - OpenAI uses the existing Responses transport with the user's client and model.
  - DeepSeek and Kimi, added 2026-12-03, use it too, at their own addresses. Each row names the
    Model API whose differences its calls take (`api`, a name in `harness.model_apis`), so a call
    on the user's DeepSeek or Kimi key is shaped as Atlas's own call to that API
    (docs/adr/2026-10-24-models-run-on-any-responses-api.md): their efforts, reasoning resent as
    text, DeepSeek's thought before calls and `user` id, Kimi's wrap-up without tools. OpenAI,
    Anthropic and OpenRouter name OpenAI's, as before; the Messages transport says OpenAI's
    body again.
  - Anthropic uses a new Messages API transport (`harness/messages_transport.py`). It takes the
    Responses body the existing transport writes and says it again as a Messages request:
    instructions as the cached system prompt, developer notes as the user's turn, each turn's
    tool results first, tools as `input_schema`, structured output as `output_config.format`, and
    the effort as `output_config.effort`. It streams back the same parts. A thinking block is
    stored as the reasoning item it came as and resent unchanged, to the same model only.
    Anthropic's OpenAI-compatible endpoint was ruled out. Its own docs call it "not considered a
    long-term or production-ready solution", it has no prompt caching, and it doesn't return
    thinking (platform.claude.com/docs/en/api/openai-sdk, read 2026-11-25).
  - OpenRouter goes through the same Messages transport, at `https://openrouter.ai/api` with a
    Bearer key. Its Messages-compatible surface carries Claude Code to any model it routes to.
    Its Responses API was ruled out for now: its docs disagree on the stream's event names
    (`response.done` and `response.content_part.delta` on one page, `response.completed` and
    `response.output_text.delta` on another; openrouter.ai/docs/api/reference/responses, read
    2026-11-25). The transport reads `response.completed`, so a stream that ends with the
    other event would leave every call unfinished. One adapter serves two providers.
  - Gemini, added 2026-12-03 so a user who pays for no AI can run Atlas on Google's free key,
    goes through a third adapter of the same kind (`harness/generate_content_transport.py`): the
    Responses body said again as Gemini's own `streamGenerateContent`. Four routes were
    prototyped on 2026-12-03 against Google's live endpoint with no real key at hand, sending
    Atlas's own Responses body for a tool turn and a structured title call; Google's parsers for
    generateContent and Chat Completions read a body's fields and types before the key, so an
    answer naming only the key means the shape is taken. Google's OpenAI-compatible endpoint has
    no Responses API (`POST /v1beta/openai/responses` answers 404). Its Chat Completions took
    the body once `reasoning_effort` and a `thinking_config` weren't sent together (a 400
    otherwise), but it is labelled beta, its errors carry no reason (a bad key is only "Please
    pass a valid API key"), it answers errors as a JSON list, thought signatures ride a Google
    extension on each call, and Atlas has no Chat Completions transport
    (docs/adr/2026-10-24-models-run-on-any-responses-api.md keeps one off until a model is served
    only that way). The Interactions API is Google's recommended interface and the nearest to the
    Responses API (input steps, thought steps carrying signatures, `store: false`), but it checks
    the key before the body, so its shape couldn't be confirmed, and it changed its schema
    incompatibly in May 2026. generateContent took the whole turn unchanged: the system
    instruction, function declarations with `parametersJsonSchema`, function calls with ids and
    thought signatures, function responses, `thinkingLevel` with `includeThoughts`, and
    `responseJsonSchema`. Google calls it legacy but fully supported, Atlas already speaks it
    (the video Subagents), and its errors name their reason and quota. Each reply's thought
    signature is stored as a reasoning item naming its call and resent on it, to the same model;
    a call another model made goes with Google's documented `skip_thought_signature_validator`.
  - The Gemini row offers the models Google's pricing page lists free of charge on its free tier
    (`gemini-3.5-flash-lite`, `gemini-3.8-flash`, `gemini-4-hydrogen`; aistudio.google.com/docs/
    pricing, read 2026-12-03), so the form says the key is free up to Google's limits, and that
    on the free tier Google may use what Atlas sends to improve its products, as that page says.
    `gemini-3.5-flash-lite` comes first, the form's default: on the live free-tier key it alone
    had room for a day of Atlas's calls (Consequences).
    Its request budget is 200,000 tokens, far below the models' 1,048,576: the free tier counts
    tokens a minute per project, and Atlas's chat sends about 58,000 tokens of instructions and
    tools on every call, so a smaller budget compresses a long chat before one call nears that
    limit.
  - The free tier's limits answer 429 with the quota they name. A minute's (requests or tokens)
    is retried as any busy model's is, no sooner than Google's `RetryInfo` delay, and says
    "Gemini's free tier takes only so many calls a minute" when the tries run out. A day's renews
    at midnight Pacific time, so trying sooner can't work: it is `UsedUpUntil`, held as a plan at
    its usage limit is (`plan_limit.waits`): work nobody waits on waits `plan-limit` until then,
    and the user's own chat turn ends at once saying the allowance is used up for that model,
    when it renews, and that another Gemini model may still have some. A model the free tier
    doesn't include answers a 429 naming every free-tier quota with no `quotaValue` ("limit:
    0"); no wait renews it, so it waits on the user as a refused key does, saying the free tier
    doesn't include that model. Google's 503 "high demand" names the busy model and another
    Gemini model as the way out when the tries run out. Google counts each 503 against the day's
    requests, so the Gemini row gives a busy model fewer tries (`model_providers.BusyTries`,
    added 2026-12-03): a run's call two where Atlas's own model gets six, and a call beside a run
    (a chat's title, compression's summary, a quantum's closing call) one. Every other row
    keeps Atlas's usual tries.
- **A call on the user's key is priced at nothing** (`own_model.NOTHING`). Its tokens are kept in
  `usage`; the user's provider bills them. So it never counts toward a free week's Model allowance
  (docs/adr/2026-11-25-the-builder-enforces-a-free-weeks-model-allowance.md), whose sum of `usage`
  adds nothing for it, and the allowance never holds it: the transport reads the builder's line
  only for a call going out on Atlas's key.

- **A guest can pay during their free week**, one path whether their Model allowance is used up
  or the letter two days before the week's end asks them to. The week is a Free plan with an end,
  on Atlas's key. Your plan offers each Plan on offer while it lasts (`on_free_week`), from the
  app's Start a plan too: the app opens `/plan?from=app`, the website `/plan`, and the choice goes
  through Checkout with `from=app` kept, ending back in the app. Paying replaces the week at once:
  a paid-up subscription takes the place of a Free plan that ends (`plans.paid_over`, read by both
  `/plan/start` and `stripe_events`), where before it was cancelled as a second Plan. The builder
  then lifts the allowance's line, since the Plan is no longer the week. Moving to the Own-key
  plan so closes the Account's sockets like any move to the other key, and the profile runs on the
  user's key from its next request; held work goes on once they save it. A Free plan with no end
  (Esoteria's guest list) is offered no price and can't be paid over, as before.

## Consequences

- No live call has been made yet: no key was at hand. The wiring is proven on scripted
  providers. Anthropic's and OpenRouter's Messages streams, and OpenRouter with a model that
  isn't Claude, wait on a real key.
- Gemini ran live on a real free-tier key on 2026-12-03 (verify run
  `2026-12-03-17-07-24-479479`): chats answered, a tool call and its signature went back,
  and all 17 of Atlas's JSON formats were taken as written, on `gemini-3.5-flash-lite`. The free
  tier allows 250,000 input tokens a minute per model, cached tokens counted in full, so about
  three of Atlas's 60,000 to 90,000-token calls a minute; a fourth waits about 50 s.
  `gemini-3.8-flash` allows 20 requests a day, and Google's 503s count toward them: it answered
  only "high demand" for over half an hour, and its 20 were spent on those with no answer.
  `gemini-4-hydrogen` answered only 503s. A chat's ordinary turn made one call, a turn with a
  tool call two, and one Rolodex update nine.
- A run's spending caps (a Rolodex reading's daily limit) don't count calls on the user's key,
  since they cost nothing here. Atlas can spend more of the user's provider credit than a cap
  would allow on Atlas's key.
- Out of scope, so still on Esoteria's keys and money on every Plan: the video Subagents keep the
  server's Gemini key, the model relay of coding jobs keeps the configured model, pictures keep
  the server's OpenAI key, speech-to-text keeps Esoteria's Deepgram key, web search keeps
  Esoteria's Tavily key, and the developer's Rerun tool (`atlas rerun`) calls the models
  models.yaml names.
- The suggested model names are a starting list; the user can type any model the provider
  serves. A model that rejects adaptive thinking or `output_config.effort` (an older Claude) is
  refused by its provider with a plain error.
- Unlike `config.yaml`'s model, the user's choice needs no restart. models.yaml still names
  Atlas's own models.
