"""`atlas model-ready`: the deploy's smoke check refuses a release whose configured model has no
key on the server (live 2026-10-25: a deploy switched to DeepSeek without DEEPSEEK_API_KEY and
every run failed for an hour and a half)."""

import pytest
import yaml

from atlas import cli, config, paths
from atlas.harness.model_apis import api_of


def test_without_the_models_key_it_fails_naming_the_key(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    api = api_of(config.language_model().model)
    monkeypatch.delenv(api.key_name, raising=False)

    with pytest.raises(SystemExit) as ended:
        cli.main(["model-ready"])

    assert ended.value.code == 1
    assert api.key_name in capsys.readouterr().err


def test_with_the_models_key_it_passes_without_printing_it(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    api = api_of(config.language_model().model)
    monkeypatch.setenv(api.key_name, "sk-never-printed")

    cli.main(["model-ready"])

    said = capsys.readouterr()
    assert api.name in said.out and "sk-never-printed" not in said.out + said.err


def test_without_a_subagent_types_models_key_it_fails_naming_that_key(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = yaml.safe_load(paths.models_file().read_text())
    settings["llm"]["subagents"] = {"executor": "kimi-k3.1-pro"}
    paths.models_file().write_text(yaml.safe_dump(settings))
    monkeypatch.setenv(api_of(config.language_model().model).key_name, "sk-never-printed")
    monkeypatch.delenv(config.API_KEYS["kimi"], raising=False)
    monkeypatch.delenv(config.API_KEYS["gemini"], raising=False)

    with pytest.raises(SystemExit) as ended:
        cli.main(["model-ready"])

    assert ended.value.code == 1
    said = capsys.readouterr()
    assert config.API_KEYS["kimi"] in said.err and config.API_KEYS["gemini"] not in said.err
