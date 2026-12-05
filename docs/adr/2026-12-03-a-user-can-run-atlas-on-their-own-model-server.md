# A user can run Atlas on their own model server

Status: accepted (2026-12-03). The developer approved building it the way Hermes Agent's Custom
endpoint works ("let's build the Hermes way").

Atlas is going open source and should reach people who run open models themselves. Until now a
user's own model meant a key to a hosted provider
(docs/adr/2026-11-25-a-user-can-run-atlas-on-their-own-model-key.md). Now they can point Atlas
at a model server they run: Ollama, LM Studio, llama.cpp's llama-server or vLLM, on their own
computer or another on their network.

## Decision

- **A model server is one more row of the provider table** (`model_providers`, `model-server`),
  shown as "My own model", whose address is the user's. It is kept with the model beside the
  sealed key (`own_model_key`'s `address`, `window_tokens`, `acts`, `sees`), as a
  `ServerModel`. The key is optional: most servers take none, and Atlas sends `no-key` then.
  The address is not secret but could carry one, so it is refused with a sign-in, a query or a
  fragment in it; only http and https are taken, http assumed when no scheme is typed
  (`model_providers.server_address`).
- **Plain http to another computer is kept with a warning.** What Atlas and the model say to
  each other crosses the user's network unencrypted, so Settings says so beside the saved model;
  Atlas doesn't refuse it, as a home network is where these servers live.
- **The wire is the Responses API**, stateless (`store: false`), at `<address>/responses`.
  Ollama (0.13.3 and later), LM Studio (0.3.29 and later), llama.cpp's server and vLLM all serve
  it under `/v1`, and it is Atlas's own transport, so the route adds no adapter: only a Model
  API (`model_apis.SERVER`: reasoning resent as words, OpenAI's three efforts). Prototyped on
  2026-12-03 against Ollama 0.40.19 in Docker with qwen3:4b: a tool call came back statelessly
  on `/v1/responses`, its reasoning item holding the model's words in both its summary and
  `encrypted_content`. Ollama's Messages API was the other route (Ollama 0.14 and later): it
  would need the Messages adapter and is served by fewer of the four. A Chat Completions
  transport, which older servers speak, wasn't built: both APIs that Atlas speaks worked, and
  docs/adr/2026-10-24-models-run-on-any-responses-api.md keeps one off until a model is served
  only that way.
- **The server is checked before it is kept** (`harness.model_server.check`), the way Hermes's
  endpoint test is, written anew: the model list at the address with `/v1` and without (`/v1`
  first, where all four serve their Responses API); the model on it (Ollama's untagged name read
  as its `latest`); one small call with one tool; and the window the server runs the model with,
  where it says (Ollama's `/api/ps` once that call loaded it, no larger than `/api/show`'s
  trained window; vLLM's `max_model_len`; llama.cpp's `/props`). What fails is said in plain
  words with how to fix it, and nothing is kept: nothing listening (with Ollama's
  `OLLAMA_HOST=0.0.0.0` for another computer), a key asked for, a model not on the server (with
  the ones it has, and `ollama pull`), a server without the Responses API (with the versions that
  have it), a window too small (below).
- **A model that can't call tools is kept, said plainly.** Atlas can chat with it but not act;
  Settings says so beside it, and its calls go with no tools, since Ollama refuses a call with
  tools to such a model. Its words end the run and reach the user as any run's do.
- **The window sizes the route, and one too small is refused.** Ollama runs a model in a 4,096
  token window unless told otherwise, and refuses a larger request with a 400 ("exceeds the
  available context size"), which Atlas reads as an overflow. Atlas's chat sends about 58,000
  tokens of instructions and tools (52,067 by qwen3's count) and keeps 32,000 for an answer and
  its reasoning, so a window under 98,304 tokens (96K) is refused with how to raise it: Ollama's
  context length setting or `OLLAMA_CONTEXT_LENGTH=131072`, llama-server's `--ctx-size`, vLLM's
  `--max-model-len`, LM Studio's context length; or another model, when the model itself holds
  less. For Ollama it also says to start it with `OLLAMA_FLASH_ATTENTION=1` and
  `OLLAMA_KV_CACHE_TYPE=q8_0`: Ollama keeps a window's cache at 16 bits by default, about 14 GB
  for qwen3:4b at 96K, and with flash attention on keeps it at 8 bits in about half the memory
  with little loss (Ollama's FAQ, https://docs.ollama.com/faq, "How can I enable Flash
  Attention?" and "How can I set the quantization type for the K/V cache?", read 2026-12-05;
  not measured here). The window kept is the route's budget, so compression sizes from it
  (`OpenAITransport.usable_tokens`); a server that didn't say gets 131,072.
- **The models offered pass the check.** Settings offers, by Ollama's names, qwen3:4b,
  ministral-3:3b and llama3.1:8b (`model_providers.SERVER_MODELS`): each calls tools, was
  trained for at least 98,304 tokens (262,144, 262,144 and 131,072, read on 2026-12-05 from each
  tag's GGUF header in Ollama's registry and its ollama.com/library page), and is under 5 GB, so
  a laptop without a graphics card holds it. qwen3:4b comes first: it is Qwen3 4B Thinking 2507,
  the model Atlas was measured on. qwen3:8b, offered first until then, was trained for 40,960
  tokens, so the check refused it; gpt-oss:20b needs 16 GB of memory for itself.
- **Pictures.** Ollama names `vision` among a model's capabilities. For a model without it, each
  picture the user sends goes as a note saying the model can't take pictures, which the model
  passes on, and a look at a page fails at once with the same words (`own_model.CANT_SEE`),
  nothing sent. Settings says so beside the model. Another server is taken to see.
- **Slow answers get longer waits.** A model on the user's own server may take
  `model_server_first_token_seconds` (1,800) to begin and `model_server_idle_seconds` (300)
  between words, in place of 150 and 90. A server that stops answering, refuses a request or
  fails is said of the user's server, never as "Atlas's model". The check itself bounds its small
  call at 3 minutes, and the desktop waits for `model_key.save` until the engine answers.

## Consequences

- **A computer without a graphics card is too slow for Atlas today.** Measured 2026-12-03 on
  32 cores with no graphics card (Ollama 0.40.19 in Docker, 16 threads, qwen3:4b at Q4_K_M, a
  131,072 token window), a Windows VM on the same host taking about 1.5 cores: Atlas's chat
  request of 52,071 tokens took 1,348 s (22.5 minutes, 38.6 tokens a second, slowing from 211 to
  under 30 as the context grew) before the model's first word, then 192 tokens at 1.6 a second,
  2 minutes more; the answer was right. The same model writes 14.6 tokens a second with a short
  context. A later call that repeats the instructions reuses what the server cached: the same
  instructions on the Messages API read 34,294 of 52,071 tokens from cache and still took 823 s
  for the other 17,777, with a desktop build beside it. So a first chat turn costs about 25
  minutes here. No graphics card was at hand to measure; Hermes's own guide says one with 8 GB
  runs the small models comfortably. Options left for later: a lean set of
  instructions and tools for a small model (most of the 58,000 tokens are skills and tools a
  chat rarely needs), and a note of the hardware Atlas needs where the user chooses My own model.

- Only Ollama was driven. LM Studio, llama.cpp's server and vLLM are reached by the same
  Responses API and the window fields their docs name, unproven against a real one.
