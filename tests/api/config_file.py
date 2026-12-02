"""Writing the profile's config.yaml for a test."""

from atlas import paths


def write_config(text: str) -> None:
    paths.config_file().parent.mkdir(parents=True, exist_ok=True)
    paths.config_file().write_text(text)
