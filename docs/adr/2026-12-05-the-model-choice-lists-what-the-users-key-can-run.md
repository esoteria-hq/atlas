# The model choice lists what the user's key can run, and Save tries the model

Status: accepted (2026-12-05). Amends the model choice in
`2026-11-25-a-user-can-run-atlas-on-their-own-model-key.md`.

Settings › Model, and Which AI › An AI key, offered each provider's models from a list written
into Atlas (`Provider.models`): two Luna models for OpenAI, three Claude models for Anthropic, and
so on. The box took any other name, but nothing said which, so OpenAI looked as if it served only
Luna. Save checked the key with a free read and never the model, so a mistyped model, or one that
can't call tools, failed at the user's first chat.

## Decision

- **The engine reads the provider's own model list with the key** (`model_key.models`, a read
  with no request key). The key typed in the box goes to the engine for that one read and is
  never kept; with none typed, the key saved for that provider is used, a model server's only at
  the address it was saved for. The key never comes back to the window.
- **Each provider's list is read by its own rule, one row each** (`Provider.models_path`,
  `list_shape`, `not_chat` in `model_providers`, read in `harness/model_lists.py`):
  - Anthropic's `/v1/models` names every Claude model, each of which calls tools; only active
    ones are offered.
  - OpenRouter's `/api/v1/models/user` lists the models this key may reach under its own
    settings. A model is offered when its `supported_parameters` holds `tools` and it answers
    with text alone.
  - Gemini's `/v1beta/models` names each model's calls. A model is offered when it takes
    `generateContent` and its name isn't one of the families Google's model pages say can't call
    functions there (speech, pictures, embeddings, music, live audio).
  - OpenAI's `/v1/models` gives an id, a date and an owner, nothing of what a model can do, so
    the families its model pages show without function calling are left out by name (images,
    embeddings, moderation, speech, transcription, realtime and live audio, search, deep
    research, computer use, legacy completions, video, o1-mini).
  - DeepSeek's pricing page marks each model it lists as calling tools. Kimi's list says
    nothing of tools, so each model it lists is offered and Save's try refuses one that takes
    none.
  - The user's own model server: on Ollama, the models `/api/show` says take tools; on another
    server, every model but one named for embeddings.
- **Newest first, by the date the list gives;** Gemini's and DeepSeek's give none, so by the
  version in the name. Atlas's recommended model (`Provider.default_model`) is marked where it
  appears. With no key, or a list that can't be read, Atlas's own suggestions are offered as
  before, its recommended one first.
- **The window shows a choice of the listed models and Another model…**, which opens the box to
  type any name. A model saved before that isn't listed stays in the choice.
- **Save tries the model before keeping it** (`harness/model_tries.py`): after the free key
  check, one short call that offers the model a tool, written by the code that writes a chat's
  call on that provider (`own_model.sent`: Responses, Messages or generateContent) with a chat's
  reasoning effort, thinking and answer length, so a model that refuses those (OpenAI's
  `gpt-4.1` refuses `reasoning.effort`, live 2026-12-05) is refused at Save, not at every chat. A
  model the provider doesn't have for the key, or one it says takes no tools, is refused in plain
  words and nothing is kept; a provider too busy or too slow to answer (a 408, a 429, a 5xx) says
  to try again in a moment, but Gemini's free tier leaving the model out is said as that; any
  other refusal is said with the provider's own words, never logged for a refused key (OpenAI's
  401 names part of it). The user's own model server
  keeps its own check (`model_server.check`), which already makes a small call with a tool and
  keeps a model that can't take one, saying what Atlas can't do on it
  (`2026-12-03-a-user-can-run-atlas-on-their-own-model-server.md`).
- **A model Atlas has no tuning for runs on the provider's safe defaults,** as before: the
  provider's `request_budget` and the Model API's differences.

## Considered options

- **Filter OpenAI's list by trying each model.** It would be exact, but a call per model each
  time the list opens costs the user money and time; the name rule covers the catalog, and the
  try at Save catches the rest.
- **Read OpenRouter's public `/api/v1/models?supported_parameters=tools`.** It filters on the
  server, but lists models the key's own settings block; the per-key list doesn't take that
  filter, so Atlas reads `supported_parameters` itself.
- **Fetch the list in the window.** The window would need the key, which never leaves the engine
  once saved, and a model server's address might be one only the engine can reach.
- **Refuse at Save only when the model answers with a tool call.** A model that thinks first may
  take long to call one; a provider that took the tool and answered is enough.
- **A try with no reasoning settings, at most 64 tokens of answer.** Cheaper, but a model that
  refuses a chat's settings passed Save and then failed every chat.

## Consequences

- Saving a key costs one small call on the user's account, a fraction of a cent (a model thinking
  at a chat's effort thinks a little first); on Gemini's
  free tier it counts as one of the day's requests.
- The name rules for OpenAI and Gemini need a new family added when the provider ships one that
  can't call tools; until then the list offers it and Save refuses it plainly.

## Amended 2026-12-05: Save's try decides before the name rules

Neither OpenAI's nor Google's model list says whether a model calls tools.
OpenAI's `/v1/models` gives `id`, `object`, `created`, `owned_by` and `shutdown_date`
(developers.openai.com/api/reference/resources/models/methods/list). Gemini's `models.list`
gives names, version, token limits, `supportedGenerationMethods`, sampling defaults and `thinking`
(aistudio.google.com/api-reference/models), and a method name like `generateContent` says nothing
of function calling. Both read 2026-12-05. So the name rules stayed the only signal before Save,
and a family missing from them was offered every time, refused at every Save.

- **Save keeps what its try found of the model itself** (`store.tried_models`: provider, model,
  `runs`, `tried_at`, the latest try only). It ran a chat's call with a tool: `runs` 1. The
  provider said the model can't: `runs` 0 (`model_tries.ModelCantRun`). The provider said so in
  one of three ways:
  - **The model takes no tools**, in that provider's own words: OpenRouter's "No endpoints found
    that support tool use", Gemini's "Function calling is not enabled for models/…", OpenAI's
    "'tools' is not supported with this model". Matching the bare word "function" would also
    match a refusal of Atlas's own tool ("Invalid schema for function 'Ready'…", OpenAI and
    DeepSeek live on 2026-12-05), which would hide every model tried.
  - **The model never takes a setting every chat's call sends**: OpenAI's "Unsupported parameter:
    'reasoning.effort' is not supported with this model" (`gpt-4.1` and `gpt-4o`, live
    2026-12-05), Anthropic's "This model does not support the effort parameter", Gemini's "… is
    not supported for this model". The try is built as a chat's call is, so such a model refuses
    every chat too. For Atlas that is the model's fault, the same as having no tools.
  - **OpenAI's Responses API doesn't serve it**: "not supported with the Responses API", which is
    how its audio, search, transcription and realtime models answered a try live on 2026-12-05.
- **Every other refusal is not kept**: the key, the account (OpenAI's "organization must be
  verified"), Gemini's free tier, a busy provider, anything else the provider says. Each of these
  belongs to the key or the moment, or isn't known to be about the model, so it says nothing about
  the model for later.
- **The list reads the kept outcome first** for every provider. A model refused once is no
  longer offered, and a model a name rule leaves out that ran is offered. A model never tried
  falls back to the provider's own rule. "Another model…" still takes any name. Saving it tries
  it again, and the latest try replaces the old one.

Considered:

- **Mark unverified models "untested" instead of hiding.** On a live OpenAI key on 2026-12-05,
  all 53 models the name rules keep would carry the mark, so the mark tells the user nothing.
- **Drop the name rules for the kept outcomes.** OpenAI's list had 100 models and 47 of them
  can't run (images, speech, embeddings and more). Without the rules, each of those would have
  to fail one Save before it left the list.
- **Try each listed model when the list opens.** That is still one paid call per model on every
  open (see Considered options above).

The name rules still need a new family that can't run. Without one, the first Save of that
family's model is refused, and from then on the model is out of that profile's list.
