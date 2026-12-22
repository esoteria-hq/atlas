"""Settings › Image on the wire: the providers Atlas can make pictures with, each with its model,
the model in use, and each provider's key (image.get, .choose, .save_key, .test_key, .remove_key).
A key crosses the wire only into the engine, on the user's own save or test; no answer ever holds
one."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr

from atlas.api.contracts.request_keys import Keyed

type ImageProviderId = Literal["openai", "gemini", "xai", "bfl", "openrouter"]
# Where a provider's key is read from: pasted in Settings (the key file), or given to the
# engine's service (its environment), which Remove can't take away.
type ImageKeyFrom = Literal["key_file", "environment"]


class ImageProviderView(BaseModel):
    """A company that makes pictures on its own servers with the user's key: where they make one,
    and where the key Atlas has is read from (None: no key)."""

    model_config = ConfigDict(extra="forbid")

    id: ImageProviderId
    name: str
    keys_at: str
    key_from: ImageKeyFrom | None


class ImageModelView(BaseModel):
    """One provider's model Atlas makes pictures with once its key is there, and what it can't do
    or asks first, in the user's words ("" when nothing)."""

    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    provider: ImageProviderView
    cannot: str
    model: str = ""
    models: list[str] = Field(default_factory=list)


class ImageView(BaseModel):
    """Every model Atlas can make pictures with, in the order Settings lists them, and the id of
    the one it makes them with now. Atlas `draws` pictures itself in code on every model but one on
    the user's own server: all of them with no image model (`chosen` null), and with one those the
    user asks to have drawn. `on_plan`: with none chosen, the user's ChatGPT plan makes the ones
    like photographs. With none of the three, a picture asked for says to pick one here."""

    model_config = ConfigDict(extra="forbid")

    chosen: str | None
    draws: bool = False
    on_plan: bool = False
    models: list[ImageModelView]


class ImageGetParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ImageModelParams(Keyed):
    """The model to make pictures with, by its id."""

    model: Annotated[str, Field(min_length=1, max_length=200)]


class ImageSaveKeyParams(Keyed):
    """The key the user pasted for `provider`, checked with it before it is kept. When `key` is
    omitted, keeps the already-saved key to switch `model`."""

    provider: ImageProviderId
    key: Annotated[SecretStr, Field(max_length=8192)] | None = None
    model: Annotated[str, Field(max_length=200)] | None = None


class ImageTestKeyParams(BaseModel):
    """The provider whose key to ask about: the key the user typed, used for this one read and
    never kept, else the one saved for it."""

    model_config = ConfigDict(extra="forbid")

    provider: ImageProviderId
    key: Annotated[SecretStr, Field(max_length=8192)] | None = None


class ImageProviderParams(Keyed):
    provider: ImageProviderId


class ImageKeyCheckView(BaseModel):
    """What the provider said of the key: whether it works, in a sentence for the user. Never the
    key."""

    model_config = ConfigDict(extra="forbid")

    works: bool
    said: str


class ImageKeyResult(BaseModel):
    """Whether the provider took the key, said plainly ("Your xAI key works." or why not), and the
    models as they are after it."""

    model_config = ConfigDict(extra="forbid")

    works: bool
    said: str
    image: ImageView
