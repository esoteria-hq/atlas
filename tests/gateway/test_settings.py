"""What the gateway and the builder are set to: the file's word, else the defaults."""

import json
from pathlib import Path

from atlas.gateway import settings


def _memory(tmp_path: Path, gib: int) -> Path:
    meminfo = tmp_path / "meminfo"
    meminfo.write_text(f"MemTotal:       {gib * 1024 * 1024} kB\nMemFree:  1 kB\n")
    return meminfo


def test_with_no_file_the_server_holds_what_its_memory_does(tmp_path: Path) -> None:
    read = settings.read(tmp_path / "gateway.json", _memory(tmp_path, 32))

    # 2 GiB for the server, then each user at half its 6 GiB cap.
    assert read == settings.Settings(price=None, most_reps=10, downloads=None)


def test_the_file_sets_the_price_the_room_and_the_downloads(tmp_path: Path) -> None:
    path = tmp_path / "gateway.json"
    path.write_text(
        json.dumps(
            {
                "price": "price_1",
                "most_reps": 40,
                "downloads": "https://downloads.esoteria.ai/atlas/",
            }
        )
    )

    read = settings.read(path, _memory(tmp_path, 8))

    assert read == settings.Settings("price_1", 40, "https://downloads.esoteria.ai/atlas")


def test_memory_that_cant_be_read_holds_one(tmp_path: Path) -> None:
    assert settings.default_most_reps(tmp_path / "missing") == 1


def test_the_gateway_reads_its_settings_again_only_after_a_while(tmp_path: Path) -> None:
    path = tmp_path / "gateway.json"
    path.write_text(json.dumps({"price": "price_a"}))
    now = [0.0]
    read = settings.cached(lambda: settings.read(path, tmp_path / "meminfo"), clock=lambda: now[0])

    first = read().price
    path.write_text(json.dumps({"price": "price_b"}))
    soon = read().price
    now[0] += settings.READ_AGAIN_AFTER + 1

    assert (first, soon, read().price) == ("price_a", "price_a", "price_b")


def test_a_publishable_key_turns_the_card_box_on_and_a_secret_one_never_does(
    tmp_path: Path,
) -> None:
    path = tmp_path / "gateway.json"
    path.write_text(json.dumps({"stripe_publishable_key": "pk_test_fake"}))
    assert settings.read(path, _memory(tmp_path, 8)).publishable_key == "pk_test_fake"

    path.write_text(json.dumps({"stripe_publishable_key": "rk_test_fake"}))
    assert settings.read(path, _memory(tmp_path, 8)).publishable_key is None


def test_a_free_weeks_model_allowance_is_fifteen_dollars_unless_the_file_says_otherwise(
    tmp_path: Path,
) -> None:
    path = tmp_path / "gateway.json"
    unset = settings.read(path, _memory(tmp_path, 8)).free_week_model_usd
    path.write_text(json.dumps({"free_week_model_usd": 25}))
    raised = settings.read(path, _memory(tmp_path, 8)).free_week_model_usd
    path.write_text(json.dumps({"free_week_model_usd": "lots"}))
    unreadable = settings.read(path, _memory(tmp_path, 8)).free_week_model_usd

    assert (unset, raised, unreadable) == (15.0, 25.0, 15.0)


def test_the_own_key_plans_price_is_read_as_the_full_plans_is(tmp_path: Path) -> None:
    path = tmp_path / "gateway.json"
    path.write_text(json.dumps({"price": "price_full", "own_key_price": "price_own"}))
    read = settings.read(path, _memory(tmp_path, 8))
    assert (read.price_of("atlas-key"), read.price_of("own-key")) == ("price_full", "price_own")

    path.write_text(json.dumps({"price": "price_full", "own_key_price": ""}))
    assert settings.read(path, _memory(tmp_path, 8)).own_key_price is None


def test_boolean_capacity_in_gateway_settings_falls_back_to_memory_default(
    tmp_path: Path,
) -> None:
    meminfo = _memory(tmp_path, 32)
    path = tmp_path / "gateway.json"

    path.write_text(json.dumps({"most_reps": False}))
    when_false = settings.read(path, meminfo).most_reps

    path.write_text(json.dumps({"most_reps": True}))
    when_true = settings.read(path, meminfo).most_reps

    assert (when_false, when_true) == (10, 10)
