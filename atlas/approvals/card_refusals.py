"""Why a card can't be decided as asked: the one refusal every check raises, in the user's words."""


class CardRefused(Exception):
    """The card can't be decided as asked; the message says why, for the user."""
