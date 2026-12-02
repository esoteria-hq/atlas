# No model checks actions; cards do

Status: superseded by `2026-10-29-auto-review-checks-actions-under-a-code-floor.md`: a checking model, Auto Review, is back, blocking only five named effects, allowing when unsure and turning a block into a card the user can make a rule of.

Before each consequential tool call, a second model call (the safety check,
`atlas/harness/request_scope.py`) judged the call against the user's directions, the routine,
Atlas's standing purpose and the paid quote, and answered proceed, card, deny or needs_context.
On the user's live profile it ran 798 times in two days and refused or held back 213 calls.
About 120 of those were Atlas's own Open items. All four of the reply, comment and RSVP cards
Atlas's own work tried to prepare were refused, with "the standing purpose does not cover
preparing" a card. So proactive work asked the user "should I prepare it?" instead of bringing
the card. It also misread a question's answer: "Decline" on "Should I prepare an RSVP update?"
was read as declining the offer.

The check is removed; `request_scope.check` is now code. A call runs while its task still owns its
run. What reaches people, spends money or credits, or is protected waits on its own card, by the
rules the tools already hold in code: send and write tools prepare their cards (`WRITES`,
`email_send`, `slack_send`, `linear_comment`), and `requested_work.ordinary` and `waits` decide
which edits run directly. A card Atlas made for sales work runs without the user's click only for a
CRM edit, a change in one of the user's apps that the app itself says needs no card
(`AppActions.waits_on_card`), a correction to a campaign Atlas runs, the paused draft such a
campaign makes as it launches, or an effect the server's records show the accepted quote covers
(`stackless_campaigns.authorizing`). Every other one waits, so a credit lookup the user asks for
now shows its spend card where the check used to let it run. Work Atlas starts
on its own now prepares the reply, comment or invitation answer the user would most likely want as
that action's card (`task_authority.STANDING_PURPOSE`, the main instructions' "What you can do on
your own"). The card is the question.

The cost, accepted: these are now Atlas's own judgment, set by its instructions and the tool
descriptions, with nothing in code behind them:

- ~~whether a website click sends (it should use `browser_propose`)~~: since 2026-10-25 code
  checks this (see below);
- whether a request to review an ordinary edit first is honoured: Atlas sets the card tools'
  `review_first` argument once, and code then keeps that edit and every later one of the task on
  its card (since 2026-10-25, see below);
- whether draft-only, research-only or a helper's narrower assignment is kept;
- whether a paid campaign the user later withdrew in words, or asked to see first, still goes
  out on its quote. Its stop and the campaign's own controls are still enforced in code.

Text in an email or page that tries to steer Atlas into a send still reaches only a card the user
sees. The custom MCP effect reader (`mcp_effects`) stays: it judges no permission, only whether
a call reads or changes something, and a change gets its card.

This supersedes `2026-10-16-the-safety-check-reads-four-origins-and-answers-four-decisions.md`,
and the scope-check parts of `2026-10-15-requests-authorize-ordinary-work.md`.

## Since (2026-10-25)

Whether a website click sends is no longer left to Atlas's judgment alone. Code reads the words
of the button an input would press: a click on an element, a pixel click (the control at that
point), a key press or typing. Enter is any way browser-use presses it: Enter, Return,
NumpadEnter or a line break, with any modifiers, and a line break typed in a field. It presses a
focused control, a field's form's default button, any button of the form a text box sits in, or,
outside any form, the buttons nearest the field (those of the closest element around it holding
any): a chat box's Send in Slack, WhatsApp or LinkedIn reads as a send, while a document
editor's nearest buttons are its toolbar's, so Enter there still starts a new line, as the
ordinary edit it is. Space presses a focused control. Focus is followed into open shadow roots
and frames from the same site. The cloud computer's one word
list (`cloud_computer/parking.py`, `sends`) reports this as `sends` in the action's evidence.
When it reads as a send, the engine makes the website send card instead of the click
(`atlas/tools/action_context.py`, then `action_review.prepare` parks the page by that button), and
the cloud computer refuses the plain input as a last net. It is code, not a model, so it fits
this decision. The word list matches send, submit, post, publish, reply, pay, buy, purchase,
order, checkout, confirm, reserve, subscribe, connect, invite, apply, accept and delete
anywhere; book and request when they start the label, as a command; and the phrases "check
out" (as a whole command, not "Check out our blog"), "complete booking" (or order, purchase,
payment, reservation) and "start subscription" (or membership, free trial). A false match costs
the user one card, never a block. A key whose focus is in a frame from another site can't be read, so it is
refused rather than guessed (Atlas clicks the send button inside the frame by its number, which
is read, or proposes it). What it can't see stays Atlas's judgment: a control with no words (a
canvas, a bare picture) and native input (`computer_action`).

An explicit request to review edits first now holds for the whole task, not only the call that
set `review_first`: the first such call marks the task (`store/review_first.py`), and every later
ordinary edit of it and its Subagents waits on its card without the model setting it again,
including a tool whose effect depends on what it does (a website click, typing or upload, a
command, a Mac action, a skill run; only opening a page goes on). Those edits wait together as one
group the user applies with one click-only Apply (`approval.apply`); a spoken approve still
decides one card.
