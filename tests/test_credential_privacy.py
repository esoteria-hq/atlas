"""Tests for stripping credential fields from API results."""

from atlas.credential_privacy import without_secrets


def test_without_secrets_strips_key_only_when_credentials_enabled() -> None:
    payload = {"key": "secret-val", "name": "Acme"}
    assert without_secrets(payload, credentials=True) == {"name": "Acme"}
    assert without_secrets(payload, credentials=False) == {"key": "secret-val", "name": "Acme"}


def test_without_secrets_strips_named_tokens_apikeys_passwords_and_secrets() -> None:
    payload = {
        "Authorization": "Bearer abc",
        "access_token": "tok",
        "custom_api_key": "k",
        "user_password__c": "pw",
        "client_secret": "sec",
        "deal_id": "123",
    }
    assert without_secrets(payload, credentials=False) == {"deal_id": "123"}
