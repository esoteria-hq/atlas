# Browser references preserve observed node identity

The browser-use selector map can reuse an integer for a similar control in another tab. A
preplanned click followed by type can then act on a control the model never saw. Atlas owns
its numeric references, binding each to the captured target and backend node. Repeated reads
retain a connected identity; replacement documents, other tabs and detached nodes cannot
silently acquire an old alias. A private persisted counter reserves new numbers before they
are returned, so browser restart cannot reassign an exposed reference. Numbered pictures use
the same aliases. Missing targets require observation rather than refreshing and rematching.
Process-isolated frame references refuse until the driver supports their target-local input.

The harness also stops later browser inputs from the same model response after the first
input consumes its observation, including deferred tool calls and tab changes. It records
those inputs as not run and gives the partial results back for replanning. Reads can continue,
but the model must see their results before planning another input. This adds model turns for
preplanned multi-input batches in exchange for avoiding input based on unseen page changes.
Scope checks, original-node connectivity, task ownership, Stop and human-control fences still
apply independently; references confer neither authority nor proof that an action succeeded.

Chrome download events identify bytes but do not reliably identify the initiating click:
a delayed export can start during an unrelated later click. Completed files therefore enter
`download_updates` with unconfirmed attribution. They are task observations, not proof of the
current click's effect. The model must inspect the page and file contents separately.
