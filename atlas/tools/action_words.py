"""The words tool descriptions share about acting for the user: the card every tool that reaches
people prepares, and the credits research, enrichment and campaign tools may use."""

# Email, Slack, Messages, calendar invitations, sharing and campaign sends.
REACHES_PEOPLE = (
    "Calling this prepares a card showing the final recipient, account and content; the user's "
    "yes on it sends it. Report it as waiting, not sent. The one exception: an operation of a "
    "campaign Atlas runs that the user's accepted campaign quote covers, within its limits, runs "
    "without another card, unless the user asked to review first; stops, corrections and "
    "exclusions still apply. A data-only quote never covers sending. Use this action's own card, "
    'not a general "shall I go ahead?" question. A draft-only or research-only request never '
    "calls this."
)

# The direct sends (SendEmail, SendSlackMessage, SendIMessage): Grok's direct send beside the
# draft card, checked by Auto Review under the floor.
SENT_DIRECTLY = (
    "Auto Review checks every send first: when it blocks one, nothing is sent and the message "
    "waits for the user on its draft card with the block's reason; that card is their approval, "
    "so don't retry the send. In the user's chat, a block about the message itself makes no "
    "card: the result says so, and you ask them. One reaching more than 10 people, carrying a "
    "file or a link to a private file always waits on its draft card."
)

# Prospect enrichment and research, the apps' calls, and campaign preparation.
USES_CREDITS = (
    "Preparing research, enrichment or a campaign can use credits on the user's connected tools, "
    "within what they asked for (provider, account, audience, count, sender, content and "
    "timing). It never starts a new paid subscription."
)
