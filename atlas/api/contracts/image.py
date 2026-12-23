"""Settings › Image on the wire: the providers Atlas can make pictures with, each with its model,
the model in use, and each provider's key (image.get, .choose, .save_key, .test_key, .remove_key),
which the user may also get by signing in (.sign_in, .cancel_sign_in). A key crosses the wire only
into the engine, on the user's own save or test; no answer ever holds one."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr

from atlas.api.contracts.request_keys import Keyed

type ImageProviderId = Literal["openai", "gemini", "xai", "bfl", "openrouter"]
# Where a provider's key is read from: pasted in Settings (the key file), or given to the
# engine's service (its environment), which Remove can't take away.
type ImageKeyFrom = Literal["key_file", "environment"]


class ImageSignInView(BaseModel):
    """A provider that makes Atlas a key once the user signs in to it, with none to copy: whether
    Atlas is `waiting` for the user's browser to come back, and why the last try didn't connect, in
    the user's words. Said before they go: what they pay whom (`pays`), and what the page asks
    (`asks`)."""

    model_config = ConfigDict(extra="forbid")

    waiting: bool
    problem: str | None
    pays: str
    asks: str


class ImageProviderView(BaseModel):
    """A company that makes pictures on its own servers with the user's key: where they make one,
    where the key Atlas has is read from (None: no key), and, where signing in makes one,
    `sign_in`."""

    model_config = ConfigDict(extra="forbid")

    id: ImageProviderId
    name: str
    keys_at: str
    key_from: ImageKeyFrom | None
    sign_in: ImageSignInView | None = None


class ImageModelView(BaseModel):
    """One provider's model Atlas makes pictures with once its key is there, and what it can't do
    or asks first, in the user's words ("" when nothing). `price` is what a picture costs at its
    list price ("about 3¢ a picture"), "" for one with no price a picture."""

    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    provider: ImageProviderView
    cannot: str
    price: str = ""
    model: str = ""
    models: list[str] = Field(default_factory=list)


class ImageCreditView(BaseModel):
    """The model in use can't be paid for: what is short, in the user's words, and the page (`at`)
    and the `key` that puts it right. `watch`: Atlas can see it put right, so ask again."""

    model_config = ConfigDict(extra="forbid")

    said: str
    key: str
    at: str
    watch: bool


class ImageView(BaseModel):
    """Every model Atlas can make pictures with, in the order Settings lists them, and the id of
    the one it makes them with now. Atlas `draws` pictures itself in code on every model but one on
    the user's own server: all of them with no image model (`chosen` null), and with one those the
    user asks to have drawn. `on_plan`: with none chosen, the user's ChatGPT plan makes them.
    With none of the three, a picture asked for says to pick one here. `credit`: the chosen model's
    account is short of it, and Atlas `draws` meanwhile."""

    model_config = ConfigDict(extra="forbid")

    chosen: str | None
    draws: bool = False
    on_plan: bool = False
    credit: ImageCreditView | None = None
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


# The providers whose sign-in makes Atlas a key.
type ImageSignInProvider = Literal["openrouter"]


class ImageSignInParams(Keyed):
    """The provider to sign in to. `relay_port`: where the app's sign-in relay takes the browser's
    return on the user's computer, while Atlas runs on another."""

    provider: ImageSignInProvider
    relay_port: Annotated[int, Field(ge=1, le=65535)] | None = None


class ImageSignInResult(BaseModel):
    """The approval page to open in the user's browser, which works once, within the hour, and the
    name that page gives Atlas: its own address."""

    model_config = ConfigDict(extra="forbid")

    url: str
    shown_as: str


class ImageCancelSignInParams(Keyed):
    provider: ImageSignInProvider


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
