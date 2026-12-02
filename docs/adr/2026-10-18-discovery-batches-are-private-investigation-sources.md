# Discovery batches are private investigation sources

Narrowed by `2026-11-11-first-discovery-keeps-what-a-batch-found.md`: a conversation of the
month is accepted from any batch's run, a quote is taken in its message's own spacing, a batch
whose run waits on the user's decision is settled so the next one begins, and a finished batch's
conversations are checked wherever its finding came from, so the next batch is new mail.

Initial discovery uses the ordinary durable observation, Agent and card lifecycle, but each bounded batch has its own internal connection.discovery source and resource. Paging through old mail does not mean the connection became ready again or a real source changed. Reusing connection.ready for every page would repeatedly trigger accepted workflows and invalidate earlier prepared reviews as investigation continued.

Batch admission keeps the current connection/grant fence and profile isolation. Before execution it refreshes the batch's actual threads; Open item matching uses their mail.thread identities rather than the synthetic batch resource. Publication rereads the selected conversation, compares its complete fingerprint and requires a literal current source quote. If the conversation changed while Atlas researched it, Atlas must reassess the new words before publishing.

Private batch sources are not a new provider-monitoring capability or a separately configurable user workflow. Ordinary mail event ownership and existing unfinished outcomes remain controlling; discovery must not take over a routine's work or repeat an already handled finding.
