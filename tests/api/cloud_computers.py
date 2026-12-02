"""The profile naming its cloud computer, as an admin sets it up: its address in config.yaml and
the cloud computer's key in the profile's credentials."""

from atlas import paths
from tests.fakes.fake_cloud_computer import ADDRESS, KEY


def name_atlas_chrome(address: str = ADDRESS, key: str = KEY) -> None:
    """Atlas's Chrome on the user's own computer, as `atlas chrome set-up` names it."""
    paths.config_file().parent.mkdir(parents=True, exist_ok=True)
    with paths.config_file().open("a") as config:
        config.write(f"atlas_chrome: {address}\n")
    paths.atlas_chrome_key().parent.mkdir(parents=True, exist_ok=True)
    paths.atlas_chrome_key().write_text(key)


def name_cloud_computer(address: str = ADDRESS, key: str = KEY) -> None:
    paths.config_file().parent.mkdir(parents=True, exist_ok=True)
    with paths.config_file().open("a") as config:
        config.write(f"cloud_computer: {address}\n")
    paths.cloud_computer_key().parent.mkdir(parents=True, exist_ok=True)
    paths.cloud_computer_key().write_text(key)
