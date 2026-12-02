"""The action decision: whether a call runs now, waits on a card, is refused or is left to its
Open item's check, asked before the call runs (`before_a_call.decide_call`) and again when its
card is made (`when_a_card_is_made.decide_card`, applied by `carry_out`), each answered as one
`decision.Decision`, with the rule tables both read: the floor (`floor`), the send and edit
policies (`sends`, `edits`), who a card is for by its run (`run_rules`), the scope check (`scope`)
and the permission level (`levels`). Each module is imported by its own path: this file imports
nothing, so the registry can import the leaves that don't import it back."""
