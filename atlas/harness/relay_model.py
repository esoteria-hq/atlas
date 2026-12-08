"""Where a coding job's call through the model relay goes (`OpenAITransport.relayed`), and what a
job on the Messages API is told when the key it started on is no longer the one runs take."""

from dataclasses import dataclass

from openai import AsyncOpenAI

from atlas.harness.model_apis import ModelApi
from atlas.harness.pricing import Price

NO_MESSAGES_KEY = (
    "This coding job started on your own Anthropic or OpenRouter key, which Atlas no longer uses."
    " Start the job again to work with the AI chosen in Settings › Language now."
)


@dataclass(frozen=True)
class RelayModel:
    """Where a coding job's call through the model relay goes, as a run's call would: the client
    and model, the API's needs, the price, and whether it goes out on Atlas's key, which a used-up
    Model allowance holds."""

    client: AsyncOpenAI
    model: str
    api: ModelApi
    price: Price
    atlas_key: bool
