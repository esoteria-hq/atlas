"""The suggestions corpus's two users by the name `--user` and `fixture setup` take."""

from suggestions_founder import FOUNDER
from suggestions_seller import SELLER
from suggestions_world import World

WORLDS: dict[str, World] = {"seller": SELLER, "founder": FOUNDER}
USERS = tuple(WORLDS)
