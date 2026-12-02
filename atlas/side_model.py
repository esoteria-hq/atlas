"""The model Atlas's side calls use outside any run (offer replies, page suggestions, write-up
parts): the engine's one transport, built with the profile's database so a call goes out on the
user's own model key when there is one (`api.app`, `harness.own_model`), and the reasoning effort
those reads take."""

from dataclasses import dataclass

from atlas.config import Effort
from atlas.harness.openai_transport import OpenAITransport


@dataclass(frozen=True)
class SideModel:
    """The model a side call reaches, and the reasoning effort it reads at."""

    transport: OpenAITransport
    effort: Effort
