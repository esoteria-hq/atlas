"""`atlas chrome set-up`: the key Atlas's Chrome answers to, its hash for the service, and the
config line that points the engine at it; run again, it ends the same."""

import hashlib
import stat

import pytest

from atlas import browsing_place, paths
from atlas.cli import main
from atlas.integrations.cloud_computer_config import where_atlas_browses


def _files() -> tuple[str, str, str]:
    return (
        paths.atlas_chrome_key().read_text(),
        (paths.atlas_chrome_dir() / "key.sha256").read_text(),
        paths.config_file().read_text(),
    )


def test_set_up_gives_the_profile_atlas_chrome_and_the_service_its_keys_hash() -> None:
    paths.config_file().parent.mkdir(parents=True, exist_ok=True)
    paths.config_file().write_text("timezone: America/New_York\n")

    main(["chrome", "set-up", "--port", "8791"])

    key, key_hash, written = _files()
    assert len(key) >= 32
    assert key_hash == hashlib.sha256(key.encode()).hexdigest()
    assert written == "timezone: America/New_York\natlas_chrome: http://127.0.0.1:8791\n"
    assert browsing_place.atlas_chrome_address() == "http://127.0.0.1:8791"
    assert where_atlas_browses() == "atlas_chrome"
    assert stat.S_IMODE(paths.atlas_chrome_key().stat().st_mode) == 0o600
    assert stat.S_IMODE((paths.atlas_chrome_dir() / "key.sha256").stat().st_mode) == 0o600
    assert stat.S_IMODE(paths.atlas_chrome_dir().stat().st_mode) == 0o700
    assert paths.atlas_chrome_dir() == paths.atlas_home() / "atlas-chrome"


def test_off_points_the_engine_at_no_chrome_and_set_up_brings_it_back_on_the_same_key() -> None:
    main(["chrome", "set-up", "--port", "8791"])
    key, key_hash, _ = _files()

    main(["chrome", "off"])

    assert where_atlas_browses() == "none"
    assert _files()[:2] == (key, key_hash)
    main(["chrome", "set-up", "--port", "8791"])
    assert _files() == (key, key_hash, "atlas_chrome: http://127.0.0.1:8791\n")
    assert where_atlas_browses() == "atlas_chrome"


def test_set_up_twice_ends_the_same_as_once() -> None:
    main(["chrome", "set-up", "--port", "8791"])
    once = _files()

    main(["chrome", "set-up", "--port", "8791"])

    assert _files() == once


def test_set_up_on_another_port_keeps_the_key_and_moves_the_address() -> None:
    main(["chrome", "set-up", "--port", "8791"])
    key, key_hash, _ = _files()

    main(["chrome", "set-up", "--port", "8792"])

    assert _files() == (key, key_hash, "atlas_chrome: http://127.0.0.1:8792\n")


@pytest.mark.parametrize("port", ["0", "70000", "-1"])
def test_set_up_refuses_a_port_that_isnt_one_and_writes_nothing(port: str) -> None:
    with pytest.raises(SystemExit) as refused:
        main(["chrome", "set-up", "--port", port])

    assert refused.value.code == 2
    assert not paths.atlas_chrome_key().exists()
    assert browsing_place.atlas_chrome_address() is None
