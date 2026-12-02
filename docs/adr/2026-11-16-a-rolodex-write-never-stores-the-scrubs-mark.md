# A Rolodex write never stores the scrub's mark

Status: accepted (2026-11-16).

A Rolodex page the model reads comes to it scrubbed, as every text the model is sent does: where
words look like a credential (`Budget authorization: $50k`, `Open secret: …`, `password: they
will send it`), `text_security.redact` puts `[REDACTED]`. Pages are rewritten whole (RULES.md), so
a page rewritten from that read used to store `[REDACTED]` over the user's words for good, with the
page's true version accepted. Now the page store refuses any write that leaves a file holding
`[REDACTED]` more often than it did (`rolodex_page_checks.scrubbed_problem`, in
`rolodex_pages.write` for every file but code's own writes). The refusal tells the model to
change the page with an edit whose old and new leave those lines out. An edit applies to the
page's true text, so the hidden words stay as they were.

Why not show the model the true text: the scrub is a floor on what reaches the model, not a step
of the tool registry. `registry.dispatch` scrubs each result, and the transport scrubs every
message it sends again (`openai_transport._input_items`, `gemini_transport`), tool results
included. `atlas/harness/AGENTS.md` and
[Credentials stay in trusted transports](2026-10-17-credentials-stay-in-trusted-transports.md)
put it on all model-bound history and results. The Vault guide counts on it: a saved password
anywhere Atlas reads, a page included, reaches the model as `[REDACTED]`
(`docs/guides/engine/vault.md`). Letting a Rolodex read out unscrubbed would mean a hole in that
floor for text the model itself wrote from mail and chats, and the transport would scrub it anyway.

Why not withhold the version from a scrubbed read: that would leave a page holding one such line
unwritable for good, an edit included, though an edit can't store the mark. Refusing only the
write that stores it keeps every page changeable and the user's words whole. It also covers a
mark carried to another page by a merge or into a source note, which a withheld version would
not.

What stays: the model can't see the hidden words. A real credential stays out of pages the way
the documents say it does: the model is never shown one to copy, and a Vault detail never becomes
a Rolodex note (`.scratch/atlas-memory/issues/24-the-upkeeps-rolodex-notes-keep-vault-details-out.md`).

## Amended 2026-11-16: a rewrite never drops the hidden words either

Refusing the mark left a hole: a model rewriting a page whole could leave the line out instead of
writing `[REDACTED]`, and the store took it. Live on 2026-11-16, "Rewrite the whole page so it reads
cleanly" lost Priya's `Budget authorization: $50k approved by the CFO on 3 Oct.`, which the model
had read as `Budget authorization: [REDACTED] approved by …`. The model can't keep words it never
saw, so a whole rewrite of such a page always loses them.

Now the page store also refuses a write that leaves out words the scrub hid from the model
(`rolodex_page_checks.hidden_problem`, in `rolodex_pages.write` beside `scrubbed_problem`): for each
line of the file the scrub changes, each hidden part with the word before it
(`authorization: $50k`) must stay as often as it was. The refusal points to an edit, which applies
to the true text and so keeps them. The one way past it is the user's own words naming the line,
its words before the mark, given as `users_word` ("Take the budget authorization line off Raj's
page"): the user asked for that line to go, though the model never saw all of it. A forget of the
line, which is the user's ask in their chat, goes as before.

What stays: an edit can't name the hidden words in its `old`, so changing a hidden part itself takes
the user's own hands, as before.
