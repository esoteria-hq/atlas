# OpenAI Responses API only

Amended by `docs/adr/2026-11-25-a-user-can-run-atlas-on-their-own-model-key.md`: a call on a
user's own Anthropic or OpenRouter key goes through the Messages API, said again from the
Responses body this transport writes (`harness/messages_transport.py`). Atlas's own models and a
user's own OpenAI key stay on the Responses API.

The harness calls OpenAI through the Responses API and sends `reasoning.effort` explicitly. Old
Atlas ran on Chat Completions until that endpoint began rejecting every tool-using turn for
`gpt-5.6-luna` because the model carries a server-side reasoning effort (old Atlas ADR-522).
Prompt caching works the same on both, so Chat Completions buys nothing back.
