"""Scrubbing credentials from text bound for the model, the transcript and logs: the token shapes
CLI logins print (GitHub's, GitLab's, npm's) and the keys their config files keep them under."""

import json

import pytest

from atlas import text_security
from atlas.connect_command import code
from atlas.credential_values import remember
from atlas.text_security import redact, redact_screen
from atlas.tools.untrusted import carries_a_secret

GITHUB = "gho_FakeGitHubTokenForTests0000000000000"


@pytest.mark.parametrize(
    "token",
    [
        GITHUB,
        "ghp_AbCdEfGhIjKlMnOpQrStUvWxYz0123456789",
        "ghu_AbCdEfGhIjKlMnOpQrStUvWxYz0123456789",
        "ghs_AbCdEfGhIjKlMnOpQrStUvWxYz0123456789",
        "ghr_AbCdEfGhIjKlMnOpQrStUvWxYz0123456789",
        "github_pat_11ABCDEFG0123456789_abcdefghijklmnopqrstuvwxyzABCD",
        "glpat-AbCdEfGhIjKlMnOpQrSt",
        "npm_AbCdEfGhIjKlMnOpQrStUvWxYz0123456789",
        # DeepSeek's keys are lower-case hex.
        "sk-0123456789abcdef0123456789abcdef",
        # Google's access and refresh tokens.
        "ya29.a0AfB_byC7xQ9kLmN2pR4sT6uV8wX0yZ1aB3cD5eF7gH9iJ1kL3",
        "ya29.c.b0Aaekm1KpQ9-r5T7vW9xY1zA3bC5dE7fG",
        "1//0gVERIFYrefreshTOKEN-L9IrabcdefghijklmnopqrstuvwxyzABCDEFG",
    ],
)
def test_a_cli_token_is_scrubbed_in_plain_text_and_in_json(token: str) -> None:
    printed = f"{token}\n"

    assert token not in redact(printed)
    assert token not in redact(json.dumps({"exit_code": 0, "output": printed}))


@pytest.mark.parametrize(
    ("config", "secret"),
    [
        (
            "github.com:\n    oauth_token: 0123456789abcdef0123456789abcdef01234567\n"
            "    user: dana\n",
            "0123456789abcdef0123456789abcdef01234567",
        ),
        (
            "//registry.npmjs.org/:_authToken=abcdef01-2345-6789-abcd-ef0123456789\n",
            "abcdef01-2345-6789-abcd-ef0123456789",
        ),
        ('{"refresh_token": "r1-AbCdEfGh"}', "r1-AbCdEfGh"),
    ],
)
def test_a_token_kept_under_its_config_key_is_scrubbed(config: str, secret: str) -> None:
    scrubbed = redact(config)

    assert secret not in scrubbed
    assert "[REDACTED]" in scrubbed


@pytest.mark.parametrize(
    ("text", "secret"),
    [
        ("DB_PASSWORD=hunter2hunter\n", "hunter2hunter"),
        ("DEEPSEEK_API_KEY=abcdef0123456789xyz\n", "abcdef0123456789xyz"),
        (
            "AWS_SECRET_ACCESS_KEY=wJalrXUtnFEMIbPxRfiCYEXAMPLEKEY\n",
            "wJalrXUtnFEMIbPxRfiCYEXAMPLEKEY",
        ),
        ("client_secret: abcdefgh12345\n", "abcdefgh12345"),
        ('{"smtp_password": "hunter2hunter"}', "hunter2hunter"),
        ('{"client_secret": "abcdefgh12345"}', "abcdefgh12345"),
        ('{"private_key": "abcdefgh12345"}', "abcdefgh12345"),
        ("API_KEY=ABCDEF0123456789\n", "ABCDEF0123456789"),
        ("password: Hunter2_Hunter\n", "Hunter2_Hunter"),
        ('{"api_key": "$tr0ng-pa55"}', "$tr0ng-pa55"),
    ],
)
def test_a_secret_under_a_key_with_a_prefix_is_scrubbed(text: str, secret: str) -> None:
    scrubbed = redact(text)

    assert secret not in scrubbed
    assert "[REDACTED]" in scrubbed


@pytest.mark.parametrize(
    "text",
    [
        "Print the length of the secret: VERIFY_TEST_TOKEN, never its value.",
        'API_KEY="$VERIFY_TEST_TOKEN" npm test',
        "export GITHUB_TOKEN=${GH_TOKEN:-} && DB_PASSWORD=$DB_PASSWORD make",
        "set api_key=%OPENAI_API_KEY% then run",
        "password: $env:DB_PASSWORD",
        '{"prompt": "client_secret: CLIENT_SECRET_VALUE"}',
        '{"api_key": "$STRIPE_TEST_KEY"}',
    ],
)
def test_the_name_of_a_variable_holding_a_secret_is_no_secret(text: str) -> None:
    assert redact(text) == text


def test_ordinary_words_about_tokens_stay() -> None:
    words = "The npm package has 3 tokens left; the GitHub user is dana."

    assert redact(words) == words


@pytest.mark.parametrize(
    "text",
    [
        '{"usage": {"token_count": 812, "max_tokens": 4096}}',
        "next_page_token=CiAKGjBpNDd2Nmp",
        "Join the beta at https://app.example/invite?code=SPRING26 by Friday.",
        "Confirm your sign-up: https://app.example/verify?token=8f3a91c2d4e5&utm_source=mail",
        '{"token": "UNI", "price_usd": 8.12, "change_24h": "+4%"}',
        "The token: ETH rose 4% today.",
        "Notes are in https://github.com/acme/atlas1_migration_notes_and_scripts.",
    ],
)
def test_counts_cursors_links_and_coins_reach_the_model_as_they_are(text: str) -> None:
    assert redact(text) == text


def test_a_link_named_like_a_connect_code_may_be_opened() -> None:
    assert not carries_a_secret("https://github.com/acme/atlas1_migration_notes_and_scripts")


def test_a_connect_code_never_reaches_the_model_nor_a_website() -> None:
    connect = code("http://192.168.1.20:8700", "Zq8mVvK2pN7xR4tW9yL3aBcDeFgHiJkLmNoP")

    assert connect.removeprefix("atlas1_") not in redact(f"pasted {connect} into the app")
    assert carries_a_secret(f"https://example.com/?c={connect}")


def test_a_value_remembered_after_a_text_was_scrubbed_is_masked_in_it_next_time() -> None:
    text = "Acme's renewal note mentions ya29.renewal-token-0001 twice: ya29.renewal-token-0001."
    assert redact(text) == text

    remember("ya29.renewal-token-0001")

    assert redact(text) == "Acme's renewal note mentions [REDACTED] twice: [REDACTED]."


def test_the_history_every_model_call_sends_again_is_not_scrubbed_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scrubbed = 0
    match = text_security.redact_values

    def counted(text: str) -> str:
        nonlocal scrubbed
        scrubbed += 1
        return match(text)

    monkeypatch.setattr(text_security, "redact_values", counted)
    history = [f"Turn {n}: renew 40 seats for Acme; Bearer abc{n}def. " * 400 for n in range(60)]
    first = [redact(message) for message in history]
    once = scrubbed
    for _ in range(20):
        for message in history:
            redact(message)

    assert once >= len(history)
    assert scrubbed == once, "a model call sending the history again scrubbed it again"
    assert [redact(message) for message in history] == first


_SCREEN_KEYS = (
    "9f3c2a71e4b85d06c1a7f2e93b4d58a0c6e1f7b2d93a4c58e0f1b2c3d4e5f6a7",
    "Qx7Lm2Np9Rt4Vw8Yz3Bc6Df1Gh5Jk0MnPqRsTuVwXyZaBcDeFgHiJkLmNoPq12",
    "1b8e4c2d-7f3a-4e9b-a6c5-0d2f8e1a3b7c",
    "jev_0a9b8c7d6e5f4a3b2c1d0e9f8a7b6c5d4e3f2a1b0c9d8e7f6a5b4c3d2e1f0a9b8c7d6e5f4a3b2c1d0e9f8a7b6c5d4",
    "lin_api_7Hq2Xk9Lm4Np8Rt3Vw6Yz1Bc5Df0GjKsQe",
)


def test_screen_text_keeps_no_key_shaped_token_whatever_its_label() -> None:
    page = (
        "Atlas Keys Credentials\n"
        f"Exa {_SCREEN_KEYS[2]}\n"
        f"API Key: {_SCREEN_KEYS[0]}\n"
        f"API Secret {_SCREEN_KEYS[1]}\n"
        f"jev {_SCREEN_KEYS[3]}\n"
        f"Linear {_SCREEN_KEYS[4]}\n"
        "Deploy notes: ship the Globex renewal on Friday, 40 seats at $40.\n"
        "https://en.wikipedia.org/wiki/Customer_relationship_management\n"
        "Ticket ENG-1234, order 2026-11-05, internationalization.\n"
        "https://blog.example.com/posts/how-to-run-a-sales-call-in-2026\n"
    )

    scrubbed = redact_screen(page)

    for key in _SCREEN_KEYS:
        assert key not in scrubbed
    assert "Deploy notes: ship the Globex renewal on Friday, 40 seats at $40." in scrubbed
    assert "https://en.wikipedia.org/wiki/Customer_relationship_management" in scrubbed
    assert "Ticket ENG-1234, order 2026-11-05, internationalization." in scrubbed
    assert "https://blog.example.com/posts/how-to-run-a-sales-call-in-2026" in scrubbed
