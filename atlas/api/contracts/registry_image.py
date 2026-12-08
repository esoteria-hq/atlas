"""Settings › Image: the RPC descriptors that list the image models, choose one, and save, test
or remove a provider's key."""

from atlas.api.contracts.image import (
    ImageGetParams,
    ImageKeyCheckView,
    ImageKeyResult,
    ImageModelParams,
    ImageProviderParams,
    ImageSaveKeyParams,
    ImageTestKeyParams,
    ImageView,
)
from atlas.api.contracts.registry_types import MethodContract

IMAGE_GET = MethodContract(
    "image.get",
    ImageGetParams,
    ImageView,
    "Every model Atlas can make pictures with, each with whether its provider's key is there and"
    " where from, and the one in use (none: nobody is set up). Never a key.",
)
IMAGE_CHOOSE = MethodContract(
    "image.choose",
    ImageModelParams,
    ImageView,
    "Make pictures with this model from the next one on, no restart. Refused (invalid params) for"
    " a model Atlas doesn't know or one whose provider has no key.",
)
IMAGE_SAVE_KEY = MethodContract(
    "image.save_key",
    ImageSaveKeyParams,
    ImageKeyResult,
    "Ask the provider about the user's key in its free read and keep it in the key file only if"
    " the provider takes it; with nobody set up before, its model then makes the pictures."
    " Refused (invalid params) when the text can't be a key; nothing is kept unless it works.",
)
IMAGE_TEST_KEY = MethodContract(
    "image.test_key",
    ImageTestKeyParams,
    ImageKeyCheckView,
    "Ask the provider about the key typed, or the one saved for it, in the same free read Save"
    " makes, and say in a sentence whether it works. Keeps and changes nothing.",
)
IMAGE_REMOVE_KEY = MethodContract(
    "image.remove_key",
    ImageProviderParams,
    ImageView,
    "Forget the provider's key from the key file. When its model made the pictures, nobody is"
    " chosen any more: OpenAI's key the engine was given makes them, else nobody does.",
)

IMAGE_METHODS = (IMAGE_GET, IMAGE_CHOOSE, IMAGE_SAVE_KEY, IMAGE_TEST_KEY, IMAGE_REMOVE_KEY)
