"""Why a card can't be decided as asked: the one refusal every check raises, in the user's words,
kept apart so a check of its own (`spend_approval`) and the checks it joins
(`approval_authority`) raise the same thing."""


class CardRefused(Exception):
    """The card can't be decided as asked; the message says why, for the user."""
