# Atlas owns chat history, not OpenAI

Each session's messages live in the profile's SQLite database and the whole history is resent on
every turn with `store: false` and no `previous_response_id`, carrying the model's encrypted
reasoning items back so it keeps its train of thought. The system prompt is built once when a
session starts, saved on the session row and reused byte-for-byte, so every request in a session
starts with the same prefix across turns and server restarts and OpenAI's prompt cache keeps
hitting. On gpt-6-luna an identical prefix is found without a key and stays cached for 30 minutes
after its last use; `prompt_cache_key` is set to the profile only to keep each rep's cache
accounting separate. This is
how Hermes runs on the Responses API. We chose it over OpenAI-held conversation state because the
history must be searchable by the agent (`session_search`), stay inside the rep's profile, outlive
OpenAI's retention and survive a model change; the cost is resending history each turn (cheap
once cached) and compressing long chats ourselves.
