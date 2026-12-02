# A send in the cloud computer's browser is parked until the rep approves

A website without a connection has no API request to store on a card: the only way to send is to
click its button. So Atlas fills the page and proposes the click instead of making it.
1. The cloud computer holds that tab still and records what its fields say.
2. The approval card shows those exact words and a screenshot, and the run ends as usual
   (`docs/adr/2026-10-09-proposing-never-blocks-a-run.md`).
3. On Approve, `atlas/approvals` has the cloud computer type in the rep's edits, check the page
   now says exactly what the card shows, and click, without the model.

If the page changed, the card fails, and the rep can press Send themselves on the Screen. If the
tab is gone, the card fails and Atlas fills the page in again when asked. A plain click refuses
buttons that look like send, post, pay or connect. That check is a safety net, not a wall: code
can't always tell which click reaches a person.

## Considered options

- **Hand-off only:** Atlas never clicks Send, and the rep always presses it on the Screen.
  Rejected as the default: it needs the rep present. It stays as the fallback.
- **The run waits on the card,** as Hermes and Grok Bot do. Rejected: it breaks
  proposing-never-blocks, and it can't work at night.
- **A reviewer model checks every click** (Grok Bot's Auto Review). Rejected: it costs a model
  call per click, and a reviewer can be talked round by the page it is reading.

## Consequences

A cloud computer stays awake while one of its tabs is parked, up to a limit. Cards gain a kind that
belongs to no connection.

## Since (2026-10-14)

Tasks own their browsers (`docs/adr/2026-10-10-tasks-own-cloud-browsers-and-displays.md`), so the
page is parked in, and sent from, the browser of the task that parked it: parking names its task
and execution like every browser request, and Send, letting go and the hand-off name that task
too. The task waits for the rep then, holding no lease, so these accept a waiting task's page and
refuse only a deleted one (and Send a stopped one's). The hand-off fallback is the card's **Send it
myself**: the card is set aside, saying the rep sends it themselves so Atlas never does, the page
comes to the front of that browser, and the Screen opens with the rep in control.

A send whose click ends unknown is looked for before the rep is asked: Atlas reopens the page's
address in the task's own browser (it only opens and reads it) and looks for the sent words,
leaving out what sits in fields one types in, where a site may keep an unsent draft. Found, the
card is sent and the task carries on; otherwise the rep is asked as before. A page that doesn't
show the words never counts as not sent.

## Since (2026-10-25)

The plain-click refusal promised above was dropped on 2026-10-10 (when the model's scope check
took over), and that check was removed on 2026-10-23, so for a while nothing in code stopped a
click on a send button. It is back, and wider. The cloud computer reads the words of the button
a click, a pixel click, a key press or typing would press (`parking.PRESSES`, then `sends`),
reports it in the action's evidence (`sends`), and refuses the plain input. The engine reads that
evidence before every such input and parks the page by that button instead, so the user gets
this card, not a refusal (`docs/adr/2026-10-23-no-model-checks-actions-cards-do.md`, Since).
Parking takes the button's number, the point of a pixel click, a field and the words Atlas was
typing in it (put in as words, so the line break that would have sent them is never pressed),
or nothing for the button Enter on the focused field presses. A parked page's button and fields
are found inside its open shadow roots and frames from the same site too. Routing a cloud
computer's browsing through a Mac carries only bytes: the click still happens in the cloud
Chrome, where this check runs.

## Since (2026-10-29)

The errand skills reach buttons that commit the user without sending anything to a person, so
those count as a send too (`parking._SENDS`; every label below is a case in
`cloud_computer/tests/test_send_buttons.py`):

- **Cancelling** counts only with what it cancels ("Cancel subscription", "Cancel my Prime
  membership", "Don't cancel my plan"). A bare "Cancel" closes a dialog, and "Manage
  subscription" only opens a page.
- **Changing a plan** counts ("Upgrade", "Downgrade", "Change plan"); "Compare plans" is a page
  to read.
- **Scheduling** counts as a command alone (Lyft's last button is "Schedule") or naming a visit
  someone else keeps ("Schedule pickup", "Schedule a demo", as "Book a demo" does).
  "Schedule export" and "View schedule" pass.
- **Registering** counts only as a command, so "Gift registry" passes. An event's Register and a
  sign-up form's both count: each hands the user's details to the site on its terms. So do
  "RSVP", "Get tickets", "Join waitlist" and "Notify me"; "Join meeting" passes.
- **A checkout's last step** counts when its button names its charge ("Continue - $42.10") or
  says what it commits ("Place order", "Confirm pickup"). A bare "Continue" or "Continue to
  payment" passes: an order's total shows from the cart onward, so the page can't tell the last
  step from the ones before it, and a card on every step would stall each checkout.
